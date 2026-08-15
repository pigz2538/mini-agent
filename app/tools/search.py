"""Search tool with a pluggable backend. Default backend is a file-backed mock."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .base import make_tool


@dataclass
class SearchResult:
    title: str
    snippet: str
    url: str | None = None


class SearchBackend(Protocol):
    def search(self, query: str) -> list[SearchResult]: ...


class MockSearchBackend:
    """Loads a JSON map of query -> answer-ish entry from disk."""

    def __init__(self, data_path: str | Path | None = None) -> None:
        if data_path is None:
            candidates = [
                Path(__file__).resolve().parents[1] / "data" / "search_mock.json",
                Path("data") / "search_mock.json",
            ]
            data_path = next((p for p in candidates if p.exists()), candidates[0])
        self.data_path = Path(data_path)
        self.entries: dict[str, dict] = {}
        if self.data_path.exists():
            self.entries = json.loads(self.data_path.read_text(encoding="utf-8"))

    def search(self, query: str) -> list[SearchResult]:
        q = query.strip().lower()
        hits: list[SearchResult] = []
        for key, value in self.entries.items():
            if q in key.lower() or (isinstance(value, dict) and q in str(value).lower()):
                if isinstance(value, dict):
                    hits.append(
                        SearchResult(
                            title=value.get("title", key),
                            snippet=value.get("snippet", ""),
                            url=value.get("url"),
                        )
                    )
                else:
                    hits.append(SearchResult(title=key, snippet=str(value)))
        return hits[:10]


def _make_search_tool(backend: SearchBackend | None = None):
    backend = backend or MockSearchBackend()

    async def _search_handler(query: str) -> dict:
        results = backend.search(query)
        if not results:
            return {"query": query, "results": [], "total": 0}
        return {
            "query": query,
            "results": [
                {"title": r.title, "snippet": r.snippet, "url": r.url}
                for r in results
            ],
            "total": len(results),
        }

    return make_tool(
        name="search",
        description="Search for information. Returns a list of matching results "
        "from the knowledge base.",
        parameters_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        handler=_search_handler,
        timeout=3.0,
    )


search_tool = _make_search_tool()