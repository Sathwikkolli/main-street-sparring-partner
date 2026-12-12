"""Evidence ledger: the code-owned source of truth for what the agent may cite.

Claude never writes URLs. It cites search results by ref (R#) when recording,
and evidence by id (E#) afterwards. Every rule here is plain code so it can be
unit-tested and cannot be talked around by a prompt.
"""
from __future__ import annotations

import re
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional
from urllib.parse import urlparse

from .models import ANGLES, Evidence, SearchResult

STALE_DAYS = 548  # 18 months
_QUOTE_CHARS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                              "–": "-", "—": "-", " ": " "})


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTE_CHARS)).strip().lower()


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _parse_date(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = datetime.strptime(s.strip(), fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


class RecordError(Exception):
    """Raised when a finding breaks a rule; the message goes back to Claude."""


class Ledger:
    def __init__(self) -> None:
        self.results: dict[str, SearchResult] = {}
        self.evidence: dict[str, Evidence] = {}
        self._lock = threading.Lock()

    # ---- search results -------------------------------------------------
    def add_results(self, raw: Iterable[dict], query: str) -> list[SearchResult]:
        with self._lock:
            return self._add_results(raw, query)

    def _add_results(self, raw: Iterable[dict], query: str) -> list[SearchResult]:
        added = []
        for r in raw:
            url = r.get("url") or ""
            if not url:
                continue
            ref = f"R{len(self.results) + 1}"
            content = r.get("content") or r.get("raw_content") or ""
            sr = SearchResult(ref=ref, url=url, title=r.get("title") or "", content=content,
                              published_date=r.get("published_date"), query=query)
            self.results[ref] = sr
            added.append(sr)
        return added

    # ---- evidence ---------------------------------------------------------
    def record(self, ref: str, angle: str, finding: str, quote: str, source_type: str,
               topic_key: str, number_origin: Optional[str] = None,
               contradicts: Iterable[str] = ()) -> Evidence:
        if ref not in self.results:
            raise RecordError(f"Unknown result ref {ref!r}. Cite a ref from the search results.")
        if angle not in ANGLES:
            raise RecordError(f"Unknown angle {angle!r}. Use one of {ANGLES}.")
        quote = (quote or "").strip()
        if len(quote) < 15:
            raise RecordError("Quote too short: copy at least one full phrase verbatim from the result.")
        sr = self.results[ref]
        if normalize(quote) not in normalize(sr.content):
            raise RecordError(f"Quote not found verbatim in {ref}. Copy text exactly from that result.")
        bad = [c for c in contradicts if c not in self.evidence]
        if bad:
            raise RecordError(f"contradicts lists unknown evidence ids {bad}.")
        eid = f"E{len(self.evidence) + 1}"
        ev = Evidence(id=eid, angle=angle, finding=finding, quote=quote, url=sr.url,
                      domain=domain_of(sr.url), query=sr.query, source_type=source_type,
                      published_date=sr.published_date, number_origin=number_origin,
                      contradicts=list(contradicts), topic_key=topic_key.strip().lower())
        self.evidence[eid] = ev
        return ev

    def confidence(self, eid: str, now: Optional[datetime] = None) -> str:
        ev = self.evidence[eid]
        now = now or datetime.now(timezone.utc)
        contested = bool(ev.contradicts) or any(eid in o.contradicts for o in self.evidence.values())
        if contested:
            return "contested"
        d = _parse_date(ev.published_date)
        if d and (now - d).days > STALE_DAYS:
            return "stale"
        domains = {o.domain for o in self.evidence.values()
                   if o.topic_key == ev.topic_key and o.source_type != "company_self"}
        if len(domains) >= 2:
            return "confirmed"
        return "single_source"

    def coverage(self) -> dict[str, str]:
        by_angle: dict[str, list[str]] = defaultdict(list)
        for ev in self.evidence.values():
            by_angle[ev.angle].append(ev.id)
        out = {}
        for a in ANGLES:
            ids = by_angle.get(a, [])
            if not ids:
                out[a] = "none"
            elif any(self.confidence(i) == "confirmed" for i in ids):
                out[a] = "strong"
            else:
                out[a] = "thin"
        return out

    def split_ids(self, ids: Iterable[str]) -> tuple[list[str], list[str]]:
        valid, invalid = [], []
        for i in ids:
            (valid if i in self.evidence else invalid).append(i)
        return valid, invalid

    # ---- prompt rendering -------------------------------------------------
    def evidence_block(self) -> str:
        if not self.evidence:
            return "(no evidence found)"
        lines = []
        for ev in self.evidence.values():
            num = f" number_origin={ev.number_origin}" if ev.number_origin else ""
            lines.append(f"[{ev.id}] ({ev.angle}; {ev.source_type}; {self.confidence(ev.id)};"
                         f" {ev.domain}; date={ev.published_date or 'unknown'}{num}) {ev.finding}"
                         f' | quote: "{ev.quote}"')
        return "\n".join(lines)

    def results_block(self, refs: Iterable[str], max_chars: int = 700) -> str:
        out = []
        for ref in refs:
            r = self.results[ref]
            out.append(f"[{r.ref}] {r.title} ({domain_of(r.url)}; date={r.published_date or 'unknown'})\n"
                       f"{r.content[:max_chars]}")
        return "\n\n".join(out) if out else "(no results)"
