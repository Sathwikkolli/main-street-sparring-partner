"""End-to-end wiring test with fake Claude and fake Tavily (no API keys needed)."""
from types import SimpleNamespace

from agent.models import AREAS, ANGLES
from agent.session import Session, link_cites

CONTENT = "Shef is a marketplace where home cooks sell meals to neighbors."


class FakeTavily:
    def __init__(self):
        self.n = 0

    def search(self, **kw):
        self.n += 1
        return {"results": [{"url": f"https://site{self.n}.com/a", "title": "t", "content": CONTENT}]}


def resp(blocks):
    return SimpleNamespace(content=blocks, stop_reason="tool_use",
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def tool(name, inp):
    return SimpleNamespace(type="tool_use", id=f"id_{name}", name=name, input=inp)


class FakeClaude:
    def __init__(self, bad_first_question=False):
        self.bad_first_question = bad_first_question
        self.research_turn = 0
        self.questions = 0
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        names = [t["name"] for t in kw["tools"]]
        if "record_finding" in names:  # research agent loop
            self.research_turn += 1
            if self.research_turn == 1:
                return resp([tool("record_finding", {"ref": "R1", "angle": "competitors", "finding": "Shef exists",
                                                     "quote": "home cooks sell meals", "source_type": "news",
                                                     "topic_key": "competitor:shef"}),
                             tool("record_finding", {"ref": "R2", "angle": "competitors", "finding": "Shef exists",
                                                     "quote": "home cooks sell meals", "source_type": "news",
                                                     "topic_key": "competitor:shef"})])
            return resp([tool("finish", {"summary": "done"})])
        schema = kw["tools"][0]["input_schema"]["title"]
        if schema == "PitchProfile":
            out = {"is_valid": True, "product": "home meals", "founder_claims": ["no competitors"],
                   "queries": {a: f"{a} q" for a in ANGLES}}
        elif schema == "Question":
            self.questions += 1
            if self.bad_first_question and self.questions == 1:
                out = {"question": "Why not Shef [E99]?", "cites": ["E99"]}
            else:
                out = {"question": "Shef already does this [E1]. Why you?", "cites": ["E1"]}
        elif schema == "ClaimToCheck":
            text = kw["messages"][0]["content"]
            out = ({"worth_checking": True, "claim": "we have 500 cooks signed up",
                    "search_query": "home cooks marketplace Detroit", "angle": "competitors"}
                   if "500 cooks" in text else {"worth_checking": False})
        elif schema == "ClaimFindings":
            out = {"findings": [{"ref": "R6", "finding": "f", "quote": "home cooks sell meals",
                                 "source_type": "news", "topic_key": "competitor:shef"}]}
        elif schema == "ChecksOut":
            out = {"checks": [{"area": a, "check": c, "met": True, "cites": ["T1"], "answer_quote": "we are faster"}
                              for a, cs in AREAS.items() for c in cs][:5]
                   + [{"area": "Competition", "check": "x", "met": True, "cites": ["E404"]}],
                   "top_gaps": ["Explain why not Shef [E1]"],
                   "homework": [{"item": "Monthly rent", "why": "Biggest fixed cost", "how": "Ask 3 landlords",
                                 "cites": ["T2", "E1", "E404"]},
                                {"item": "Weekly orders", "why": "Break-even", "how": "Run a pop-up", "cites": []}]}
        else:
            raise AssertionError(schema)
        return resp([tool("respond", out)])


def run_session(claude):
    s = Session(claude, FakeTavily(), trace_dir=None)
    events = []
    s.start("HomePlate: Detroit home cooks sell dinners to neighbors. 15% commission.", on_event=events.append)
    for a in ["We are faster.", "We have 500 cooks signed up.", "Shared kitchens."]:
        s.answer(a)
    return s, events


def test_full_session_flow():
    s, events = run_session(FakeClaude())
    assert s.done and len(s.turns) == 3
    assert s.ledger.confidence("E1") == "confirmed"          # two independent domains, same topic
    assert s.turns[1].claim_check_query == "we have 500 cooks signed up"
    assert s.turns[1].new_evidence == ["E3"]
    comp = s.report.areas[0]
    assert comp.met == 4 and comp.status == "Ready"          # 4 real checks with valid T1 cites
    assert any(e["kind"] == "research_done" for e in s.tracer.events)
    hw = s.report.homework
    assert [h.item for h in hw] == ["Monthly rent", "Weekly orders"]
    assert hw[0].cites == ["T2", "E1"] and hw[0].url == "https://site1.com/a"   # fake id dropped, link from code
    assert hw[1].url == "" and hw[1].cites == []                               # uncited advice kept, no link


def test_invalid_question_citation_is_retried():
    s, _ = run_session(FakeClaude(bad_first_question=True))
    assert s.turns[0].cites == ["E1"] and "E99" not in s.turns[0].question
    assert any(e["kind"] == "citation_violation" for e in s.tracer.events)


def test_link_cites_only_links_real_ids():
    s, _ = run_session(FakeClaude())
    out = link_cites("see [E1] and [E77]", s.ledger)
    assert "[[E1]](https://site1.com/a)" in out and "E77" not in out


def test_nonsense_pitch_skips_research():
    s = Session(FakeClaude(), FakeTavily(), trace_dir=None)
    p = s.start("asdf")
    assert not p.is_valid and not s.ledger.results
