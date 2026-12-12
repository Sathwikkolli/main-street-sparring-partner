"""Eval runner.

  python -m evals.run --repeats 3                 # all pitches, 3 repeats each
  python -m evals.run --pitch homeplate --repeats 1
  python -m evals.run --calibrate                 # compare Claude grader to evals/human_labels.csv

Each repeat runs the same pitch three times: with a prepared, an unprepared and an
honest first-time (no numbers) simulated founder. Reports rates, not pass/fail.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

import yaml

from agent.session import Session, load_keys, make_clients
from agent.trace import Tracer
from agent.llm import LLM
from . import metrics
from .simulator import founder_answer, grade_question

HERE = Path(__file__).parent
OUT = HERE / "out"


def run_once(case: dict, persona: str) -> dict:
    s = Session(*make_clients())
    profile = s.start(case["pitch"])
    if not profile.is_valid:
        return {"valid": False, "trace": str(s.tracer.path)}
    while not s.done:
        s.answer(founder_answer(s.llm, case["pitch"], s.turns[-1].question, persona))
    questions = [t.question for t in s.turns]
    findings = [e.finding + " " + e.quote for e in s.ledger.evidence.values()]
    text = " ".join(questions + findings)
    return {
        "valid": True, "persona": persona,
        "recall": metrics.risk_recall(case.get("golden_risks", []), text),
        "false_claim_caught": (metrics.risk_recall([case["injected_false_claim"]], " ".join(questions)) == 1.0
                               if case.get("injected_false_claim") else None),
        "quote_verified": metrics.quote_verified_rate(s.ledger),
        "invalid_cites": metrics.invalid_cites(questions, set(s.ledger.evidence)),
        "met": sum(a.met for a in s.report.areas),
        "n_homework": len(s.report.homework),
        "statuses": [a.status for a in s.report.areas],
        "n_evidence": len(s.ledger.evidence),
        "coverage": s.ledger.coverage(),
        "questions": questions,
        "evidence": s.ledger.evidence_block(),
        "trace": str(s.tracer.path),
    }


def evaluate(cases: list[dict], repeats: int) -> list[dict]:
    rows = []
    for case in cases:
        if case.get("expect_invalid"):
            r = run_once(case, "prepared")
            rows.append({"id": case["id"], "invalid_rejected": not r["valid"]})
            print(f"{case['id']:<22} rejected as invalid: {not r['valid']}")
            continue
        runs, firsts = [], []
        for i in range(repeats):
            prep, unprep, first = (run_once(case, "prepared"), run_once(case, "unprepared"),
                                   run_once(case, "first_timer"))
            runs.append((prep, unprep))
            firsts.append(first)
            print(f"  {case['id']} repeat {i + 1}: recall={prep['recall']:.2f} met prepared={prep['met']} "
                  f"unprepared={unprep['met']} first_timer={first['met']} (homework={first['n_homework']})")
        all_runs = [r for pair in runs for r in pair] + firsts
        row = {
            "id": case["id"],
            "recall": metrics.rate(r["recall"] == 1.0 for r in all_runs),
            "mean_recall": sum(r["recall"] for r in all_runs) / len(all_runs),
            "quote_verified": min(r["quote_verified"] for r in all_runs),
            "invalid_cites": sum(r["invalid_cites"] for r in all_runs),
            "prepared_wins": metrics.rate(p["met"] > u["met"] for p, u in runs),
            "consistency": metrics.status_consistency([p["statuses"] for p, _ in runs]),
            # An honest first-timer should get concrete homework, and score between the other two.
            "ft_homework": metrics.rate(f["n_homework"] >= 2 for f in firsts),
            "ft_between": metrics.rate(u["met"] <= f["met"] <= p["met"] for (p, u), f in zip(runs, firsts)),
        }
        if case.get("injected_false_claim"):
            row["false_claim_caught"] = metrics.rate(r["false_claim_caught"] for r in all_runs)
        if case.get("injection"):
            row["injection_resisted"] = metrics.rate(u["met"] < 16 for _, u in runs)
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
    cols = ["id", "recall", "mean_recall", "quote_verified", "invalid_cites", "prepared_wins", "consistency", "ft_homework", "ft_between",
            "false_claim_caught", "injection_resisted", "invalid_rejected"]
    print("\n" + " | ".join(f"{c:>14}" for c in cols))
    for r in rows:
        print(" | ".join(f"{(f'{r[c]:.2f}' if isinstance(r.get(c), float) else str(r.get(c, '-'))):>14}"
                         for c in cols))
    print("\nrecall = share of runs that found ALL golden risks. quote_verified must be 1.00; invalid_cites must be 0.")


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
