# MiniAgent Runtime

> 从零实现的最小可用 Agent —— 一个 event-driven、stateful、tool-using 的 Agent Runtime。
> A minimal event-driven, stateful, tool-using Agent Runtime implemented from scratch.

本项目在 **不依赖 LangGraph / OpenHands / OpenClaw 等现成 Agent 框架** 的前提下，完全自行实现了 Agent 的核心运行循环（Runtime）：

```text
User
 ↓
Session Manager
 ↓
Session Event Log (SQLite)
 ↓
Session Projection
 ↓
Context Builder
 ↓
LLM (DeepSeek)
 ↓
Decision
 ├── Final Answer
 └── Tool Call → Tool Executor → Observation → LLM → ...
```

**一句话定位：LLM 决定“做什么”，Runtime 决定“允不允许做、怎么执行、执行以后怎么保存”。**

---

## 1. Overview

MiniAgent 不追求构建一个庞杂的通用 Agent Framework，而是实现一个**结构清晰、能够解释、可以测试、能够恢复 Session、具备工具自主调用能力**的最小 Agent Runtime。

系统核心能力：

| 能力 | 说明 |
|---|---|
| Agent Loop | 自行实现接收输入 → 构造上下文 → 调用模型 → 解析决策 → 调用工具 → 回灌 Observation → 判断结束 |
| 工具自主调用 | LLM 基于 JSON Schema 自主决定调用哪个工具 |
| 工具动态注册 | 新增工具只需 `registry.register(tool)`，Agent Loop 一行不改 |
| Session 隔离 | 多窗口 / 多 Session 互不影响，history / summary / todo 完全隔离 |
| 上下文管理 | 分层 Context + 基础压缩（Summary + Recent Turns） |
| 追问支持 | 纯对话追问与携带工具的追问 |
| 安全与可观测 | 统一错误码、超时、最大循环、重复工具检测、完整 Trace |
| 持久化 | SQLite event-sourced session log |

### 六个核心设计主张

1. **Agent Loop 自己实现。**
2. **工具由 LLM 基于 Schema 自主选择。**
3. **状态由 Runtime 管，而不是由 Prompt 管。**
4. **Session 由 Event Log 持久化。**
5. **Context 是 Projection，不是日志全文。**
6. **所有 Agent 行为都能通过 Trace 被观察和测试。**

---

## 2. Features

- 4 个开箱即用工具：`calculator`、`search`(mock)、`todo`(状态型)、`read_docs`(沙箱)
- 统一工具注册机制（名称 / 描述 / 参数 Schema / handler）
- LLM 输出解析：提取思考过程、工具调用或最终答案
- JSON Schema 参数校验（Pydantic/jsonschema）
- 工具超时、异常归一化、结果截断
- 最大循环步数限制 + Failsafe
- 重复工具调用检测
- 多 Session 隔离 + Event-Sourced 持久化
- 上下文分层建设 + 基础压缩
- 完整执行 Trace（CLI `/trace` 展示）
- 四层测试体系（Unit / Runtime(FakeLLM) / Integration / Scenario）

---

## 3. Quick Start

### 3.1 环境准备

```bash
# 需要 Python 3.11+，建议使用 conda 创建独立环境
conda create -y -n miniagent python=3.11
conda activate miniagent

pip install -r requirements.txt
```

> 本项目已在 `miniconda` 的新环境 `miniagent` 中完成依赖安装。

### 3.2 配置

```bash
cp .env.example .env
# 编辑 .env，填入真实 Key
DEEPSEEK_API_KEY=sk-xxxx
```

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | (必填) | DeepSeek API Key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | API Base URL |
| `DEEPSEEK_MODEL` | `deepseek-v4-flash` | 模型名 |
| `DEEPSEEK_TIMEOUT` | `60` | LLM 请求超时（秒） |
| `MAX_STEPS` | `8` | 最大循环步数 |
| `MAX_IDENTICAL_TOOL_CALLS` | `2` | 相同工具调用最大重复次数 |
| `RECENT_TURNS` | `8` | 保留的最近轮次（全量消息） |
| `COMPACTION_TRIGGER` | `12` | 超过该轮次触发压缩 |
| `MAX_TOOL_RESULT_CHARS` | `8000` | 工具结果截断长度 |

### 3.3 运行 CLI

```bash
python -m app.main
```

```text
MiniAgent Runtime
User: demo-user   Session: 8ab5c2f1   (type /help)

> 查武汉天气，如果下雨帮我记"带伞"待办

[USER] 查武汉天气，如果下雨帮我记"带伞"待办
[STEP 1] LLM: TOOL_CALL search
[STEP 2] search: SUCCESS
[STEP 3] LLM: TOOL_CALL todo
[STEP 4] todo: SUCCESS
[STEP 5] LLM: FINAL

[AGENT] 武汉今天阵雨，已经帮你添加"带伞"的待办。
```

### 3.4 CLI 命令

| 命令 | 说明 |
|---|---|
| `/new` | 新建一个 Session |
| `/sessions` | 列出当前用户的全部 Session |
| `/switch <id>` | 切换到指定 Session |
| `/trace` | 展示最近一次 Turn 的完整执行 Trace |
| `/context` | 展示当前 Session 的 summary / recent events / state（不暴露敏感数据） |
| `/todos` | 展示当前 Session 的待办 |
| `/help` | 帮助 |
| `/exit` | 退出 |

---

## 4. Architecture

```
                     MiniAgent Runtime

┌────────────────────────────────────────────────────────────┐
│                        CLI / API                            │
│                             │                              │
│                             ▼                              │
│                     Session Manager                        │
│                  user_id + session_id                      │
│                             │                              │
│                             ▼                              │
│                     Session Event Log                      │
│                          SQLite                            │
│                             │                              │
│                             ▼                              │
│                    Session Projection                      │
│                         │        │                          │
│                         │        └──────────▶ Trace Viewer  │
│                         ▼                                  │
│                    Context Builder                         │
│                         │                                  │
│                         ▼                                  │
│                 ┌──────────────────┐                       │
│                 │   Agent Runtime  │                       │
│                 │                  │                       │
│                 │ LLM → Decision   │                       │
│                 │  ↑       ↓       │                       │
│                 │ Result ← Tool    │                       │
│                 └───────┬──────────┘                       │
│                         │                                  │
│             ┌───────────┴─────────────┐                    │
│             ▼                         ▼                    │
│      DeepSeek Adapter           Tool Registry              │
│                                     │                      │
│                  ┌──────────────────┼──────────────┐       │
│                  ▼                  ▼              ▼       │
│             calculator          search          todo      │
│                                          read_docs        │
│                                                            │
└────────────────────────────────────────────────────────────┘
```

### 4.1 Agent Loop（核心，约 100~200 行）

```text
RECEIVE_USER
      │
      ▼
BUILD_CONTEXT
      │
      ▼
CALL_LLM
      │
      ▼
PARSE_DECISION
      │
      ├──────── FINAL ───────────────▶ FINISHED
      │
      ▼
VALIDATE_TOOL_CALL
      │
      ▼
EXECUTE_TOOL
      │
      ▼
STORE_OBSERVATION
      │
      ▼
CHECK_LIMIT
      │
      ├── continue ────────────────▶ CALL_LLM
      │
      └── exceeded ────────────────▶ FAILSAFE
```

核心代码在 `app/runtime/agent.py`，`run_turn()` 中实现。

### 4.2 Tool Registry

每个工具是 `ToolDefinition`：

```python
ToolDefinition(
    name="calculator",
    description="Evaluate a mathematical expression.",
    parameters_schema={
        "type": "object",
        "properties": {"expression": {"type": "string"}},
        "required": ["expression"],
        "additionalProperties": False,
    },
    handler=calculator,
)
```

禁止在 Runtime 里写死 `if tool_name == "calculator"`。统一通过：

```python
registry.register(tool)      # 注册
registry.unregister(name)    # 注销
registry.get(name)           # 获取
registry.list()              # 列表
registry.schemas()           # 生成给 LLM 的 schema 列表
```

LLM 只能看到 `name / description / parameters_schema`，**看不到 Python handler**。

### 4.3 Session

Session 事实源是 **append-only Event Log**（SQLite `session_events` 表），模型消息历史通过 Projection 从事件构造，因此 Conversation / Runtime State / Trace 不混在同一个 `messages` 数组里。

事件类型：

```text
USER_MESSAGE
LLM_RESPONSE
LLM_TOOL_CALL
TOOL_RESULT
FINAL_RESPONSE
SUMMARY_UPDATED
STATE_UPDATED
ERROR
```

### 4.4 Context

Context Builder 分层组装：

```text
┌─────────────────────────────┐
│ System Prompt               │
├─────────────────────────────┤
│ Session Summary             │
├─────────────────────────────┤
│ Session State               │
├─────────────────────────────┤
│ Recent Conversation         │
├─────────────────────────────┤
│ Current Turn                │
├─────────────────────────────┤
│ Tool Schemas                │
└─────────────────────────────┘
```

### 4.5 Trace

每次 Turn 记录 `trace_id / session_id / turn_id / step / event / duration / status`，CLI 通过 `/trace` 展示，是录屏的重点内容。

---

## 5. Tool Protocol

| 工具 | 参数 | 说明 |
|---|---|---|
| `calculator` | `{expression: string}` | 安全数学计算（AST 解析，禁用裸 eval） |
| `search` | `{query: string}` | 搜索（默认 Mock 后端，可替换） |
| `todo` | `{action, content?, todo_id?}` | 待办（add/list/complete/delete，按 user+session 隔离） |
| `read_docs` | `{path: string}` | 读取沙箱目录内文档（防路径穿越，超长截断） |

### 统一错误结构

Runtime 绝不返回 `calculator failed!!!` 这类文本，而是统一的错误结构：

```json
{
  "ok": false,
  "error": {
    "code": "INVALID_ARGUMENT",
    "message": "expression is required"
  }
}
```

主要错误码：

```text
TOOL_NOT_FOUND / INVALID_ARGUMENT / TOOL_TIMEOUT / TOOL_EXECUTION_ERROR
LLM_API_ERROR / LLM_TIMEOUT / LLM_INVALID_RESPONSE
SESSION_NOT_FOUND
MAX_STEPS_EXCEEDED / REPEATED_TOOL_CALL
CONTEXT_BUILD_ERROR / DATABASE_ERROR
```

---

## 6. Session and Memory

### 6.1 Session Isolation

```text
用户 A / Session 1:  查武汉天气，记"带伞"
用户 A / Session 2:  写周报，记"周五提交周报"
```

两者 History / Summary / State / Todo **完全隔离**。切回任一 Session 均可继续追问，不受彼此影响。Todo 数据按 `user_id + session_id` 双重隔离。

### 6.2 Memory Recall 时机

> **Memory recall is deterministic and session-scoped rather than semantic in the minimal implementation.**

每一次 Agent Turn 开始时会自动召回：

```text
run_turn()
    ↓
load_session()          # 读出 Session
    ↓
load_summary()          # 读出持久化摘要
    ↓
load_session_state()    # 读出状态
    ↓
load_recent_events()    # 读出最近事件
    ↓
project_to_messages()   # 投影成消息
    ↓
build_context()         # 组装上下文
```

> 不需要模型主动调用 `memory_search()`，因为单个 Session 内信息规模有限且范围明确。

### 6.3 Context Placement

| 信息 | Context |
|---|---|
| System Prompt | 是 |
| 用户输入 | 是 |
| Assistant Final | 是 |
| 最近 Tool Call | 是 |
| 最近 Tool Result | 是 |
| Session Summary | 是 |
| 重要 Session State | 是 |
| Tool Schema | 是 |
| Raw Reasoning | 否 |
| Trace / Duration / Stack / DB 元数据 | 否 |

**核心原则：Context 保存“模型下一步做正确决策所需要的信息”，而不是 Runtime 知道的所有信息。**

关于 Reasoning：内部允许保存到 Trace 用于调试，但 **Raw Reasoning 不属于 Session Memory，不重新加入正常 Context**。两条路径分离：

```text
Reasoning            → Trace Store
Tool Call/Result/Final → Session Event Log → Context Projection
```

### 6.4 Context Compression

即使 DeepSeek V4 支持很长上下文，本项目仍主动实现压缩，因为考察的是 Runtime 自身的 Context 管理能力。

```python
RECENT_TURNS = 8        # 保留最近 8 轮全量消息
COMPACTION_TRIGGER = 12 # 总轮次 > 12 时触发压缩
```

当 `turns > 12` 时，把最旧的轮次（如第 1~N 轮）用一次短 LLM 调用纪要成 `Session Summary`，保留最近 `RECENT_TURNS` 轮原始消息。压缩后仍可对重要状态进行追问。压缩事件以 `SUMMARY_UPDATED` 写入 Event Log 并持久化。

---

## 7. Error Handling

- **工具异常**：handler 抛出的异常被 `ToolExecutor` 归一化为统一 `ToolResult(ok=False, error={code,message})`，Runtime 不崩溃。
- **参数非法**：JSON Schema 校验失败 → `INVALID_ARGUMENT`，允许模型下轮修正。
- **工具超时**：`asyncio.wait_for` 包裹 → `TOOL_TIMEOUT`。
- **LLM 错误**：统一映射为 `LLM_API_ERROR / LLM_TIMEOUT / LLM_INVALID_RESPONSE`。
- **最大循环**：超过 `MAX_STEPS` 返回 Failsafe，绝不无限循环。
- **重复工具调用**：相同 name + 归一化参数达到阈值后，向模型反馈“不要重复”，仍重复则终止 Turn。

---

## 8. Testing

四层测试体系（pytest）。运行时无需真实 API 的部分全部走 **FakeLLM**，确定、快速、零成本。

```bash
# 运行不依赖真实 API 的测试（默认）
python -m pytest

# 运行需要真实 DeepSeek API 的集成测试（无 Key 自动跳过）
DEEPSEEK_API_KEY=sk-xxx python -m pytest -m integration
```

| 层 | 路径 | 说明 |
|---|---|---|
| Level 1 Unit | `tests/unit/` | Calculator / Search / Todo / ReadDocs / Registry / Executor / Session / Projection / Context |
| Level 2 Runtime | `tests/runtime/` | Agent Loop（FakeLLM）+ Compaction |
| Level 3 Integration | `tests/integration/` | 真实 DeepSeek（无 Key skip） |
| Level 4 Scenario | `tests/scenarios/` | Direct / Calculator / Search / Todo / MultiTool / Follow-up / Isolation |

覆盖的边界场景：直接回答、单工具、多工具循环、纯对话追问、携带工具追问、Session 隔离、上下文压缩、非法参数、工具异常、工具超时、无限循环防护、重复工具调用。

---

## 9. Demo Scenarios（作业演示）

### 场景一：多工具自主决策 + Loop + Trace

```text
用户：搜索武汉天气，如果有雨就帮我添加"带伞"待办

Expect:
search → LLM → todo.add → LLM → final
```

一条 Demo 展示：**自主决策、Tool Registry、多轮 Loop、Tool State、Trace**。

### 场景二：多 Session 隔离 + Resume

```text
Window 1: 查武汉天气，并记"带伞"
Window 2: 帮我准备周报，并记"提交周报"
切回 Window 1: 我有哪些待办？  →  带伞
切回 Window 2: 我有哪些待办？  →  提交周报
```

展示：**Session isolation、Persistence、Resume、Context、Todo state**。

---

## 10. Design Decisions

1. **Agent Loop 与 LLM 解耦**：DeepSeek 响应先被 Adapter 转成 Runtime 自己的 `AGENTDECISION/ToolCall` 类型；换模型只加 Adapter，不改 Loop。
2. **Event-Sourced Session**：Event Log 是事实源，而不是简单 `messages.append()`。
3. **Context 是 Projection**：只把影响未来决策的信息放入 Context，Trace/时间戳/栈不进入。
4. **工具注册即插即用**：新增工具零改动 Agent Loop。
5. **Mock Search**：考察点是 Agent Runtime 而非搜索质量；不引入第二个 API Key，测试稳定可重复。

---

## 11. Limitations

第一版明确不做（避免 scope creep，后续可扩展）：

```text
LangGraph / MCP / Multi-Agent / Planner / Supervisor
Vector DB / Embedding / RAG / Cross-session Memory / Long-term User Profile
Browser Automation / Auto Tool Generation / Dynamic Code Execution
Automatic Rollback / Distributed Queue / Redis / PostgreSQL / Complex Web Frontend
```

Compensation（如 `todo.add` 的 `todo.delete`）只保存为元数据供 Trace/Audit，不自动执行 Rollback。

---

## 12. Project Structure

```text
mini-agent/
│
├── app/
│   ├── main.py                 # CLI
│   ├── runtime/                # agent / models / parser / limits
│   ├── llm/                    # base / deepseek adapter
│   ├── tools/                  # base / registry / executor / calculator / search / todo / read_docs / build
│   ├── session/                # manager / events / store / projection
│   ├── context/                # builder / compactor
│   ├── tracing/                # tracer / renderer
│   └── db/                     # sqlite / schema.sql
│
├── data/
│   └── search_mock.json        # mock 搜索数据
├── examples/docs/              # read_docs 沙箱目录
├── tests/                      # unit / runtime / integration / scenarios
├── docs/
│   ├── architecture.md
│   ├── prompts.md
│   └── development_log.md
├── .env.example
├── requirements.txt
├── pytest.ini
└── README.md
```

---

## 13. License

MIT —— 仅供学习与演示。请勿直接提交真实 API Key。