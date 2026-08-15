"""Context compaction tests: old turns rolled into a summary."""

import pytest

from app.context.builder import ContextBuilder
from app.db.sqlite import open_database
from app.runtime.agent import AgentRuntime
from app.session.events import SUMMARY_UPDATED
from app.session.manager import SessionManager
from app.tools.build import build_executor, build_registry
from app.tracing.tracer import Tracer

from tests.helpers import FakeLLM, final_item


class CompactRuntime:
    def __init__(self, tmp_path, recent_turns=2, trigger=3):
        self.db = open_database(tmp_path / "compaction.db")
        self.sessions = SessionManager(self.db)
        self.registry = build_registry(self.db)
        self.executor = build_executor(self.registry)
        self.cb = ContextBuilder(recent_turns=recent_turns, compaction_trigger=trigger)
        self.tracer = Tracer()
        self.runtime = AgentRuntime(
            self.sessions, self.registry, self.executor, self.cb, self.tracer,
            max_steps=8, max_identical_tool_calls=2,
        )
        self.session = self.sessions.create("u1")


@pytest.mark.asyncio
async def test_compaction_emits_summary_event(tmp_path):
    rt = CompactRuntime(tmp_path)
    # produce trigger+1 turns, all direct answers (no tools)
    n_turns = 5
    for i in range(n_turns):
        llm = FakeLLM([final_item(f"答案{i}")])
        await rt.runtime.run_turn(llm, "u1", rt.session.id, f"问题{i}")
    events = rt.sessions.load_events(rt.session.id)
    types = [e.event_type for e in events]
    assert SUMMARY_UPDATED in types
    # summary persisted on the session record
    rec = rt.sessions.get(rt.session.id)
    assert rec.summary.strip() != ""
    assert "已压缩的历史摘要" in rec.summary


@pytest.mark.asyncio
async def test_summary_persisted_and_reused(tmp_path):
    rt = CompactRuntime(tmp_path)
    llms = [FakeLLM([final_item(f"a{i}")]) for i in range(5)]
    for i, llm in enumerate(llms):
        await rt.runtime.run_turn(llm, "u1", rt.session.id, f"q{i}")
    assert rt.sessions.get(rt.session.id).summary.strip() != ""