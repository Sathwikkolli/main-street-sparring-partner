"""Tavily calls wrapped with the budget, one retry, de-duplication and tracing. Never raises."""
from __future__ import annotations

import re
import time
from typing import Optional

from .budget import Budget
from .ledger import Ledger
from .models import SearchResult
from .trace import Tracer

MAX_EXTRACT_CHARS = 6000
MAX_EXTRACT_URLS = 3
DUPLICATE_QUERY_OVERLAP = 0.8  # word overlap at which a new query counts as a repeat


def query_words(q: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", q.lower()))


def is_repeat_query(q: str, previous: list[str]) -> bool:
    """True if q has (nearly) the same words as a query already run."""
    words = query_words(q)
    if not words:
        return False
    for p in previous:
        other = query_words(p)
        if other and len(words & other) / len(words | other) >= DUPLICATE_QUERY_OVERLAP:
            return True
    return False


class TavilyTools:
    def __init__(self, client, budget: Budget, tracer: Tracer, ledger: Ledger) -> None:
        self.client, self.budget, self.tracer, self.ledger = client, budget, tracer, ledger
        self.last_status = "ok"  # ok | duplicate | budget | error: why the last call returned what it did

    def _call(self, kind: str, fn, **kwargs) -> Optional[dict]:
        if not self.budget.try_tavily():
            self.tracer.log("budget_refused", tool=kind, args=kwargs, budget=self.budget.status())
            self.last_status = "budget"
            return None
        for attempt in (1, 2):
            t0 = time.monotonic()
            try:
                resp = fn(**kwargs)
                self.tracer.log("tool_call", tool=kind, args=kwargs, attempt=attempt,
                                ms=int((time.monotonic() - t0) * 1000),
                                n_results=len(resp.get("results", [])))
                self.last_status = "ok"
                return resp
            except Exception as e:  # network, rate limit, bad request
                self.tracer.log("tool_error", tool=kind, args=kwargs, attempt=attempt, error=repr(e)[:300])
        self.last_status = "error"
        return None

    def search(self, query: str, topic: str = "general", time_range: Optional[str] = None) -> list[SearchResult]:
        if is_repeat_query(query, self.ledger.queries):
            self.tracer.log("duplicate_query", query=query)
            self.last_status = "duplicate"
            return []
        self.ledger.queries.append(query)
        kwargs = dict(query=query, search_depth="advanced", max_results=6, topic=topic)
        if time_range:
            kwargs["time_range"] = time_range
        resp = self._call("search", self.client.search, **kwargs)
        if not resp:
            return []
        before = len(self.ledger.results)
        rows = self.ledger.add_results(resp.get("results", []), query)
        self.tracer.log("search_yield", query=query, n_results=len(rows),
                        n_new_urls=len(self.ledger.results) - before)
        return rows

    def extract(self, urls: list[str]) -> list[SearchResult]:
        urls = urls[:MAX_EXTRACT_URLS]
        resp = self._call("extract", self.client.extract, urls=urls)
        if not resp:
            return []
        rows = [{"url": r.get("url"), "title": r.get("url"),
                 "content": (r.get("raw_content") or "")[:MAX_EXTRACT_CHARS]}
                for r in resp.get("results", [])]
        return self.ledger.add_results(rows, query=f"extract:{','.join(urls)}")
