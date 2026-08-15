"""Pytest fixtures: temp DB + assembled runtime components."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

# ensure project root on sys.path so `import app` works
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.context.builder import ContextBuilder  # noqa: E402
from app.db.sqlite import open_database  # noqa: E402
from app.runtime.agent import AgentRuntime  # noqa: E402
from app.runtime.limits import COMPACTION_TRIGGER, MAX_STEPS, RECENT_TURNS  # noqa: E402
from app.session.manager import SessionManager  # noqa: E402
from app.tools.build import build_executor, build_registry  # noqa: E402
from app.tracing.tracer import Tracer  # noqa: E402

from .helpers import FakeLLM  # noqa: E402


@pytest.fixture
def db(tmp_path):
    return open_database(tmp_path / "test.db")


@pytest.fixture
def sessions(db):
    return SessionManager(db)


@pytest.fixture
def registry(db):
    return build_registry(db)


@pytest.fixture
def executor(registry):
    return build_executor(registry)


@pytest.fixture
def context_builder():
    return ContextBuilder(recent_turns=RECENT_TURNS, compaction_trigger=COMPACTION_TRIGGER)


@pytest.fixture
def tracer():
    return Tracer()


def make_runtime(
    db,
    max_steps=MAX_STEPS,
    max_identical=2,
):
    sessions = SessionManager(db)
    registry = build_registry(db)
    executor = build_executor(registry)
    cb = ContextBuilder(
        recent_turns=RECENT_TURNS, compaction_trigger=COMPACTION_TRIGGER
    )
    tr = Tracer()
    runtime = AgentRuntime(
        sessions, registry, executor, cb, tr,
        max_steps=max_steps, max_identical_tool_calls=max_identical,
    )
    session = sessions.create("u1", title="test")
    return runtime, sessions, registry, executor, cb, tr, session


@pytest.fixture
def runtime_ctx(db):
    return make_runtime(db)


def run_async(coro):
    return asyncio.run(coro)