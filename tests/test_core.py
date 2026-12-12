from datetime import datetime, timezone

import pytest

from agent.budget import Budget
from agent.ledger import Ledger, RecordError, normalize
from agent.models import readiness_status
from agent.trace import Tracer

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
TEXT = "Josephine, a home-cooked meal startup, shut down in 2018 after regulators objected."


def ledger_with(*rows):
    lg = Ledger()
    for url, content, date in rows:
        lg.add_results([{"url": url, "content": content, "published_date": date}], query="q")
    return lg


def test_record_rejects_quote_not_in_content():
    lg = ledger_with(("https://a.com/x", TEXT, None))
    with pytest.raises(RecordError, match="not found verbatim"):
        lg.record("R1", "prior_failures", "failed", "Josephine raised $100 million in 2020", "news", "josephine")


def test_quote_normalization():
    lg = ledger_with(("https://a.com/x", "It’s   a  “big” market — truly.", None))
    ev = lg.record("R1", "market", "f", "IT'S a \"big\" market - truly", "news", "k")
    assert ev.id == "E1" and ev.domain == "a.com"
    assert normalize("A\n  B") == "a b"


def test_unknown_ref_and_short_quote_rejected():
    lg = ledger_with(("https://a.com/x", TEXT, None))
    with pytest.raises(RecordError, match="Unknown result ref"):
        lg.record("R9", "competitors", "f", "Josephine, a home-cooked", "news", "k")
    with pytest.raises(RecordError, match="too short"):
        lg.record("R1", "competitors", "f", "Josephine", "news", "k")


def test_confidence_single_confirmed_stale_contested():
    lg = ledger_with(("https://a.com/1", TEXT, "2026-10-01"),
                     ("https://www.b.org/2", TEXT, "2026-11-01"),
                     ("https://c.net/3", TEXT, "2022-01-01"))
    e1 = lg.record("R1", "prior_failures", "f", "shut down in 2018", "news", "Josephine")
    assert lg.confidence(e1.id, NOW) == "single_source"
    lg.record("R2", "prior_failures", "f", "shut down in 2018", "news", "josephine")
    assert lg.confidence(e1.id, NOW) == "confirmed"
    e3 = lg.record("R3", "prior_failures", "f", "shut down in 2018", "news", "other")
    assert lg.confidence(e3.id, NOW) == "stale"
    e4 = lg.record("R3", "prior_failures", "f", "after regulators objected", "news", "x", contradicts=["E1"])
    assert lg.confidence(e4.id, NOW) == "contested"
    assert lg.confidence("E1", NOW) == "contested"


def test_company_self_does_not_confirm():
    lg = ledger_with(("https://a.com/1", TEXT, "2026-10-01"), ("https://b.com/2", TEXT, "2026-10-01"))
    lg.record("R1", "competitors", "f", "shut down in 2018", "company_self", "k")
    e2 = lg.record("R2", "competitors", "f", "shut down in 2018", "news", "k")
    assert lg.confidence(e2.id, NOW) == "single_source"


def test_coverage_empty():
    assert set(Ledger().coverage().values()) == {"none"}


def test_coverage_strong_thin():
    lg = ledger_with(("https://a.com/1", TEXT, None), ("https://b.com/2", TEXT, None))
    lg.record("R1", "competitors", "f", "shut down in 2018", "news", "k")
    assert lg.coverage()["competitors"] == "thin"
    lg.record("R2", "competitors", "f", "shut down in 2018", "news", "k")
    assert lg.coverage()["competitors"] == "strong"


def test_split_ids():
    lg = ledger_with(("https://a.com/1", TEXT, None))
    lg.record("R1", "competitors", "f", "shut down in 2018", "news", "k")
    assert lg.split_ids(["E1", "E7"]) == (["E1"], ["E7"])


def test_budget_tavily_cap():
    b = Budget(max_tavily=2)
    assert b.try_tavily() and b.try_tavily() and not b.try_tavily()
    assert b.exhausted()


def test_budget_time_cap_with_fake_clock():
    t = [0.0]
    b = Budget(max_seconds=10, clock=lambda: t[0])
    assert b.try_tavily()
    t[0] = 11
    assert not b.try_tavily() and b.exhausted()


def test_readiness_status_thresholds():
    assert [readiness_status(n) for n in range(5)] == [
        "Start here", "Start here", "Almost there", "Ready", "Ready"]
    assert readiness_status(0, asked=False) == "Not asked yet"
    assert readiness_status(1, asked=False) == "Start here"        # volunteered info still counts
    assert readiness_status(4, blocker_failed=True) == "Almost there"


def test_tracer_redacts_keys(tmp_path):
    tr = Tracer(tmp_path / "t.jsonl")
    ev = tr.log("x", api_key="secret", nested={"TAVILY_API_KEY": "s"})
    assert ev["api_key"] == "[REDACTED]" and ev["nested"]["TAVILY_API_KEY"] == "[REDACTED]"
    assert "secret" not in (tmp_path / "t.jsonl").read_text()
