"""Wires the phases together. Used by both the UI and the eval runner."""
from __future__ import annotations

import copy
import html
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import interrogate, intake, readiness, research
from .budget import Budget
from .ledger import Ledger
from .llm import LLM
from .models import PitchProfile, Question, Readiness, Turn
from .tools import TavilyTools
from .trace import Tracer

ROOT = Path(__file__).resolve().parent.parent
KEY_NAMES = ("ANTHROPIC_API_KEY", "TAVILY_API_KEY")
KEY_PREFIXES = {"ANTHROPIC_API_KEY": "sk-ant-", "TAVILY_API_KEY": "tvly-"}


def load_keys() -> list[str]:
    """Load keys from .env, then Windows user env vars (for shells started before they were set).
    Whitespace pasted along with a key is stripped. Returns the names still missing."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                for name in KEY_NAMES:
                    if not os.environ.get(name, "").strip():
                        try:
                            os.environ[name] = winreg.QueryValueEx(k, name)[0]
                        except FileNotFoundError:
                            pass
        except OSError:
            pass
    for name in KEY_NAMES:
        if name in os.environ:
            os.environ[name] = os.environ[name].strip()
    return [n for n in KEY_NAMES if not os.environ.get(n)]


def key_problems() -> list[tuple[str, str]]:
    """(level, message) for each problem with the configured keys; level is 'error' (can't run) or
    'warning'. Messages never include the key itself."""
    problems = []
    for name in KEY_NAMES:
        value = os.environ.get(name, "")
        if not value:
            problems.append(("error", f"{name} is missing. Add it to .env (see .env.example), or to the app's secrets when deployed."))
        elif re.search(r"\s", value):
            problems.append(("error", f"{name} contains a space or line break. Copy the key again."))
        elif not value.startswith(KEY_PREFIXES[name]):
            problems.append(("warning", f"{name} doesn't start with '{KEY_PREFIXES[name]}'. "
                                        "If the meeting fails, check the key."))
    return problems


def safe_error(e: BaseException) -> str:
    """A short error description with any API key value removed, safe to show on screen."""
    text = f"{type(e).__name__}: {e}"
    for name in KEY_NAMES:
        value = os.environ.get(name, "")
        if len(value) >= 8:
            text = text.replace(value, "[REDACTED]")
    text = re.sub(r"(sk-ant-|tvly-)[A-Za-z0-9_\-]{6,}", r"\1[REDACTED]", text)
    return text[:400]


def make_clients():
    import anthropic
    from tavily import TavilyClient
    load_keys()
    # Always talk to the public API with the user's own key, even if a parent process set a proxy URL.
    # A stalled request fails after 30 s and is retried twice, so the founder is never left waiting minutes.
    claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=30.0, max_retries=2,
                                 base_url=os.environ.get("SPARRING_ANTHROPIC_BASE_URL", "https://api.anthropic.com"))
    return claude, TavilyClient(api_key=os.environ["TAVILY_API_KEY"])


class Session:
    def __init__(self, claude, tavily, trace_dir: Optional[Path] = ROOT / "traces") -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.trace_dir = trace_dir
        self.tracer = Tracer(trace_dir / f"{stamp}.jsonl" if trace_dir else None)
        self.claude, self.tavily = claude, tavily
        self.llm = LLM(claude, self.tracer)
        self.ledger = Ledger()
        self.profile: Optional[PitchProfile] = None
        self.turns: list[Turn] = []
        self.report: Optional[Readiness] = None
        self.claim_budget = Budget(max_tavily=3, max_seconds=3600)
        self.checked_claims: list[str] = []

    def start(self, pitch: str, on_event: Optional[Callable[[str], None]] = None) -> PitchProfile:
        self.tracer.log("pitch", text=pitch)
        self.profile = intake.run(self.llm, pitch)
        if not self.profile.is_valid:
            return self.profile
        budget = Budget()
        tools = TavilyTools(self.tavily, budget, self.tracer, self.ledger)
        research.run(self.claude, tools, self.ledger, self.profile, budget, self.tracer, on_event)
        self._next_question()
        return self.profile

    def fork(self) -> "Session":
        """A copy that shares the research but starts the conversation fresh (for evals: every simulated
        founder faces the same evidence and the same first question)."""
        other = Session(self.claude, self.tavily, self.trace_dir)
        other.profile = self.profile.model_copy(deep=True) if self.profile else None
        other.ledger = copy.deepcopy(self.ledger)
        other.turns = [Turn(**t.model_dump(exclude={"answer", "claim_check_query", "new_evidence"}))
                       for t in self.turns[:1]]
        other.tracer.log("forked", from_trace=str(self.tracer.path) if self.tracer.path else None)
        return other

    def _check_answer(self, turn: Turn) -> None:
        """Live check of one local, factual claim in the founder's answer, before the next question."""
        claim = interrogate.pick_claim(self.llm, self.profile, turn.answer, self.checked_claims)
        if claim is None:
            return
        self.checked_claims.append(claim.claim)
        tools = TavilyTools(self.tavily, self.claim_budget, self.tracer, self.ledger)
        turn.claim_check_query = claim.claim
        turn.new_evidence = interrogate.check_claim(self.llm, tools, self.ledger, claim)
        self.tracer.log("claim_checked", round=turn.round, claim=claim.claim, query=claim.search_query,
                        angle=claim.angle, new_evidence=turn.new_evidence)

    def _next_question(self) -> Question:
        n = len(self.turns) + 1
        q = interrogate.ask(self.llm, self.profile, self.ledger, self.turns, n)
        self.turns.append(Turn(round=n, question=q.question, cites=q.cites, area=q.area))
        self.tracer.log("question", round=n, question=q.question, cites=q.cites, area=q.area)
        return q

    @property
    def done(self) -> bool:
        return self.report is not None

    def answer(self, text: str) -> None:
        turn = self.turns[-1]
        if not turn.answer:  # a retry after an error must not re-record the answer or re-check the claim
            turn.answer = text
            self.tracer.log("answer", round=turn.round, text=text)
            self._check_answer(turn)
        if len(self.turns) < interrogate.ROUNDS:
            self._next_question()
        else:
            self.report = readiness.run(self.llm, self.profile, self.ledger, self.turns)
            self.tracer.log("report", report=self.report.model_dump())


# ---- rendering model text safely -----------------------------------------------------------------

_MD_LINK = re.compile(r"!?\[([^\]]*)\]\((?:[^()\s]|\([^()\s]*\))*\)")
_BARE_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\]]+", re.I)
_CITE_GROUP = re.compile(r"\[((?:E\d+)(?:\s*,\s*E\d+)*)\]")


def strip_links(text: str) -> str:
    """Remove every link the model wrote: [text](url) keeps only its text, bare URLs are dropped.
    Only evidence links added afterwards by link_cites survive."""
    text = _MD_LINK.sub(lambda m: m.group(1), text or "")
    return _BARE_URL.sub("", text)


def link_cites(text: str, ledger: Ledger) -> str:
    """Strip model-written links, then turn [E3] and [E1, E2] into links to the evidence source.
    Only ids in the ledger become links; unknown ids are removed."""
    def sub(m):
        links = []
        for eid in re.findall(r"E\d+", m.group(1)):
            ev = ledger.evidence.get(eid)
            if ev:
                links.append(f"[[{eid}]]({ev.url})")
        return " ".join(links)
    return _CITE_GROUP.sub(sub, strip_links(text))


def render(text: str, ledger: Ledger) -> str:
    """Model text made safe for st.markdown, including with unsafe_allow_html: links stripped, HTML escaped,
    then evidence links added by code."""
    return link_cites(html.escape(strip_links(text), quote=False), ledger)


def report_markdown(s: Session) -> str:
    """The whole meeting as a Markdown file the founder can keep, print or share."""
    lg, p = s.ledger, s.profile
    out = ["# Ready to open? Main Street Sparring Partner report", ""]
    if p:
        out += [f"**Business:** {p.product}  ", f"**Location:** {p.location}"
                + (" (assumed; the pitch didn't say)" if p.location_assumed else ""), ""]
    out += ["## The meeting", ""]
    for t in s.turns:
        out += [f"**Round {t.round}, advisor:** {link_cites(t.question, lg)}", "",
                f"**You:** {t.answer or '(no answer)'}", ""]
        if t.claim_check_query:
            out += [f"*Checked your claim \"{t.claim_check_query}\": {', '.join(t.new_evidence) or 'nothing found'}*",
                    ""]
    if s.report:
        r = s.report
        if r.strengths:
            out += ["## What you already have going for you", ""]
            out += [f"- {strip_links(x.text)} ({', '.join(x.cites)})" for x in r.strengths] + [""]
        out += ["## Readiness by area", ""]
        for a in r.areas:
            out += [f"### {a.area}: {a.status} ({a.met}/{a.total} checks, evidence {a.evidence_strength})", ""]
            out += [f"- {'[x]' if c.met else '[ ]'} {c.check}: {strip_links(c.note)} {' '.join(c.cites)}"
                    for c in a.checks] + [""]
        out += ["## Do these before you sign a lease", ""] + [f"- {link_cites(g, lg)}" for g in r.top_gaps] + [""]
        if r.homework:
            out += ["## Homework", ""]
            out += [f"- **{strip_links(h.item)}**: {strip_links(h.why)} How: {link_cites(h.how, lg)}"
                    + (f" ([source]({h.url}))" if h.url else "") for h in r.homework] + [""]
        out += ["## Who to call next", ""]
        out += [f"- [{strip_links(c.name)}]({c.url})" + (f", {c.phone}" if c.phone else "")
                + f": {strip_links(c.why)}" for c in r.contacts] or ["- No official contacts found in the research."]
        out += [""]
    out += ["## Sources", ""]
    for ev in lg.evidence.values():
        out.append(f"- [{ev.id}] \"{ev.quote}\" ({lg.confidence(ev.id)}) [{ev.domain}]({ev.url})")
    out += ["", "*How prepared you are, area by area. Not a prediction of whether the business succeeds.*"]
    return "\n".join(out) + "\n"
