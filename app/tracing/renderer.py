"""Pretty-print trace records and CLI help for human consumption."""

from __future__ import annotations

from typing import Any


def render_turn_trace(records: list[dict[str, Any]]) -> str:
    """Render a list of trace records into a readable block."""
    lines: list[str] = []
    for r in records:
        t = r.get("type")
        status = r.get("status")
        ms = r.get("duration_ms")
        step = r.get("step")

        if t == "llm":
            lines.append(f"STEP {step} — LLM")
            lines.append(f"  decision: {status}")
            for key in ("tool",):
                if r.get(key):
                    lines.append(f"  {key}: {r[key]}")
            if r.get("reasoning"):
                lines.append(f"  reasoning: {str(r['reasoning'])[:160]}")
        elif t == "tool":
            lines.append(f"STEP {step} — TOOL ({r.get('tool')})")
            lines.append(f"  status: {status}")
            lines.append(f"  duration: {ms} ms")
            if r.get("arguments"):
                lines.append(f"  args: {r['arguments']}")
            if r.get("result") is not None:
                lines.append(f"  result: {_clip(r['result'])}")
    return "\n".join(lines)


def render_summary(records: list[dict[str, Any]]) -> str:
    """One-line-per-step compact summary, safe for CLI status lines."""
    lines: list[str] = []
    for r in records:
        t = r.get("type")
        status = r.get("status")
        ms = r.get("duration_ms")
        if t == "llm":
            lines.append(f"[{status}]")
        elif t == "tool":
            lines.append(f"[{r.get('tool')}:{status} {ms}ms]")
    return " ".join(lines)


def _clip(obj: Any, limit: int = 200) -> str:
    import json

    try:
        s = json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        s = str(obj)
    return s if len(s) <= limit else s[:limit] + "…"