from types import SimpleNamespace

import pytest

from agent.budget import Budget
from agent.ledger import Ledger
from agent.llm import LLM
from agent.models import Question
from agent.tools import TavilyTools
from agent.trace import Tracer


class FlakyTavily:
    def __init__(self, failures):
        self.failures, self.calls = failures, 0

    def search(self, **kw):
        self.calls += 1
        if self.calls <= self.failures:
            raise TimeoutError("tavily timeout")
        return {"results": [{"url": "https://a.com", "title": "A", "content": "hello world text"}]}


def make_tools(client, budget=None):
    tr = Tracer()
    return TavilyTools(client, budget or Budget(), tr, Ledger()), tr


def test_tools_retry_succeeds():
    tools, _ = make_tools(FlakyTavily(1))
    assert [r.ref for r in tools.search("q")] == ["R1"]


def test_tools_retry_then_skip():
    tools, tr = make_tools(FlakyTavily(5))
    assert tools.search("q") == []
    assert [e["kind"] for e in tr.events] == ["tool_error", "tool_error"]


def test_tools_budget_refused():
    client = FlakyTavily(0)
    tools, tr = make_tools(client, Budget(max_tavily=1))
    tools.search("a")
    assert tools.search("b") == [] and client.calls == 1
    assert tr.events[-1]["kind"] == "budget_refused"


class FakeClaude:
    def __init__(self, outputs):
        self.outputs, self.prompts = list(outputs), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.prompts.append(kw["messages"][0]["content"])
        block = SimpleNamespace(type="tool_use", input=self.outputs.pop(0))
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def test_structured_retries_on_validation_error():
    fake = FakeClaude([{"oops": 1}, {"question": "Why? [E1]", "cites": ["E1"]}])
    q = LLM(fake, Tracer()).structured("m", "sys", "user", Question, phase="t")
    assert q.cites == ["E1"]
    assert "previous output was invalid" in fake.prompts[1]


def test_structured_gives_up_after_two():
    fake = FakeClaude([{"oops": 1}, {"oops": 2}])
    with pytest.raises(RuntimeError):
        LLM(fake, Tracer()).structured("m", "sys", "user", Question, phase="t")
