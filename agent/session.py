"""Wires the phases together. Used by both the UI and the eval runner."""
from __future__ import annotations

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


def load_keys() -> list[str]:
    """Load keys from sparring/.env, then Windows user env vars (for shells started before
    they were set). Returns the names still missing."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                for name in KEY_NAMES:
                    if not os.environ.get(name):
                        try:
                            os.environ[name] = winreg.QueryValueEx(k, name)[0]
                        except FileNotFoundError:
                            pass
        except OSError:
            pass
    return [n for n in KEY_NAMES if not os.environ.get(n)]


def make_clients():
    import anthropic
    from tavily import TavilyClient
    load_keys()
    # Always talk to the public API with the user's own key, even if a parent process set a proxy URL.
    # A stalled request fails after 40 s and the SDK retries it, instead of hanging for minutes.
    claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=40.0, max_retries=3,
                                 base_url=os.environ.get("SPARRING_ANTHROPIC_BASE_URL", "https://api.anthropic.com"))
    return claude, TavilyClient(api_key=os.environ["TAVILY_API_KEY"])


class Session:
    def __init__(self, claude, tavily, trace_dir: Optional[Path] = ROOT / "traces") -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.tracer = Tracer(trace_dir / f"{stamp}.jsonl" if trace_dir else None)
        self.claude, self.tavily = claude, tavily
        self.llm = LLM(claude, self.tracer)
        self.ledger = Ledger()
        self.profile: Optional[PitchProfile] = None
        self.turns: list[Turn] = []
        self.report: Optional[Readiness] = None
        self.claim_budget = Budget(max_tavily=3, max_seconds=3600)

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

    def _next_question(self) -> Question:
        n = len(self.turns) + 1
        q = interrogate.ask(self.llm, self.profile, self.ledger, self.turns, n)
        claim, new_ids = None, []
        if q.claim_to_check and self.turns:
            claim = q.claim_to_check
            tools = TavilyTools(self.tavily, self.claim_budget, self.tracer, self.ledger)
            new_ids = interrogate.check_claim(self.llm, tools, self.ledger, claim)
            if new_ids:  # re-ask so the question can use what the check found
                q = interrogate.ask(self.llm, self.profile, self.ledger, self.turns, n)
        self.turns.append(Turn(round=n, question=q.question, cites=q.cites,
                               claim_check_query=claim, new_evidence=new_ids))
        self.tracer.log("question", round=n, question=q.question, cites=q.cites, claim_checked=claim)
        return q

    @property
    def done(self) -> bool:
        return self.report is not None

    def answer(self, text: str) -> None:
        self.turns[-1].answer = text
        self.tracer.log("answer", round=self.turns[-1].round, text=text)
        if len(self.turns) < interrogate.ROUNDS:
            self._next_question()
        else:
            self.report = readiness.run(self.llm, self.profile, self.ledger, self.turns)
            self.tracer.log("report", report=self.report.model_dump())


def link_cites(text: str, ledger: Ledger) -> str:
    """Turn [E3] into a markdown link. Only ids in the ledger become links."""
    def sub(m):
        eid = m.group(1)
        ev = ledger.evidence.get(eid)
        return f"[[{eid}]]({ev.url})" if ev else ""
    return re.sub(r"\[(E\d+)\]", sub, text)
