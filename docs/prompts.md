# MiniAgent Runtime — AI Prompts

> 本文档汇总项目中所有核心 Prompt。工具能力由 Tool Registry 的 Schema 提供，不写入 System Prompt。

## 1. System Prompt（`app/context/builder.py`）

工具能力**不写在 System Prompt**，而由 Tool Registry Schema 提供。

```text
You are MiniAgent, a tool-using assistant.

Use tools when external information, computation,
document access, or persistent session actions are required.

Never claim that a tool action succeeded unless a successful
tool result confirms it.

After receiving a tool result:
- decide whether another tool is required;
- otherwise answer the user.

Do not repeatedly execute an identical failed tool call.

When enough information is available, return a concise final answer.
Do NOT call tools when the user is just continuing a conversation or asking
about previous tool results that are already visible in the recent context.
```

原则：**Tool capability belongs to the Tool Registry, not to a giant system prompt.**

## 2. 压缩 / 纪要 Prompt（`app/context/compactor.py`）

用于把较旧的轮次压缩为 durable session summary。

```text
Compress the conversation into durable session memory.

Preserve:
- explicit user goals;
- facts provided by the user;
- unresolved tasks;
- important tool results;
- decisions already made;
- references required for future follow-up.

Discard:
- greetings;
- repetition;
- obsolete intermediate discussion;
- raw reasoning;
- verbose tool output.

Do not invent new information.

Conversation history:
{history}
```

## 3. LLM 决策解析（`app/runtime/parser.py`）

解析逻辑将 `LLMResponse`（content + native tool_calls）转成：

- `final`：含最终答案；
- `tool_call`：含一个或多个 `ToolCall(name, arguments)`。

工具参数为 JSON，由 Parser 反序列化并经 Schema 校验后交给 ToolExecutor。

## 4. 重复工具调用反馈（`app/runtime/limits.py`）

当检测到相同工具调用重复时，注入：

```text
The identical tool call has already been attempted.
Do not repeat it unchanged. Change the arguments, use another tool,
or answer using the information already available.
```