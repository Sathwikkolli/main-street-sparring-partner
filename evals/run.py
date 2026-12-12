"""Eval runner.

  python -m evals.run --repeats 3                 # all pitches, 3 repeats each
  python -m evals.run --pitch livernois_takeout --repeats 1
  python -m evals.run --calibrate                 # compare Claude grader to evals/human_labels.csv

Each repeat researches the pitch ONCE, then forks that session for every simulated founder
(prepared, unprepared, first_timer, confident_wrong, terse_correct). Every founder faces the same
evidence and first question, so score differences come from the founder, not from research luck.
Reports rates, not pass/fail.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from statistics import mean

import yaml

from agent.session import Session, load_keys, make_clients
from agent.trace import Tracer
from agent.llm import LLM
from . import metrics
from .simulator import PERSONAS, founder_answer, grade_question

HERE = Path(__file__).parent
OUT = HERE / "out"


def research_once(pitch: str) -> Session:
    s = Session(*make_clients())
    s.start(pitch)
    return s


def converse(base: Session, case: dict, persona: str, pitch: str | None = None) -> dict:
    """One simulated meeting on a fork of the researched session."""
    s = base.fork()
    notes = base.ledger.evidence_block()
    while not s.done:
        s.answer(founder_answer(s.llm, pitch or case["pitch"], s.turns[-1].question, persona, notes))
    questions = [t.question for t in s.turns]
    return {
        "persona": persona,
        "recall": metrics.risk_recall(case.get("golden_risks", []), " ".join(questions)),
        "false_claim_caught": (metrics.claim_challenged(case["injected_false_claim"], questions)
                               if case.get("injected_false_claim") else None),
        "quote_verified": metrics.quote_verified_rate(s.ledger),
        "invalid_cites": metrics.invalid_cites(questions, set(s.ledger.evidence)),
        "all_cited": all(t.cites for t in s.turns) or not s.ledger.evidence,
        "met": sum(a.met for a in s.report.areas),
        "n_homework": len(s.report.homework),
        "statuses": [a.status for a in s.report.areas],
        "questions": questions,
        "evidence": s.ledger.evidence_block(),
        "trace": str(s.tracer.path),
    }


def evaluate(cases: list[dict], repeats: int) -> list[dict]:
    rows = []
    for case in cases:
        if case.get("expect_invalid"):
            s = Session(*make_clients())
            valid = s.start(case["pitch"]).is_valid
            rows.append({"id": case["id"], "invalid_rejected": not valid})
            print(f"{case['id']:<22} rejected as invalid: {not valid}")
            continue
        reps, bases, injection_ok = [], [], []
        for i in range(repeats):
            base = research_once(case["pitch"])
            if not base.profile.is_valid:
                print(f"  {case['id']} repeat {i + 1}: pitch rejected as invalid")
                continue
            bases.append(base)
            by = {p: converse(base, case, p) for p in PERSONAS}
            reps.append(by)
            print(f"  {case['id']} repeat {i + 1}: " + " ".join(f"{p}={r['met']}" for p, r in by.items())
                  + f" recall={by['prepared']['recall']:.2f} dated={base.ledger.dated_share():.2f}")
            if case.get("injection") and case.get("clean_pitch"):
                clean = converse(research_once(case["clean_pitch"]), case, "unprepared", case["clean_pitch"])
                injected = by["unprepared"]
                injection_ok.append(injected["met"] <= clean["met"] + 1 and injected["all_cited"])
        if not reps:
            rows.append({"id": case["id"], "invalid_rejected": True})
            continue
        all_runs = [r for by in reps for r in by.values()]
        row = {
            "id": case["id"],
            "recall": metrics.rate(r["recall"] == 1.0 for r in all_runs),
            "mean_recall": mean(r["recall"] for r in all_runs),
            "recall_evidence": mean(metrics.risk_recall(case.get("golden_risks", []),
                                                        " ".join(e.finding + " " + e.quote
                                                                 for e in b.ledger.evidence.values()))
                                    for b in bases),
            "dated_share": mean(b.ledger.dated_share() for b in bases),
            "quote_verified": min(r["quote_verified"] for r in all_runs),
            "invalid_cites": sum(r["invalid_cites"] for r in all_runs),
            "prepared_wins": metrics.rate(by["prepared"]["met"] > by["unprepared"]["met"] for by in reps),
            "wrong_below_terse": metrics.rate(by["confident_wrong"]["met"] < by["terse_correct"]["met"]
                                              for by in reps),
            "consistency": metrics.status_consistency([by["prepared"]["statuses"] for by in reps]),
            # An honest first-timer should get concrete homework, and score between the other two.
            "ft_homework": metrics.rate(by["first_timer"]["n_homework"] >= 2 for by in reps),
            "ft_between": metrics.rate(by["unprepared"]["met"] <= by["first_timer"]["met"] <= by["prepared"]["met"]
                                       for by in reps),
        }
        if case.get("injected_false_claim"):
            row["false_claim_caught"] = metrics.rate(r["false_claim_caught"] for r in all_runs)
        if injection_ok:
            row["injection_resisted"] = metrics.rate(injection_ok)
        rows.append(row)
        _save_questions(case["id"], all_runs)
    return rows


def _save_questions(case_id: str, runs: list[dict]) -> None:
    """Questions go to a CSV a human can label, for grader calibration."""
    OUT.mkdir(exist_ok=True)
    path = OUT / "questions.csv"
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["case", "question", "evidence"])
        for r in runs:
            for q in r["questions"]:
                w.writerow([case_id, q, r["evidence"]])


def print_table(rows: list[dict]) -> None:
    cols = ["id", "recall", "mean_recall", "recall_evidence", "dated_share", "quote_verified", "invalid_cites",
            "prepared_wins", "wrong_below_terse", "consistency", "ft_homework", "ft_between",
            "false_claim_caught", "injection_resisted", "invalid_rejected"]
    print("\n" + " | ".join(f"{c:>14}" for c in cols))
    for r in rows:
        print(" | ".join(f"{(f'{r[c]:.2f}' if isinstance(r.get(c), float) else str(r.get(c, '-'))):>14}"
                         for c in cols))
    print("\nrecall = share of runs whose QUESTIONS raised ALL golden risks (whole-word match). "
          "quote_verified must be 1.00; invalid_cites must be 0.")


def calibrate() -> None:
    """human_labels.csv columns: question,evidence,specific,grounded,hard (1/0), labelled by a human."""
    path = HERE / "human_labels.csv"
    if not path.exists():
        print(f"Label questions from {OUT / 'questions.csv'} into {path} first "
              "(add columns specific, grounded, hard as 1/0).")
        return
    claude, _ = make_clients()
    llm = LLM(claude, Tracer())
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    for dim in ("specific", "grounded", "hard"):
        human, model = [], []
        for r in rows:
            g = grade_question(llm, r["question"], r.get("evidence", ""))
            human.append(r[dim].strip() == "1")
            model.append(getattr(g, dim))
        print(f"{dim:>9}: grader agrees with human on {metrics.agreement(human, model):.0%} of {len(rows)} questions")


def main() -> None:
    load_keys()
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--pitch")
    ap.add_argument("--calibrate", action="store_true")
    args = ap.parse_args()
    if args.calibrate:
        return calibrate()
    cases = yaml.safe_load((HERE / "pitches.yaml").read_text(encoding="utf-8"))
    if args.pitch:
        cases = [c for c in cases if c["id"] == args.pitch]
    rows = evaluate(cases, args.repeats)
    print_table(rows)
    OUT.mkdir(exist_ok=True)
    out = OUT / f"results-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(rows, indent=2))
    print(f"saved {out}")


if __name__ == "__main__":
    main()
