"""Tavily calls wrapped with the budget, one retry, and tracing. Never raises."""
from __future__ import annotations

import time
from typing import Optional

from .budget import Budget
from .ledger import Ledger
from .models import SearchResult
from .trace import Tracer

MAX_EXTRACT_CHARS = 6000


class TavilyTools:
    def __init__(self, client, budget: Budget, tracer: Tracer, ledger: Ledger) -> None:
        self.client, self.budget, self.tracer, self.ledger = client, budget, tracer, ledger

    def _call(self, kind: str, fn, **kwargs) -> Optional[dict]:
        if not self.budget.try_tavily():
            self.tracer.log("budget_refused", tool=kind, args=kwargs, budget=self.budget.status())
            return None
        for attempt in (1, 2):
            t0 = time.monotonic()
            try:
                resp = fn(**kwargs)
                self.tracer.log("tool_call", tool=kind, args=kwargs, attempt=attempt,
                                ms=int((time.monotonic() - t0) * 1000),
                                n_results=len(resp.get("results", [])))
                return resp
            except Exception as e:  # network, rate limit, bad request
                self.tracer.log("tool_error", tool=kind, args=kwargs, attempt=attempt, error=repr(e)[:300])
        return None

    def search(self, query: str, topic: str = "general", time_range: Optional[str] = None) -> list[SearchResult]:
        kwargs = dict(query=query, search_depth="advanced", max_results=6, topic=topic)
        if time_range:
            kwargs["time_range"] = time_range
        resp = self._call("search", self.client.search, **kwargs)
        return self.ledger.add_results(resp.get("results", []), query) if resp else []

    def extract(self, urls: list[str]) -> list[SearchResult]:
        resp = self._call("extract", self.client.extract, urls=urls[:5])
        if not resp:
            return []
        rows = [{"url": r.get("url"), "title": r.get("url"),
                 "content": (r.get("raw_content") or "")[:MAX_EXTRACT_CHARS]}
                for r in resp.get("results", [])]
        return self.ledger.add_results(rows, query=f"extract:{','.join(urls[:5])}")
