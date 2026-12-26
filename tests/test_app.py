"""The pages, driven without a browser."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from gate import visitor

ROOT = Path(__file__).resolve().parent.parent
DESK = "from ui import design\nfrom ui.review import page_desk\ndesign.apply()\npage_desk()\n"
HISTORY = "from ui.records import page_history, page_refs\npage_history()\npage_refs()\n"


def button(at, label):
    return next(b for b in at.button if b.label == label)


def test_home_page_loads():
    at = AppTest.from_file(str(ROOT / "streamlit_dashboard.py"), default_timeout=60).run()
    assert not at.exception


def review_sample(at, sample="INV-005"):
    at.session_state["mode"] = "Sample invoice"
    at.run()
    at.selectbox[0].set_value(sample).run()
    button(at, "Review for payment").click().run()
    assert not at.exception
    return at.session_state["results"][0]


def test_review_a_sample_then_edit_and_run_it_again():
    at = AppTest.from_string(DESK, default_timeout=60).run()
    result = review_sample(at)
    assert result["state"]["case"]["recommendation"] == "hold_for_person"
    assert "pdf" not in result and "charge" not in result
    button(at, "Edit and re-run").click().run()
    assert at.session_state["mode"] == "Paste JSON" and "XX00-9999" in at.session_state["paste_text"]
    at.text_area[0].set_value(at.session_state["paste_text"].replace("XX00-9999", "XX00-2222")).run()
    button(at, "Review for payment").click().run()
    assert not at.exception
    again = at.session_state["results"][0]
    assert again["source"] == "json" and again["state"]["case"]["recommendation"] == "approve"


def test_a_new_session_is_still_limited_and_told_so(monkeypatch, llm_on):
    from types import SimpleNamespace

    from gate import llm
    monkeypatch.setenv("LIMIT_BURST", "1")
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="A note.")])

    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    first = review_sample(AppTest.from_string(DESK, default_timeout=60).run(), "INV-005")
    assert first["state"]["case"]["ai_note"] == "A note." and first["notice"] is None
    at = AppTest.from_string(DESK, default_timeout=60).run()      # a fresh session, as after clearing the cache
    second = review_sample(at, "INV-009")
    assert "request limit" in second["notice"] and second["state"]["case"]["recommendation"] == "reject"
    assert len(calls) == 1 and any("request limit" in box.value for box in at.info)


def test_past_reviews_from_this_visit_can_be_cleared():
    at = AppTest.from_string(HISTORY, default_timeout=60)
    at.session_state["history"] = [{"record_id": "INV-001", "verdict": "reject", "source": "sample", "when": "now", "path": None}]
    at.run()
    button(at, "Clear history").click().run()
    assert at.session_state["history"], "nothing is deleted before the confirm step"
    button(at, "Yes, delete").click().run()
    assert not at.exception and "history" not in at.session_state


def test_two_browsers_get_different_ids(monkeypatch):
    jar = {}
    state = {}
    monkeypatch.setattr(visitor.st, "session_state", state)
    monkeypatch.setattr(visitor.st, "context", type("Context", (), {"cookies": jar})())
    first = visitor.visitor_id()
    assert visitor.visitor_id() == first
    state.clear()
    assert visitor.visitor_id() != first        # a new browser with no cookie
    state.clear()
    jar[visitor.COOKIE] = "a" * 32
    kept = visitor.visitor_id()
    state.clear()
    assert visitor.visitor_id() == kept          # the same cookie gives the same history
    state.clear()
    jar[visitor.COOKIE] = "<script>"
    assert visitor.visitor_id() != kept
