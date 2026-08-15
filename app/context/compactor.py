"""Context compaction.

When a session accumulates more than COMPACTION_TRIGGER turns, the oldest turns
are rolled into a durable session summary using a short LLM summarization call.
Recent turns stay as full messages so follow-up questions can be answered.

Summary prompt intentionally avoids seeding greeting / raw reasoning / verbose
tool output into the compacted memory.
"""

from __future__ import annotations

from typing import Callable

from ..runtime.models import LLMMessage
from .builder import SYSTEM_PROMPT

SUMMARY_PROMPT = """Compress the conversation into durable session memory.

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
"""

CompactorClient = Callable[..., object]  # minimal async callable signature


async def compact_with_llm(
    llm: object,
    old_summary: str,
    history_messages: list[LLMMessage],
) -> str:
    """Summarize old history (+ previous summary) into a single new summary.

    `llm` must expose `async complete(messages, tools=None) -> LLMResponse`.
    """
    history_text = _render_history(history_messages)
    combined_history = (
        f"Previous summary:\n{old_summary or '(none)'}\n\n"
        f"New messages:\n{history_text}"
    )
    prompt = SUMMARY_PROMPT.format(history=combined_history)

    from ..runtime.models import LLMMessage as M

    messages = [
        M(role="system", content=SYSTEM_PROMPT),
        M(role="user", content=prompt),
    ]
    resp = await llm.complete(messages, tools=None)
    summary = (resp.content or "").strip()
    return summary or old_summary or "(empty summary)"


def _render_history(messages: list[LLMMessage]) -> str:
    lines: list[str] = []
    for m in messages:
        role = m.role
        if m.tool_calls:
            for tc in m.tool_calls or []:
                fn = tc.get("function", {})
                lines.append(f"[assistant tool_call] {fn.get('name')} {fn.get('arguments')}")
        elif m.role == "tool":
            lines.append(f"[tool result] {m.content}")
        else:
            lines.append(f"[{role}] {m.content or ''}")
    return "\n".join(lines)