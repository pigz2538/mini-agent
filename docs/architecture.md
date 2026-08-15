# MiniAgent Runtime — Architecture

> 本文档从实现角度描述 MiniAgent 的系统架构、核心数据流与设计哲学。
> 完整的设计背景见 `README.md` 与根目录的设计计划文档。

## 1. 分层总览

```
CLI / API
   │
   ▼
SessionManager ──▶ 创建/列出/切换 Session
   │
   ▼
SessionEventStore ──▶ append-only event log (SQLite)
   │
   ▼
SessionProjection ──▶ events → LLM messages
   │
   ▼
ContextBuilder ──▶ system + summary + recent + state + tools
   │
   ▼
AgentRuntime (Agent Loop)
   ├── DeepSeekAdapter (LLMClient)
   └── ToolExecutor
          └── ToolRegistry { calculator, search, todo, read_docs }
```

## 2. 核心数据流（一次 Turn）

```
User "查武汉天气，有雨记带伞"
  ↓ run_turn()
  ↓ append USER_MESSAGE event
  ↓ load events / may compact into summary
  ↓ loop (<= MAX_STEPS)
       build_context(events)
       llm.complete(messages, tools=registry.schemas())
       decision = parse_decision(llm_response)
       if final: append FINAL_RESPONSE → return
       else:
           append LLM_TOOL_CALL event
           for each tool_call:
               validate schema
               executor.execute(name, args, context)
               append TOOL_RESULT event
               trace.tool_step(...)
       → check repeated-tool / step limit
  ↓ MAX_STEPS exceeded → FAILSAFE
```

## 3. 关键模块职责

### 3.1 `app/runtime/agent.py` — Agent Loop
- 拥有整个 `run_turn()` 有限状态机。
- **不做任何业务判断**（如 `if weather=="rain": todo.add(...)`）。

### 3.2 `app/runtime/models.py` — Runtime 协议类型
- `AgentDecision` / `ToolCall` / `ToolResult` / `LLMMessage` / `RuntimeContext`。
- Provider 返回的格式不能直接扩散到 Runtime。

### 3.3 `app/runtime/parser.py` — Decision Parser
- 把无代理层的 `LLMResponse`（content + native tool_calls）转成 `AgentDecision`。

### 3.4 `app/llm/deepseek.py` — Adapter
- 用 httpx 请求 DeepSeek OpenAI 兼容接口。
- 只对外暴露 `async complete(messages, tools) -> LLMResponse`。

### 3.5 `app/tools/` — Tool System
- `registry.py`：动态注册 / 查询 / schema 生成。
- `executor.py`：schema 校验 → 注入 context → 超时 → 异常归一化 → 结果截断。
- 各工具均为 `ToolDefinition`。

### 3.6 `app/session/` — Event-Sourced Session
- events / store / manager / projection。

### 3.7 `app/context/` — Context 建设与压缩
- builder / compactor。

### 3.8 `app/tracing/` — Trace
- tracer / renderer。

## 4. 数据模型

```sql
sessions(id PK, user_id, title, summary, status, created_at, updated_at)
session_events(id PK, session_id, turn_id, step_id, event_type, payload_json, created_at)
todos(id PK, user_id, session_id, content, status, created_at, updated_at)
```

## 5. 关键设计决策

| 决策 | 理由 |
|---|---|
| Event Log 作为事实源 | 支持 Persistence / Replay / Resume / Debug / Trace / Projection / Testing |
| Context 是 Projection | 只把影响未来决策的信息放入，Trace 不进 Context |
| Reasoning 不入 Memory | Raw reasoning 是执行元数据，重复注入徒增 Context |
| 工具注册即插即用 | Runtime 不耦合具体工具，添加工具零改动 Loop |
| Mock Search | 考察 Runtime 而非搜索质量，稳定可重复 |

## 6. 安全与降级

- 路径穿越防护：`read_docs` 通过 sandbox resolve 校验。
- 计算安全：AST 白名单解析，禁用裸 `eval`。
- 工具超时：`asyncio.wait_for`。
- 循环上限：`MAX_STEPS` + Failsafe。
- 重复工具调用：指纹 `name + normalized(args)` 检测。