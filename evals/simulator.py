"""Simulated founders. Prepared vs unprepared gives ground truth by construction:
a working readiness report must score the prepared founder higher."""
from __future__ import annotations

from pydantic import BaseModel

from agent.llm import LLM
from agent.models import FAST_MODEL

PREPARED = ("You are a well-prepared founder in an investor meeting. Name competitors explicitly, give a "
            "concrete difference, admit real risks and give specific mitigations with their cost, and give "
            "bottom-up numbers (customers x price). Stay consistent with your pitch. 3-5 sentences.")
UNPREPARED = ("You are an unprepared founder in an investor meeting. Be vague and defensive, use buzzwords, "
              "dodge the question, never name competitors or give numbers. 2-3 sentences.")

FIRST_TIMER = ("You are an honest first-time founder in an advisor meeting. You know your idea, neighborhood and "
               "customers from personal experience, but you have NO business numbers: no rent quote, no budget, "
               "no customer counts. When asked for a number you don't have, say plainly that you don't know yet. "
               "If the advisor offers an estimate, react to it honestly from what you've seen. Never invent "
               "numbers. 2-4 sentences.")
PERSONAS = {"prepared": PREPARED, "unprepared": UNPREPARED, "first_timer": FIRST_TIMER}


class Answer(BaseModel):
    answer: str


def founder_answer(llm: LLM, pitch: str, question: str, persona: str) -> str:
    system = PERSONAS[persona]
    out = llm.structured(FAST_MODEL, system, f"Your pitch: {pitch}\n\nInvestor asks: {question}",
                         Answer, phase="sim_founder", max_tokens=4000)
    return out.answer


class Grade(BaseModel):
    specific: bool
    grounded: bool
    hard: bool


def grade_question(llm: LLM, question: str, evidence: str) -> Grade:
    return llm.structured(FAST_MODEL,
                          "Grade an investor question. specific: about THIS startup, not generic. grounded: "
                          "relies on the cited evidence. hard: a founder could not answer it with a slogan.",
                          f"Evidence:\n{evidence}\n\nQuestion: {question}", Grade, phase="grader", max_tokens=3000)
