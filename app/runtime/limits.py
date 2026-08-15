"""Runtime limits and safety configuration."""

from __future__ import annotations

# --- Loop limits ---
MAX_STEPS = 8  # one step = one LLM decision + its tool execution
MAX_IDENTICAL_TOOL_CALLS = 2  # repeated same-name+same-args fingerprint before we stop

# --- Context / memory ---
RECENT_TURNS = 8       # how many recent turns stay as full messages
COMPACTION_TRIGGER = 12  # when total turns exceed this, compact the oldest into a summary

# --- Tool bounds ---
MAX_TOOL_RESULT_CHARS = 8000
MAX_DOC_RESULT_CHARS = 6000

# --- Timeouts (seconds) ---
TOOL_TIMEOUT_OVERRIDES: dict[str, float] = {
    "calculator": 2.0,
    "todo": 3.0,
    "read_docs": 5.0,
    "search": 10.0,
}
DEFAULT_TOOL_TIMEOUT = 10.0
LLM_TIMEOUT = 60.0

# --- Tool call fingerprint / repeated-call message ---
REPEATED_TOOL_CALL_MESSAGE = (
    "The identical tool call has already been attempted.\n"
    "Do not repeat it unchanged. Change the arguments, use another tool,\n"
    "or answer using the information already available."
)

# --- Failsafe message when MAX_STEPS is exceeded ---
FAILSAFE_MESSAGE = (
    "I'm sorry, this task required too many steps and I stopped to avoid "
    "running forever. Tell me what to do next."
)