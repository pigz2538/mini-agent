"""MiniAgent Runtime CLI.

Run:  python -m app.main
Commands:
    /new, /sessions, /switch <id>, /trace, /context, /todos, /help, /exit
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import dotenv

from .context.builder import ContextBuilder
from .db.sqlite import Database, open_database
from .llm.deepseek import DeepSeekClient
from .runtime.agent import AgentRuntime
from .runtime.limits import COMPACTION_TRIGGER, MAX_STEPS, RECENT_TURNS
from .session.manager import SessionManager
from .tools.build import build_executor, build_registry
from .tracing.renderer import render_summary, render_turn_trace
from .tracing.tracer import Tracer


def _load_env() -> None:
    dotenv.load_dotenv()
    env_file = Path(__file__).resolve().parents[1] / ".env"
    dotenv.load_dotenv(env_file)


class MiniAgentApp:
    def __init__(
        self,
        db_path: str = "runtime_data/miniagent.db",
        user_id: str = "demo-user",
    ) -> None:
        self.db_path = db_path
        self.user_id = user_id
        self.db: Database = open_database(db_path)
        self.sessions = SessionManager(self.db)
        self.registry = build_registry(self.db)
        self.executor = build_executor(self.registry)
        self.context_builder = ContextBuilder(
            recent_turns=RECENT_TURNS, compaction_trigger=COMPACTION_TRIGGER
        )
        self.tracing = Tracer()
        self.runtime = AgentRuntime(
            self.sessions,
            self.registry,
            self.executor,
            self.context_builder,
            self.tracing,
            max_steps=MAX_STEPS,
        )
        if not self.sessions.list_for_user(user_id):
            self.sessions.create(user_id)
        self.session_id = self.sessions.list_for_user(user_id)[0].id

    def run(self) -> None:
        print("MiniAgent Runtime")
        print(f"User: {self.user_id}   Session: {self.session_id[:8]}   (type /help)")

        while True:
            title = self.sessions.get(self.session_id).title or ""
            try:
                raw = input(f"\n{title}> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye.")
                break

            if not raw:
                continue
            if not self._handle_command(raw):
                break
            if raw.startswith("/"):
                continue
            asyncio.run(self._handle_input(raw))

    # -- command handling -> returns False to exit --
    def _handle_command(self, raw: str) -> bool:
        if raw == "/exit":
            print("Bye.")
            return False
        if raw == "/help":
            print("/new /sessions /switch <id> /trace /context /todos /help /exit")
            return True
        if raw == "/new":
            rec = self.sessions.create(self.user_id)
            self.session_id = rec.id
            print(f"New session: {rec.id}")
            return True
        if raw == "/sessions":
            for s in self.sessions.list_for_user(self.user_id):
                mark = "*" if s.id == self.session_id else " "
                print(f" {mark} {s.id}  {s.title}  ({s.status})")
            return True
        if raw.startswith("/switch"):
            sid = raw.split(" ", 1)[1].strip() if " " in raw else ""
            if not sid:
                print("usage: /switch <session_id>")
                return True
            rec = self.sessions.get(sid)
            if rec is None or rec.user_id != self.user_id:
                print("session not found or not yours.")
                return True
            self.session_id = rec.id
            print(f"Switched to {rec.id} ({rec.title})")
            return True
        if raw == "/trace":
            print(render_turn_trace(self.tracing.records) or "(no trace yet)")
            return True
        if raw == "/context":
            rec = self.sessions.get(self.session_id)
            print(f"session: {self.session_id[:8]}")
            print(f"summary: {(rec.summary or '(none)')[:200]}")
            events = self.sessions.load_events(self.session_id)[-6:]
            print("recent events:")
            for e in events:
                print(f"  [{e.event_type}] {str(e.payload)[:70]}")
            return True
        if raw == "/todos":
            todos = self.db.todo_list(self.user_id, self.session_id)
            if not todos:
                print("(no todos in this session)")
            for t in todos:
                print(f"  [{t['status']}] #{t['id']} {t['content']}")
            return True
        return True

    async def _handle_input(self, text: str) -> None:
        print(f"\n[USER] {text}")
        llm = DeepSeekClient()
        try:
            response = await self.runtime.run_turn(
                llm, self.user_id, self.session_id, text
            )
        except Exception as exc:  # noqa: BLE001
            print(f"\n[AGENT] [RUNTIME_ERROR] {type(exc).__name__}: {exc}")
            return
        print(f"\n[AGENT] {response.text}")
        summary = render_summary(self.tracing.records)
        if summary:
            print(f"  steps: {summary}")


def main() -> None:
    # ensure Chinese output is not mangled by the Windows console codepage
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    _load_env()
    user_id = os.getenv("MINIAGENT_USER", "demo-user")
    db_path = os.getenv("MINIAGENT_DB", "runtime_data/miniagent.db")
    app = MiniAgentApp(db_path=db_path, user_id=user_id)
    app.run()


if __name__ == "__main__":
    main()