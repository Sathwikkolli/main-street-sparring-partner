"""Pure metric functions: no API calls, unit-tested."""
from __future__ import annotations

import re
from typing import Iterable, Sequence

from agent.ledger import Ledger, normalize


def risk_hits(golden: Sequence[Sequence[str]], text: str) -> list[bool]:
    t = text.lower()
    return [any(k.lower() in t for k in risk) for risk in golden]


def risk_recall(golden: Sequence[Sequence[str]], text: str) -> float:
    hits = risk_hits(golden, text)
    return sum(hits) / len(hits) if hits else 1.0


def rate(values: Iterable[bool]) -> float:
    v = list(values)
    return sum(v) / len(v) if v else 0.0


def agreement(human: Sequence[bool], model: Sequence[bool]) -> float:
    assert len(human) == len(model) and human, "need equal, non-empty label lists"
    return sum(h == m for h, m in zip(human, model)) / len(human)


def quote_verified_rate(ledger: Ledger) -> float:
    """Independent re-check that every quote appears in the stored source text."""
    evs = list(ledger.evidence.values())
    if not evs:
        return 1.0
    by_url = {}
    for r in ledger.results.values():
        by_url.setdefault(r.url, []).append(normalize(r.content))
    return rate(any(normalize(e.quote) in c for c in by_url.get(e.url, [])) for e in evs)


def invalid_cites(texts: Iterable[str], valid_ids: set[str]) -> int:
    return sum(1 for t in texts for i in re.findall(r"\bE\d+\b", t) if i not in valid_ids)


def status_consistency(runs: Sequence[Sequence[str]]) -> float:
    """Share of areas whose status was identical in every repeat."""
    if len(runs) < 2:
        return 1.0
    return rate(len(set(col)) == 1 for col in zip(*runs))
