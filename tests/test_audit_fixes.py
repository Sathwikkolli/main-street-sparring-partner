"""Regression tests for the 2026-12-12 weakness audit (docs/audit-todo.md). No API calls."""
import threading
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from agent import interrogate, research
from agent.budget import Budget
from agent.ledger import Ledger, RecordError, normalize_url, numbers_in, unsupported_numbers
from agent.llm import LLM
from agent.models import AREAS, CHECK_IDS, Check, Contact, PitchProfile, Strength, Turn, check_id
from agent.readiness import (apply_citation_rule, asked_areas, build_report, match_checks, name_in_text,
                             resolve_contacts, resolve_strengths)
from agent.session import Session, key_problems, link_cites, load_keys, render, report_markdown, safe_error
from agent.tools import TavilyTools, is_repeat_query
from agent.trace import Tracer
from evals import metrics

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
PAGE = ("The median household here earns $55,583 a year. Kitchen equipment costs $46,000 to $138,000. "
        "Call the Food Safety Unit at (313) 876-0135. Grants range from $1,500 to $50,000 in 2026.")


def one_page(content=PAGE, url="https://detroitmi.gov/fees", date=None):
    lg = Ledger()
    lg.add_results([{"url": url, "content": content, "published_date": date}], "q")
    return lg


# ---- 1. findings may not add figures the source doesn't have (audit #1, H1) ----------------------

def test_numbers_are_parsed_as_values():
    assert numbers_in("$46k and $46,000 and 19.8% and the 17th year") == {46000.0, 19.8, 17.0}
    assert numbers_in("2 sources") == set()                      # small bare counts are ignored


def test_finding_with_invented_figures_is_rejected():
    lg = one_page()
    with pytest.raises(RecordError, match="not in R1"):
        lg.record("R1", "market", "Median income is about $55.6K with 19.8% poverty",
                  "The median household here earns $55,583 a year", "independent_data", "income")
    with pytest.raises(RecordError, match="not in R1"):
        lg.record("R1", "market", "Build-out costs $46k to $184k", "Kitchen equipment costs $46,000",
                  "other", "cost")


def test_address_in_page_title_or_url_counts_as_source():
    lg = Ledger()
    lg.add_results([{"url": "https://listings.com/18455-livernois-ave", "title": "18455 Livernois Ave, Detroit",
                     "content": "Existing restaurant buildout allows for faster business startup."}], "q")
    ev = lg.record("R1", "market", "A space at 18455 Livernois Ave has an existing restaurant buildout",
                   "Existing restaurant buildout allows for faster business startup.", "company_self", "space:18455")
    assert ev.id == "E1"


def test_finding_with_source_figures_is_accepted():
    lg = one_page()
    ev = lg.record("R1", "regulation", "Food Safety Unit phone is (313) 876-0135; grants run $1,500-$50K in 2026",
                   "Call the Food Safety Unit at (313) 876-0135", "independent_data", "office:food")
    assert ev.id == "E1"
    assert unsupported_numbers("equipment from $46k", PAGE) == []


# ---- 2. duplicates (audit #7, D1) -------------------------------------------------------------

def test_same_page_gets_one_ref_and_merged_text():
    lg = Ledger()
    a = lg.add_results([{"url": "https://www.Example.com/page/?utm_source=x", "content": "first snippet"}], "q1")
    b = lg.add_results([{"url": "https://example.com/page", "content": "second snippet",
                         "published_date": "2026-11-01"}], "q2")
    assert [r.ref for r in a] == [r.ref for r in b] == ["R1"] and len(lg.results) == 1
    assert "first snippet" in lg.results["R1"].content and "second snippet" in lg.results["R1"].content
    assert lg.results["R1"].published_date == "2026-11-01"
    assert normalize_url("http://www.a.com/x/#frag") == normalize_url("https://a.com/x")


def test_same_quote_from_same_page_is_rejected():
    lg = one_page()
    lg.record("R1", "funding", "Grants range widely", "Grants range from $1,500 to $50,000", "independent_data", "g")
    with pytest.raises(RecordError, match="Already recorded as E1"):
        lg.record("R1", "funding", "Grant sizes", "grants range from $1,500 to $50,000", "independent_data", "g")


class CountingTavily:
    def __init__(self):
        self.calls = 0

    def search(self, **kw):
        self.calls += 1
        return {"results": [{"url": f"https://s{self.calls}.com", "content": "some text here"}]}


def test_repeat_query_is_refused_without_spending_budget():
    client, budget, tr = CountingTavily(), Budget(), Tracer()
    tools = TavilyTools(client, budget, tr, Ledger())
    tools.search("restaurants closed on Livernois Detroit")
    assert tools.search("Restaurants closed on Livernois, Detroit") == []
    assert tools.last_status == "duplicate" and client.calls == 1 and budget.tavily_used == 1
    assert any(e["kind"] == "search_yield" and e["n_new_urls"] == 1 for e in tr.events)
    assert not is_repeat_query("Detroit food truck permits", ["restaurants closed on Livernois Detroit"])


def test_results_block_skips_pages_already_shown():
    lg = one_page()
    first = lg.results_block(["R1"], skip_shown=True)
    again = lg.results_block(["R1"], skip_shown=True)
    assert "$55,583" in first and "already shown" in again and "$55,583" not in again


# ---- 3. confidence labels (audit #2, H2, H5) --------------------------------------------------

def test_undated_label_and_dated_share():
    lg = one_page()
    lg.record("R1", "market", "Median income", "The median household here earns $55,583 a year", "news", "inc")
    assert lg.confidence("E1", NOW) == "undated" and lg.dated_share() == 0.0


def test_weak_numbers_and_weak_sources_cannot_confirm():
    lg = Ledger()
    text = "The average cost to launch a small, independent restaurant is $150,000."
    lg.add_results([{"url": "https://seo1.com/a", "content": text, "published_date": "2026-11-01"},
                    {"url": "https://seo2.com/b", "content": text, "published_date": "2026-11-01"},
                    {"url": "https://news.com/c", "content": text, "published_date": "2026-11-01"}], "q")
    lg.record("R1", "market", "Launch costs $150,000", text, "news", "cost:launch", number_origin="unattributed")
    lg.record("R2", "market", "Launch costs $150,000", text, "news", "cost:launch", number_origin="unattributed")
    assert lg.confidence("E1", NOW) == "single_source"           # two SEO pages don't make a fact
    lg.record("R3", "market", "Launch costs $150,000", text, "other", "cost:launch")
    assert lg.confidence("E3", NOW) == "single_source"           # 'other' sources don't confirm either


def test_scan_uses_news_for_dated_angles():
    assert research.SCAN_TOPIC["prior_failures"][0] == "news" and research.SCAN_TOPIC["funding"][0] == "news"


# ---- 4. links and HTML in model text (audit #3, #4) -------------------------------------------

def test_model_written_links_are_stripped():
    lg = one_page()
    lg.record("R1", "funding", "Grants", "Grants range from $1,500 to $50,000", "independent_data", "g")
    out = link_cites("Call them [E1] or see [the city site](https://evil.example) www.evil.example/x "
                     "and https://evil.example/y [E9]", lg)
    assert "evil" not in out and "E9" not in out
    assert "[[E1]](https://detroitmi.gov/fees)" in out and "the city site" in out


def test_grouped_citations_become_links():
    lg = one_page()
    lg.record("R1", "funding", "Grants", "Grants range from $1,500 to $50,000", "independent_data", "g")
    lg.record("R1", "regulation", "Phone", "Call the Food Safety Unit at (313) 876-0135", "independent_data", "p")
    assert link_cites("see [E1, E2]", lg).count("(https://detroitmi.gov/fees)") == 2


def test_render_escapes_html():
    out = render('<img src=x onerror="alert(1)"> <a href="https://evil.example">click</a> [E1]', Ledger())
    assert "<img" not in out and "<a " not in out and "&lt;img" in out and "evil" not in out


# ---- 5. contacts and readiness citations (audit #6, U4, U8) -----------------------------------

def test_contact_must_be_named_in_its_evidence():
    lg = one_page(content="The Detroit Economic Growth Corporation runs Motor City Match. Call (313) 963-2940.")
    lg.record("R1", "funding", "DEGC runs Motor City Match",
              "The Detroit Economic Growth Corporation runs Motor City Match", "news", "prog:mcm")
    out = resolve_contacts([
        Contact(name="Motor City Match", why="grants", cites=["E1"], phone="313-963-2940"),
        Contact(name="Detroit Economic Growth Corporation (DEGC)", why="help", cites=["E1"], phone="555-123-4567"),
        Contact(name="Detroit Small Business Fund", why="made up", cites=["E1"]),
    ], lg)
    assert [c.name for c in out] == ["Motor City Match", "Detroit Economic Growth Corporation (DEGC)"]
    assert out[0].phone == "313-963-2940" and out[1].phone == ""   # a phone not in the source is dropped
    assert name_in_text("BSEED", "Apply at BSEED.") and not name_in_text("BSEED", "Apply at the city.")


def test_turn_only_met_check_needs_a_verbatim_answer_quote():
    answers = {"T1": "We visited Jerk at Nite and two other spots on Livernois."}
    checks = [Check(id="competition_1", met=True, cites=["T1"], answer_quote="visited Jerk at Nite"),
              Check(id="competition_2", met=True, cites=["T1"], answer_quote="we have a waitlist of 300"),
              Check(id="competition_3", met=True, cites=["T1"]),
              Check(id="competition_4", met=True, cites=["T1", "E1"])]
    out = apply_citation_rule(checks, {"T1", "E1"}, answers)
    assert [c.met for c in out] == [True, False, False, True]
    assert "not quoted" in out[1].note


def test_strengths_need_a_conversation_turn():
    out = resolve_strengths([Strength(text="Knows the block", cites=["T2"]),
                             Strength(text="Unsupported", cites=["E1"]),
                             Strength(text="Fake turn", cites=["T9"])], {"T2", "E1"})
    assert [s.text for s in out] == ["Knows the block"]


# ---- 6. fair report (U1, U2, U3, U5) ----------------------------------------------------------

def test_checks_match_by_id_even_when_reworded():
    got, unmatched = match_checks([Check(id="money_2", check="totally reworded", met=True, cites=["T1"]),
                                   Check(area="Money", check=AREAS["Money"][0].upper(), met=True, cites=["T1"]),
                                   Check(check="something unknown", met=True)])
    assert set(got) == {"money_1", "money_2"} and unmatched == 1
    assert got["money_2"].check == AREAS["Money"][1]
    assert len(CHECK_IDS) == 16 and check_id("Permits & compliance", 3) == "permits_4"


def test_unasked_area_is_not_marked_as_failed_and_blocker_caps_ready():
    checks = [Check(id=f"permits_{i}", met=True, cites=["T1"]) for i in (1, 2, 3)]   # permits_4 (law) not met
    rep = build_report(checks, {}, [], asked={"Permits & compliance"})
    status = {a.area: a.status for a in rep.areas}
    assert status["Permits & compliance"] == "Almost there"
    assert status["Competition"] == status["Money"] == "Not asked yet"


def test_asked_areas_from_question_area_or_cited_angles():
    lg = one_page()
    lg.record("R1", "regulation", "Phone", "Call the Food Safety Unit at (313) 876-0135", "independent_data", "p")
    turns = [Turn(round=1, question="q", cites=[], area="Money"), Turn(round=2, question="q", cites=["E1"])]
    assert asked_areas(turns, lg) == {"Money", "Permits & compliance"}


# ---- 7. claim check (audit #8, #13, D2-D5) ----------------------------------------------------

def test_leading_or_empty_claim_queries_are_rejected():
    assert interrogate.bad_claim_query("No Caribbean takeout near Livernois (Jerk at Nite appears to be one)")
    assert interrogate.bad_claim_query("Jerk at Nite does not offer catering")
    assert interrogate.bad_claim_query("  ")
    assert interrogate.bad_claim_query("Caribbean restaurants Livernois Avenue Detroit") == ""
    assert interrogate.already_checked("Jerk at Nite doesn't cater for offices",
                                       ["Jerk at Nite doesn't cater for churches and offices"])


class ClaimLLM:
    """Fake Claude that answers the claim picker with a fixed ClaimToCheck."""
    def __init__(self, out):
        self.out, self.calls = out, 0
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls += 1
        block = SimpleNamespace(type="tool_use", input=self.out)
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def test_pick_claim_skips_low_value_and_repeat_claims():
    profile = PitchProfile(is_valid=True, product="takeout", location="Livernois Ave, Detroit")
    good = {"worth_checking": True, "claim": "there is no Caribbean food on Livernois",
            "search_query": "Caribbean restaurants Livernois Avenue Detroit", "angle": "competitors"}
    llm = LLM(ClaimLLM(good), Tracer())
    c = interrogate.pick_claim(llm, profile, "There is no Caribbean food on Livernois at all.", [])
    assert c and c.angle == "competitors"
    assert interrogate.pick_claim(llm, profile, "There is no Caribbean food on Livernois.", [c.claim]) is None
    lazy = LLM(ClaimLLM({"worth_checking": False}), Tracer())
    assert interrogate.pick_claim(lazy, profile, "My family drives 20 minutes to the store.", []) is None
    assert interrogate.pick_claim(llm, profile, "ok", []) is None   # too short to hold a claim: no call


# ---- 8. research: main-thread progress and official pages (audit #9, #11) ----------------------

class GovTavily:
    def __init__(self):
        self.extracted = []

    def search(self, **kw):
        q = kw["query"]
        return {"results": [{"url": f"https://detroitmi.gov/{q.split()[0]}", "content": f"{q} official snippet"},
                            {"url": f"https://blog.com/{q.split()[0]}", "content": f"{q} blog snippet"}]}

    def extract(self, urls):
        self.extracted.append(list(urls))
        return {"results": [{"url": u, "raw_content": f"Full page for {u}. Fees are $250."} for u in urls]}


class FinishClaude:
    def __init__(self):
        self.kwargs = None
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.kwargs = kw
        block = SimpleNamespace(type="tool_use", id="t1", name="finish", input={"summary": "done"})
        return SimpleNamespace(content=[block], stop_reason="tool_use",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def test_research_emits_on_main_thread_reads_official_pages_and_caches():
    main = threading.current_thread()

    def ui_callback(msg):  # behaves like Streamlit: only works on the main thread
        if threading.current_thread() is not main:
            raise RuntimeError("NoSessionContext")

    tav, claude, ledger, budget = GovTavily(), FinishClaude(), Ledger(), Budget()
    profile = PitchProfile(is_valid=True, product="p",
                           queries={a: f"{a} query" for a in research.ANGLES})
    research.run(claude, TavilyTools(tav, budget, Tracer(), ledger), ledger, profile, budget, Tracer(), ui_callback)
    assert tav.extracted == [["https://detroitmi.gov/regulation", "https://detroitmi.gov/funding"]]
    assert budget.tavily_used == 6                                     # 5 scans + 1 extract
    reg = ledger.results[ledger.ref_for_url("https://detroitmi.gov/regulation")]
    assert "official snippet" in reg.content and "Full page" in reg.content    # merged into the same ref
    assert claude.kwargs["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert claude.kwargs["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}


# ---- 9. keys, errors and traces (audit #12, T7) -----------------------------------------------

def test_keys_are_stripped_and_checked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  sk-ant-abc123456789\n")
    monkeypatch.setenv("TAVILY_API_KEY", "wrong-prefix-key")
    load_keys()
    import os
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-abc123456789"
    assert key_problems() == [("warning", "TAVILY_API_KEY doesn't start with 'tvly-'. "
                                          "If the meeting fails, check the key.")]
    monkeypatch.delenv("TAVILY_API_KEY")
    monkeypatch.setattr("agent.session.load_keys", lambda: [])
    assert key_problems()[0][0] == "error"


def test_errors_and_traces_never_show_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-supersecretvalue")
    msg = safe_error(ValueError("bad header 'x-api-key: sk-ant-supersecretvalue' and tvly-abcdef123456"))
    assert "supersecret" not in msg and "abcdef123456" not in msg and "ValueError" in msg
    tr = Tracer(tmp_path / "t.jsonl")
    ev = tr.log("record", topic_key="competitor:shef", note="key sk-ant-supersecretvalue leaked", api_key="x")
    assert ev["topic_key"] == "competitor:shef" and ev["api_key"] == "[REDACTED]"
    assert "supersecret" not in (tmp_path / "t.jsonl").read_text()


# ---- 10. evals and export (audit #5, #14, U7) --------------------------------------------------

def test_recall_matches_whole_words_only():
    cost = [["build-out", "buildout", "equipment", "hood", "rent", "lease", "startup cost"]]
    assert metrics.risk_recall(cost, "What makes your food different from the neighborhood places?") == 0.0
    assert metrics.risk_recall(cost, "What will rents cost on the block?") == 1.0
    assert metrics.risk_recall([["bar"]], "Who cuts hair at the barbershop?") == 0.0
    assert metrics.claim_challenged(["license"], ["Michigan requires a barber license [E2]. Do you have one?"])
    assert not metrics.claim_challenged(["license"], ["What license will you display?"])


def test_fork_shares_research_but_not_the_conversation():
    base = Session(None, None, trace_dir=None)
    base.profile = PitchProfile(is_valid=True, product="p")
    base.ledger = one_page()
    base.turns = [Turn(round=1, question="Q1 [E1]", cites=["E1"], answer="a"), Turn(round=2, question="Q2", cites=[])]
    f = base.fork()
    assert [t.question for t in f.turns] == ["Q1 [E1]"] and f.turns[0].answer == ""
    f.ledger.add_results([{"url": "https://new.com", "content": "x"}], "q")
    assert len(base.ledger.results) == 1 and len(f.ledger.results) == 2


def test_report_markdown_has_every_section_and_no_model_links():
    from test_session import FakeClaude, run_session
    s, _ = run_session(FakeClaude())
    s.report.top_gaps.append("Read [the city page](https://evil.example/x) first")
    md = report_markdown(s)
    for section in ("## The meeting", "## Readiness by area", "## Do these before you sign a lease",
                    "## Who to call next", "## Sources"):
        assert section in md
    assert "evil.example" not in md


# ---- 11. confidence is not evidence (eval: confident_wrong outscored terse_correct) -----------

def _competitor_ledger():
    lg = Ledger()
    lg.add_results([{"url": "https://jerkatnite.com", "content": "Jerk at Nite sells jerk chicken at 19163 Livernois Ave."}], "q")
    lg.record("R1", "competitors", "Jerk at Nite sells jerk chicken on Livernois",
              "Jerk at Nite sells jerk chicken at 19163 Livernois Ave.", "company_self", "competitor:jerk")
    return lg


def test_contradiction_must_quote_the_answer_and_cite_evidence():
    from agent.readiness import Contradiction, resolve_contradictions
    lg = _competitor_ledger()
    answers = {"T1": "There is zero Caribbean competition within two miles, I checked."}
    out = resolve_contradictions([Contradiction(turn="T1", claim="zero Caribbean competition", evidence=["E1"]),
                                  Contradiction(turn="T1", claim="no competitors at all", evidence=["E1"]),
                                  Contradiction(turn="T1", claim="zero Caribbean competition", evidence=["E9"])],
                                 answers, lg)
    assert len(out) == 1 and out[0].evidence == ["E1"]


def test_wrong_answers_earn_no_credit_but_correct_short_ones_do():
    from agent.readiness import Contradiction, apply_contradictions
    lg = _competitor_ledger()
    wrong = [Contradiction(turn="T1", claim="zero Caribbean competition", evidence=["E1"])]
    checks = [Check(id="competition_1", met=True, cites=["T1"], answer_quote="zero Caribbean competition"),
              Check(id="competition_4", met=True, cites=["T1", "E1"]),
              Check(id="money_1", met=True, cites=["T2"], answer_quote="about $60,000 to open"),
              Check(id="local_3", met=True, cites=["T3"], answer_quote="regulars from church")]
    out = {c.id: c for c in apply_contradictions(checks, wrong, lg)}
    assert not out["competition_1"].met and "contradicts" in out["competition_1"].note
    assert not out["competition_4"].met                 # consistency check fails in the contradicted area
    assert out["money_1"].met and out["local_3"].met    # unrelated, correct answers keep their credit
    assert apply_contradictions(checks, [], lg) == checks
