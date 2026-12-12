"""Evidence ledger: the code-owned source of truth for what the agent may cite.

Claude never writes URLs. It cites search results by ref (R#) when recording,
and evidence by id (E#) afterwards. Every rule here is plain code so it can be
unit-tested and cannot be talked around by a prompt.
"""
from __future__ import annotations

import copy
import re
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .models import ANGLES, Evidence, SearchResult

STALE_DAYS = 548  # 18 months
# Only these source types can confirm a fact, and never with a weak number behind it.
CONFIRMING_TYPES = {"independent_data", "news"}
WEAK_NUMBERS = {"unattributed", "self_interested"}

# A number in prose: "$46,000", "46k", "19.8%", "2026", "17th", "$1.5 million", "(313) 876-0135".
_NUM_RE = re.compile(r"(?<![\w.])(\$)?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?:st|nd|rd|th)?"
                     r"\s?(k\b|K\b|million\b|M\b|billion\b|bn\b)?(%)?")
_MULT = {"k": 1e3, "K": 1e3, "million": 1e6, "M": 1e6, "billion": 1e9, "bn": 1e9}
_QUOTE_CHARS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                              "–": "-", "—": "-", " ": " "})


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTE_CHARS)).strip().lower()


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def normalize_url(url: str) -> str:
    """Same page, same key: lowercase host, no www, no fragment, no tracking params, no trailing slash."""
    p = urlparse(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")])
    path = p.path.rstrip("/") or "/"
    return urlunparse(("https" if p.scheme in ("http", "https") else p.scheme, domain_of(url), path, "",
                       query, ""))


def numbers_in(text: str) -> set[float]:
    """Significant numbers in text, as values. Small bare counts (< 10) are ignored as too common."""
    out = set()
    for m in _NUM_RE.finditer(text or ""):
        dollar, digits, mult, pct = m.groups()
        value = float(digits.replace(",", "")) * _MULT.get(mult or "", 1)
        if value >= 10 or dollar or pct:
            out.add(round(value, 2))
    return out


def unsupported_numbers(finding: str, *sources: str) -> list[str]:
    """Numbers in the finding that appear in none of the sources (quote, page text)."""
    known: set[float] = set()
    for s in sources:
        known |= numbers_in(s)
    bad = []
    for m in _NUM_RE.finditer(finding or ""):
        token = m.group(0).strip()
        vals = numbers_in(token)
        if vals and not vals <= known:
            bad.append(token)
    return bad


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
        self.queries: list[str] = []  # normalized queries already searched (shared by every tool user)
        self.shown: set[str] = set()  # refs whose text the research agent has already been shown
        self._by_url: dict[str, str] = {}
        self._lock = threading.Lock()

    def __deepcopy__(self, memo) -> "Ledger":
        """Copy everything but the lock (locks can't be copied), e.g. to fork a session for evals."""
        new = Ledger()
        for name in ("results", "evidence", "queries", "shown", "_by_url"):
            setattr(new, name, copy.deepcopy(getattr(self, name), memo))
        return new

    # ---- search results -------------------------------------------------
    def add_results(self, raw: Iterable[dict], query: str) -> list[SearchResult]:
        with self._lock:
            return self._add_results(raw, query)

    def _add_results(self, raw: Iterable[dict], query: str) -> list[SearchResult]:
        """One ref per page: a URL seen before returns its existing ref, with any new text merged in."""
        added: list[SearchResult] = []
        for r in raw:
            url = r.get("url") or ""
            if not url:
                continue
            content = r.get("content") or r.get("raw_content") or ""
            key = normalize_url(url)
            if key in self._by_url:
                sr = self.results[self._by_url[key]]
                if content and normalize(content) not in normalize(sr.content):
                    sr.content = f"{sr.content}\n\n{content}".strip()
                    self.shown.discard(sr.ref)  # new text: show it again
                sr.published_date = sr.published_date or r.get("published_date")
                sr.title = sr.title or r.get("title") or ""
            else:
                sr = SearchResult(ref=f"R{len(self.results) + 1}", url=url, title=r.get("title") or "",
                                  content=content, published_date=r.get("published_date"), query=query)
                self.results[sr.ref] = sr
                self._by_url[key] = sr.ref
            if sr not in added:
                added.append(sr)
        return added

    def ref_for_url(self, url: str) -> Optional[str]:
        return self._by_url.get(normalize_url(url))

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
        bad_nums = unsupported_numbers(finding, quote, sr.content, sr.title, sr.url)  # titles/URLs hold addresses
        if bad_nums:
            raise RecordError(f"The finding states figures that are not in {ref}: {bad_nums}. Write only what "
                              "the source says, with its exact figures; do not add comparisons or estimates.")
        for ev in self.evidence.values():
            if ev.url == sr.url and normalize(ev.quote) == normalize(quote):
                raise RecordError(f"Already recorded as {ev.id}. Record a different fact.")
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

    def source_text(self, eid: str) -> str:
        """Everything the cited page said: finding, quote and the full text Tavily returned."""
        ev = self.evidence[eid]
        ref = self.ref_for_url(ev.url)
        page = self.results[ref].content if ref else ""
        return f"{ev.finding}\n{ev.quote}\n{page}"

    def confidence(self, eid: str, now: Optional[datetime] = None) -> str:
        ev = self.evidence[eid]
        now = now or datetime.now(timezone.utc)
        contested = bool(ev.contradicts) or any(eid in o.contradicts for o in self.evidence.values())
        if contested:
            return "contested"
        d = _parse_date(ev.published_date)
        if d and (now - d).days > STALE_DAYS:
            return "stale"
        if ev.number_origin not in WEAK_NUMBERS:
            domains = {o.domain for o in self.evidence.values()
                       if o.topic_key == ev.topic_key and o.source_type in CONFIRMING_TYPES
                       and o.number_origin not in WEAK_NUMBERS}
            if len(domains) >= 2:
                return "confirmed"
        if d is None:
            return "undated"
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

    def dated_share(self) -> float:
        """Share of evidence with a known publication date (1.0 when there is no evidence)."""
        evs = list(self.evidence.values())
        return sum(_parse_date(e.published_date) is not None for e in evs) / len(evs) if evs else 1.0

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

    def results_block(self, refs: Iterable[str], max_chars: int = 700, skip_shown: bool = False,
                      long_refs: Iterable[str] = (), long_chars: int = 3000) -> str:
        """Render results for a prompt. With skip_shown, pages the agent already read appear as one line."""
        out, long_refs = [], set(long_refs)
        for ref in dict.fromkeys(refs):
            r = self.results[ref]
            head = f"[{r.ref}] {r.title} ({domain_of(r.url)}; date={r.published_date or 'unknown'})"
            if skip_shown and ref in self.shown:
                out.append(f"{head}\n(already shown above)")
                continue
            if skip_shown:
                self.shown.add(ref)
            out.append(f"{head}\n{r.content[:long_chars if ref in long_refs else max_chars]}")
        return "\n\n".join(out) if out else "(no results)"
