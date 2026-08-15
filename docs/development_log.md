# MiniAgent Runtime — AI Prompt 与问题解决记录

> 记录本项目开发过程中向 AI 提出的问题、AI 建议、最终判断与修改结果。
> 每条记录按 `问题 / Prompt / AI 建议 / 最终判断 / 理由 / 实现 / 结果` 组织。

---

## 记录 1：Raw Reasoning 是否应进入对话记忆？

**Date:** 2026-08-15

**Problem:**
题目要求解析“思考过程、工具调用或最终答案”。那么 Raw Reasoning 是否应作为 Agent 的上下文记忆保存并回灌给模型？

**Prompt:**
> 我打算把 DeepSeek 返回的 reasoning_content 存下来，并在后续轮次重新放进 messages 里。是否合适？是否会影响 1M context 场景下的上下文管理？

**AI Suggestion:**
Should store reasoning in trace but exclude it from future context.

**Decision:**
采纳 AI 建议。

**Reason:**
Raw reasoning 是执行元数据（execution metadata），而非持久的对话状态。重复注入会无谓地增大 Context，且其中多含模型内部犹豫/草稿，对后续决策帮助有限。

**Implementation:**
- LLM Adapter 读取 `reasoning_content`，写入 `LLMResponse.reasoning`。
- Agent 把 reasoning 写入 Trace（`tracing.records[i]["reasoning"]`）。
- SessionProjection 忽略 reasoning-only 事件；`build_messages()` 只投影 user/tool/final 事件。

**Result:**
Trace 保持可观测，而模型 Context 保持精简。`tests/runtime/test_agent_loop.py::test_reasoning_not_in_model_context` 验证 reasoning 字符串不会出现在后续 messages 中。

---

## 记录 2：如何让工具按 Session 隔离？

**Date:** 2026-08-15

**Problem:**
用户 A 开多个窗口，要求：
- 窗口 1 记“带伞”
- 窗口 2 记“写周报”
这两个窗口的 Todo 必须互不可见。

**Prompt:**
> Todo 数据如果用全局列表会串窗。我该用什么键来隔离？

**AI Suggestion:**
Scope todo by `user_id + session_id`, not just `user_id`.

**Decision:**
采纳。

**Reason:**
Session 是本系统最小的记忆与状态边界。若只按 `user_id` 隔离，同一用户的多个窗口会共享 Todo，无法满足“窗口独立”。

**Implementation:**
- `todos` 表含 `user_id + session_id` 字段。
- `todo` 工具的 handler 通过 `_user_id/_session_id`（由 ToolExecutor 从 `RuntimeContext` 注入）进行查询/写入。
- 查询、更新、删除全部带 `WHERE user_id=? AND session_id=?`。

**Result:**
`tests/unit/test_todo.py` 与 `tests/scenarios/test_scenarios.py::test_case7_session_isolation` 验证两个 Session 的 todo 完全隔离。

---

## 记录 3：工具超时与耗时如何统一处理？

**Date:** 2026-08-15

**Problem:**
不同工具有不同耗时预算（calculator 快、search/read_docs 慢），且需要在 Trace 中展示耗时。

**Prompt:**
> 工具执行可能挂起。我想统一加超时，但不想在每个 handler 里手写 try/sleep。怎么设计？

**AI Suggestion:**
Put timeout & timing in ToolExecutor (single place), allow per-tool override via `tool.timeout`.

**Decision:**
采纳。

**Reason:**
超时是 Runtime 的确定性职责，不应交给工具自身（Ingrid: 不能让 Runtime 的确定性职责落到 Prompt/handler）。统一收敛在 ToolExecutor 保证一致性。

**Implementation:**
- `ToolDefinition.timeout` 支持每工具覆盖。
- `ToolExecutor.execute()` 用 `asyncio.wait_for(_call(handler, kwargs), timeout=...)`。
- 用 `time.monotonic()` 测量耗时并写入 `ToolResult.duration_ms` 与 Trace。

**Result:**
`tests/unit/test_executor.py::test_timeout` 验证超时返回 `TOOL_TIMEOUT`；除 `calculator` 用 AST 白名单安全求值。

---

## 记录 4：Context 过长如何做基础压缩？

**Date:** 2026-08-15

**Problem:**
长时间会话 Context 会无限增长。虽然 DeepSeek V4 支持长上下文，但作业考察的是 Runtime 自身的 Context 管理能力。

**Prompt:**
> 我只要“基础压缩”，不做向量化。超过多少轮后压缩？保留什么？

**AI Suggestion:**
Keep `RECENT_TURNS` full messages; compact older turns via a short LLM summary; trigger compaction when `turns > COMPACTION_TRIGGER`.

**Decision:**
采纳。

**Reason:**
可以支持“纯对话追问”与“携带工具的追问”，同时避免上下文无限膨胀。不引入 Vector DB，避免过度设计。

**Implementation:**
- `ContextBuilder.should_compact(total_turns)`：`turns > COMPACTION_TRIGGER` 时触发。
- `AgentRuntime._compact()` 调用 `compact_with_llm()`，把最旧的轮次纪要成 summary，保留最近 `RECENT_TURNS` 轮。
- 写入 `SUMMARY_UPDATED` 事件并持久化到 `sessions.summary`。

**Result:**
`tests/runtime/test_compaction.py` 验证 `SUMMARY_UPDATED` 事件出现、summary 被持久化并被复用。

---

## 记录 5：重复工具调用如何防止死循环？

**Date:** 2026-08-15

**Problem:**
模型可能反复调用完全相同的工具（如反复 `search("武汉天气")`），导致无用循环与成本浪费。

**Prompt:**
> LLM 可能重复调用同一工具。我想既允许它修正，又防止无限重复。如何判断“相同”？

**AI Suggestion:**
Compute a fingerprint `tool_name + normalized(arguments)`; if a call repeats up to a threshold, feed back a “don’t repeat” message; beyond threshold, terminate the turn.

**Decision:**
采纳。

**Reason:**
基于参数的指纹能识别“完全相同”的调用；阈值机制既给模型修正机会，又提供硬性终止边界。

**Implementation:**
- `_fingerprint(name, arguments)` 用 `json.dumps(..., sort_keys=True)` 归一化参数。
- `AgentRuntime` 维护 `repeated_counts`：第一次执行；第二次注入“不要重复”反馈；第三次终止 Turn。

**Result:**
`tests/runtime/test_agent_loop.py::test_repeated_tool_call_detection` 验证 `REPEATED_TOOL_CALL` 出现且无 `FINAL_RESPONSE`。

---

## 记录 6：如何让事件日志演进成模型消息（Projection）？

**Date:** 2026-08-15

**Problem:**
题目说 session 管理要求“能支持追问、能记住之前的状态、context 有效管理”。直接把整个 event log 塞给模型会混入大量 trace/时间戳/元数据。

**Prompt:**
> 我的 session 事实源是 append-only event log。模型历史应该怎么构造才能既记住状态又不被 trace 污染？

**AI Suggestion:**
Use an append-only event log as the source of truth and derive model message history via a projection, rather than appending to a single `messages` array.

**Decision:**
采纳。

**Reason:**
Event log 能区分 Conversation / Tool State / Trace / Summary / Error；Projection 决定哪些信息进入模型上下文，保证“Context 是 Projection，不是日志全文”。

**Implementation:**
- `SessionProjection.project_events_to_messages()` 只投影 `user/assistant(tool_call/final)/tool` 事件。
- `ContextBuilder.build_messages()` 在其前面加 system prompt。
- 忽略 timestamp、duration、error stack、DB 元数据、raw reasoning。

**Result:**
`tests/unit/test_projection.py` 验证投影顺序（user→assistant→tool→assistant）与 recent_turns 截断。

---

## 记录 7：模型名称与 API 如何避免写死在 Runtime？

**Date:** 2026-08-15

**Problem:**
模型名 `deepseek-v4-flash` 不应写死在 Agent Runtime 中。

**Prompt:**
> 模型名称能硬编码吗？DeepSeek 未来可能换模型。

**AI Suggestion:**
Make model configurable via env (`DEEPSEEK_MODEL`); the adapter owns model selection, the runtime stays model-agnostic.

**Decision:**
采纳。

**Reason:**
Runtime 只依赖 `LLMClient` 协议；模型名是 Adapter 的配置项，换模型只需换 Adapter / 改环境变量。

**Implementation:**
- `DeepSeekClient.__init__` 从环境变量读取 `DEEPSEEK_MODEL / DEEPSEEK_BASE_URL / DEEPSEEK_API_KEY`。
- 默认 `deepseek-v4-flash`（开发模型，成本低、速度快）。

**Result:**
`app/llm/deepseek.py` 通过 `.env` 配置模型，Runtime 无模型耦合。