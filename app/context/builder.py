"""Context Builder: assemble the model context from session state.

Context layout:
    System Prompt
    Session Summary          (rolled-up older discussion)
    Session State            (important tool-derived state, e.g. todos summary)
    Recent Conversation      (recent turns projected to messages)
    Current Turn             (current user input handled by the runtime)
    Tool Schemas             (supplied to complete() as native tools, not text)
"""

from __future__ import annotations

from ..runtime.models import LLMMessage, SessionRecord
from ..session.events import SessionEvent
from ..session.projection import project_events_to_messages

SYSTEM_PROMPT = """You are MiniAgent, a tool-using assistant.

Use tools when external information, computation, document access, or
persistent session actions are required.

Never claim that a tool action succeeded unless a successful tool result
confirms it.

After receiving a tool result:
- decide whether another tool is required;
- otherwise answer the user.

Do not repeatedly execute an identical failed tool call.

When enough information is available, return a concise final answer.
Do NOT call tools when the user is just continuing a conversation or asking
about previous tool results that are already visible in the recent context.
"""


class ContextBuilder:
    def __init__(
        self,
        recent_turns: int,
        compaction_trigger: int,
    ) -> None:
        self.recent_turns = recent_turns
        self.compaction_trigger = compaction_trigger

    def should_compact(self, total_turns: int) -> bool:
        return total_turns > self.compaction_trigger

    def build_messages(
        self,
        session: SessionRecord,
        events: list[SessionEvent],
    ) -> list[LLMMessage]:
        """Assemble full LLM message list.

        The current user input, assistant tool calls and tool results are all
        already persisted as events, so projection covers them.
        """
        recent: list[LLMMessage] = project_events_to_messages(
            events, self.recent_turns
        )
        messages: list[LLMMessage] = [LLMMessage(role="system", content=SYSTEM_PROMPT)]
        messages.extend(recent)
        return messages