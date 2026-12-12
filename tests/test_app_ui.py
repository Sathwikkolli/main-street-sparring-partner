"""Headless UI tests: run app.py with Streamlit's AppTest and fake Claude/Tavily clients (no API keys)."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from test_session import FakeClaude, FakeTavily

APP = Path(__file__).resolve().parent.parent / "app.py"


@pytest.fixture
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-0123456789")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-0123456789")
    monkeypatch.setattr("agent.session.ROOT", tmp_path)   # traces go to a temp folder
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    monkeypatch.delenv("MAX_MEETINGS", raising=False)


def _app(monkeypatch, claude):
    monkeypatch.setattr("agent.session.make_clients", lambda: (claude, FakeTavily()))
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def _texts(at) -> str:
    return " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)


def test_full_meeting_in_the_ui(fake_env, monkeypatch):
    at = _app(monkeypatch, FakeClaude())
    at.text_area(key="pitch").input("HomePlate: Detroit home cooks sell dinners to neighbors. 15% commission.")
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert "Round 1/3" in _texts(at)
    for answer in ["We are faster.", "We have 500 cooks signed up.", "Shared kitchens."]:
        at.chat_input[0].set_value(answer).run()
        assert not at.exception, at.exception
    text = _texts(at)
    assert "Ready to open?" in [h.value for h in at.subheader]
    assert "checked your claim" in text                    # the claim in answer 2 was checked live
    assert "Not asked yet" in " ".join(e.label for e in at.expander)


class BrokenClaude:
    """Fails like a real outage, with a key in the error text."""
    def __init__(self):
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        raise ConnectionError("upstream reset; header x-api-key: sk-ant-test-0123456789")


def test_errors_are_friendly_and_never_show_the_key(fake_env, monkeypatch):
    at = _app(monkeypatch, BrokenClaude())
    at.text_area(key="pitch").input("A Caribbean takeout on Livernois Ave in Detroit, $14 plates.")
    at.button[0].click().run()
    assert not at.exception                                  # no traceback reaches the founder
    assert any("didn't respond properly" in e.value for e in at.error)
    shown = " ".join(c.value for c in at.code)
    assert "ConnectionError" in shown and "0123456789" not in shown
    assert at.text_area(key="pitch").value.startswith("A Caribbean")   # the pitch is kept for a retry


def test_missing_key_stops_with_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr("agent.session.ROOT", tmp_path)
    monkeypatch.setattr("agent.session.load_keys", lambda: [])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-0123456789")
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.run()
    assert any("ANTHROPIC_API_KEY is missing" in e.value for e in at.error)


def test_access_code_gate(fake_env, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "detroit-demo")
    at = _app(monkeypatch, FakeClaude())
    assert not at.button and not at.text_area                     # nothing usable before the code
    at.text_input[0].input("wrong").run()
    assert any("isn't right" in e.value for e in at.error)
    at.text_input[0].input("detroit-demo").run()
    assert not at.exception and at.text_area(key="pitch")


def test_meeting_cap_per_visit(fake_env, monkeypatch):
    monkeypatch.setenv("MAX_MEETINGS", "1")
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    at = _app(monkeypatch, FakeClaude())
    at.session_state.meetings_started = 1
    at.run()
    assert any("allows 1 meeting per visit" in i.value for i in at.info)
    assert not [b for b in at.button if b.label == "Start the meeting"]
