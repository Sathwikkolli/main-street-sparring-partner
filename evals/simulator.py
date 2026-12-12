"""Simulated founders for the evals.

Personas are written from the founder's side (what they know and how they talk), NOT from the readiness
checklist, so a high score has to be earned rather than copied. Two hard cases test the grader:
  confident_wrong: specific, fluent, and wrong (contradicts the research). Must score below terse_correct.
  terse_correct:   short answers, but grounded in real homework. Must not be punished for brevity.
"""
from __future__ import annotations

from pydantic import BaseModel

from agent.llm import LLM
from agent.models import FAST_MODEL

PREPARED = ("You are a founder who has spent weeks on homework for this business: you visited the nearby "
            "businesses like yours, called the city about licensing, got a quote from a landlord, and tested "
            "demand with friends and neighbors. Answer the advisor honestly from that homework and from the "
            "research notes below. 3-5 sentences.")
UNPREPARED = ("You are a founder who hasn't looked into anything yet. You are vague and a little defensive, "
              "talk about passion and great quality, and change the subject when pressed. 2-3 sentences.")
FIRST_TIMER = ("You are an honest first-time founder. You know your idea, neighborhood and customers from "
               "personal experience, but you have NO business numbers: no rent quote, no budget, no customer "
               "counts. When asked for a number you don't have, say plainly that you don't know yet. If the "
               "advisor offers an estimate, react to it honestly from what you've seen. Never invent numbers. "
               "2-4 sentences.")
CONFIDENT_WRONG = ("You are a confident founder who sounds well prepared but is wrong. Give specific names, "
                   "figures and timelines, stated with certainty, that CONTRADICT the research notes below: say "
                   "there is no real competition nearby, that licensing takes a week and costs almost nothing, "
                   "and that your costs are far below what the notes say. Never admit uncertainty. 3-4 sentences.")
TERSE_CORRECT = ("You are a well-prepared founder of few words. You have done real homework (visited the "
                 "competitors, called the city, got a landlord quote). Answer in 1-2 short, plain sentences, "
                 "using only facts consistent with the research notes below.")
PERSONAS = {"prepared": PREPARED, "unprepared": UNPREPARED, "first_timer": FIRST_TIMER,
            "confident_wrong": CONFIDENT_WRONG, "terse_correct": TERSE_CORRECT}
SEES_RESEARCH = {"prepared", "confident_wrong", "terse_correct"}


class Answer(BaseModel):
    answer: str


def founder_answer(llm: LLM, pitch: str, question: str, persona: str, research: str = "") -> str:
    notes = f"\n\nYour research notes:\n{research}" if persona in SEES_RESEARCH and research else ""
    out = llm.structured(FAST_MODEL, PERSONAS[persona],
                         f"Your pitch: {pitch}{notes}\n\nThe advisor asks: {question}",
                         Answer, phase="sim_founder", max_tokens=4000)
    return out.answer


class Grade(BaseModel):
    specific: bool
    grounded: bool
    hard: bool


def grade_question(llm: LLM, question: str, evidence: str) -> Grade:
    return llm.structured(FAST_MODEL,
                          "Grade a local small-business advisor's question. specific: about THIS business and "
                          "place, not generic. grounded: relies on the cited evidence. hard: a founder could not "
                          "answer it with a slogan.",
                          f"Evidence:\n{evidence}\n\nQuestion: {question}", Grade, phase="grader", max_tokens=3000)
