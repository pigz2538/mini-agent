"""Integration tests that call the real DeepSeek API.

These are gated behind `-m integration` (pytest.ini) and are auto-skipped when
DEEPSEEK_API_KEY is not set.

Run:  pytest -m integration
"""

import os

import pytest

from app.llm.deepseek import DeepSeekClient
from app.runtime.models import LLMMessage

from tests.conftest import make_runtime

pytestmark = pytest.mark.integration

_has_key = bool(os.getenv("DEEPSEEK_API_KEY"))


def _client():
    return DeepSeekClient()


@pytest.mark.skipif(not _has_key, reason="DEEPSEEK_API_KEY not set")
async def test_direct_answer():
    llm = _client()
    resp = await llm.complete(
        [LLMMessage(role="user", content="用一句话介绍你自己。")],
        tools=None,
    )
    assert resp.content and resp.content.strip()


@pytest.mark.skipif(not _has_key, reason="DEEPSEEK_API_KEY not set")
async def test_single_tool_call_loop(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = _client()
    resp = await runtime.run_turn(llm, "u1", session.id, "帮我计算 23 * 17")
    assert resp.text and resp.text.strip()


@pytest.mark.skipif(not _has_key, reason="DEEPSEEK_API_KEY not set")
async def test_multi_tool_loop(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = _client()
    resp = await runtime.run_turn(
        llm, "u1", session.id, "查一下武汉天气，如果有雨就帮我添加一个带伞的待办"
    )
    assert resp.text and resp.text.strip()


@pytest.mark.skipif(not _has_key, reason="DEEPSEEK_API_KEY not set")
async def test_tool_followup(db):
    runtime, sessions, _, _, _, _, session = make_runtime(db)
    llm = _client()
    await runtime.run_turn(llm, "u1", session.id, "查武汉和长沙今天的天气")
    resp2 = await runtime.run_turn(llm, "u1", session.id, "哪个更适合出门？")
    assert resp2.text and resp2.text.strip()