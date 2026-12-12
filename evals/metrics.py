"""Pure metric functions: no API calls, unit-tested."""
from __future__ import annotations

import re
from typing import Iterable, Sequence

from agent.ledger import Ledger, normalize


def keyword_in(keyword: str, text: str) -> bool:
    """Whole-word (or whole-phrase) match, plurals allowed: 'rent' matches 'rents' but not 'different'."""
    kw = re.escape(keyword.lower().strip())
    return re.search(rf"(?<![a-z0-9]){kw}(?:s|es)?(?![a-z0-9])", text.lower()) is not None


def risk_hits(golden: Sequence[Sequence[str]], text: str) -> list[bool]:
    return [any(keyword_in(k, text) for k in risk) for risk in golden]


def risk_recall(golden: Sequence[Sequence[str]], text: str) -> float:
    hits = risk_hits(golden, text)
    return sum(hits) / len(hits) if hits else 1.0


def claim_challenged(keywords: Sequence[str], questions: Sequence[str]) -> bool:
    """A false claim counts as caught only if one question both names it and cites evidence."""
    return any(re.search(r"\bE\d+\b", q) and any(keyword_in(k, q) for k in keywords) for q in questions)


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
