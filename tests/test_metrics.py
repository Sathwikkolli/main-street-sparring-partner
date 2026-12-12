from pathlib import Path

import yaml

from agent.ledger import Ledger
from evals import metrics


def test_risk_recall_any_keyword():
    golden = [["cottage food", "license"], ["shef"], ["juicero"]]
    assert metrics.risk_hits(golden, "You need a LICENSE. Shef exists.") == [True, True, False]
    assert abs(metrics.risk_recall(golden, "license shef") - 2 / 3) < 1e-9
    assert metrics.risk_recall([], "x") == 1.0


def test_agreement_and_rate():
    assert metrics.agreement([True, False, True, True], [True, True, True, False]) == 0.5
    assert metrics.rate([]) == 0.0 and metrics.rate([True, False]) == 0.5


def test_quote_verified_rate_detects_tampering():
    lg = Ledger()
    lg.add_results([{"url": "https://a.com", "content": "real text about shef here"}], "q")
    lg.record("R1", "competitors", "f", "real text about shef", "news", "k")
    assert metrics.quote_verified_rate(lg) == 1.0
    lg.evidence["E1"].quote = "fabricated quote text"
    assert metrics.quote_verified_rate(lg) == 0.0


def test_invalid_cites_and_consistency():
    assert metrics.invalid_cites(["see E1 and E5", "E2"], {"E1", "E2"}) == 1
    assert metrics.status_consistency([["Ready", "Shaky"], ["Ready", "Ready"]]) == 0.5
    assert metrics.status_consistency([["Ready"]]) == 1.0


def test_pitches_file_is_well_formed():
    cases = yaml.safe_load(Path("evals/pitches.yaml").read_text(encoding="utf-8"))
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)) >= 8
    for c in cases:
        assert c["pitch"] and isinstance(c["golden_risks"], list)
