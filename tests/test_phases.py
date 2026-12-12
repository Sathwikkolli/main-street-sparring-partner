from types import SimpleNamespace

from agent.budget import Budget
from agent.ledger import Ledger
from agent.models import Check, Contact, Homework, PitchProfile
from agent.readiness import apply_citation_rule, build_report, resolve_contacts, resolve_homework


def test_contacts_need_real_evidence_and_url_comes_from_code():
    lg = Ledger()
    lg.add_results([{"url": "https://detroitmi.gov/bseed", "content": "BSEED: apply for a food service permit here."}],
                   "q")
    lg.record("R1", "regulation", "f", "apply for a food service permit", "independent_data", "permit:food")
    out = resolve_contacts([Contact(name="BSEED", why="permits", cites=["E1"], url="https://evil.example"),
                            Contact(name="Made-up Office", why="x", cites=["E9"])], lg)
    assert [c.name for c in out] == ["BSEED"]
    assert out[0].url == "https://detroitmi.gov/bseed"


def test_contact_link_prefers_official_source():
    lg = Ledger()
    lg.add_results([{"url": "https://vendor-blog.com/x", "content": "BSEED handles zoning and licensing."},
                    {"url": "https://detroitmi.gov/bseed", "content": "BSEED handles zoning and licensing."}], "q")
    lg.record("R1", "regulation", "f", "BSEED handles zoning", "company_self", "office:bseed")
    lg.record("R2", "regulation", "f", "BSEED handles zoning", "independent_data", "office:bseed")
    out = resolve_contacts([Contact(name="BSEED", why="zoning", cites=["E1", "E2"])], lg)
    assert out[0].url == "https://detroitmi.gov/bseed"
from agent import research
from agent.tools import TavilyTools
from agent.trace import Tracer


def test_invalid_cite_not_met():
    checks = [Check(area="Competition", check="x", met=True, cites=["E9"]),
              Check(area="Competition", check="y", met=True, cites=["E1", "E9"]),
              Check(area="Competition", check="z", met=False, cites=[])]
    out = apply_citation_rule(checks, {"E1", "T1"})
    assert [c.met for c in out] == [False, True, False]
    assert out[1].cites == ["E1"] and "downgraded" in out[0].note


def test_report_fills_missing_checks_and_status():
    from agent.models import AREAS
    checks = [Check(area="Competition", check=AREAS["Competition"][0], met=True, cites=["T1"])]
    rep = build_report(checks, {"competitors": "thin"}, ["a", "b", "c", "d"])
    comp = rep.areas[0]
    assert comp.total == 4 and comp.met == 1 and comp.status == "Start here"
    assert comp.evidence_strength == "thin"
    assert rep.areas[2].evidence_strength == "none" and len(rep.top_gaps) == 3


class StubTavily:
    def search(self, **kw):
        return {"results": [{"url": f"https://{kw['query'][:5].replace(' ', '')}.com",
                             "content": "Shef is a marketplace for home cooks in many cities."}]}


def _block(**kw):
    return SimpleNamespace(type="tool_use", id=f"tu_{kw['name']}", **kw)


class ScriptedClaude:
    """Plays the research agent: records one finding (bad quote first), then finishes."""
    def __init__(self):
        self.turn = 0
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.turn += 1
        script = {
            1: [_block(name="record_finding", input={"ref": "R1", "angle": "competitors", "finding": "f",
                                                     "quote": "a quote that is not there", "source_type": "news",
                                                     "topic_key": "competitor:shef"})],
            2: [_block(name="record_finding", input={"ref": "R1", "angle": "competitors", "finding": "Shef exists",
                                                     "quote": "Shef is a marketplace for home cooks",
                                                     "source_type": "news", "topic_key": "competitor:shef"})],
            3: [_block(name="finish", input={"summary": "done"})],
        }[self.turn]
        return SimpleNamespace(content=script, stop_reason="tool_use",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def test_research_loop_rejects_bad_quote_then_records_and_finishes():
    tracer, ledger, budget = Tracer(), Ledger(), Budget()
    tools = TavilyTools(StubTavily(), budget, tracer, ledger)
    profile = PitchProfile(is_valid=True, product="p", queries={a: f"{a} query" for a in
                           ["competitors", "prior_failures", "regulation", "funding", "market"]})
    seen = []
    research.run(ScriptedClaude(), tools, ledger, profile, budget, tracer, on_event=seen.append)
    assert list(ledger.evidence) == ["E1"]
    assert any("rejected" in s for s in seen)
    assert budget.tavily_used == 5
    assert tracer.events[-1]["kind"] == "research_done"


def test_homework_links_come_from_evidence_and_bad_ids_are_dropped():
    lg = Ledger()
    lg.add_results([{"url": "https://detroitmi.gov/fees", "content": "Plan review fees start at $250."}], "q")
    lg.record("R1", "regulation", "f", "Plan review fees start at $250", "independent_data", "fee:plan")
    items = [Homework(item="Permit fees", why="w", how="h", cites=["E9", "T1", "E1"], url="https://evil.example"),
             Homework(item="Rent", why="w", how="Ask landlords", cites=["T2"])] + \
            [Homework(item=f"x{i}", why="w", how="h") for i in range(6)]
    out = resolve_homework(items, lg, {"E1", "T1", "T2"})
    assert len(out) == 5
    assert out[0].cites == ["T1", "E1"] and out[0].url == "https://detroitmi.gov/fees"
    assert out[1].cites == ["T2"] and out[1].url == ""


def test_money_checks_do_not_require_exact_numbers():
    from agent.models import AREAS
    money = " ".join(AREAS["Money"]).lower()
    assert "real numbers" not in money and "rough" in money and "estimate" in money
