import re

import pytest

from fundfacts.assistant import ask
from fundfacts.generate import split_sentences, validate
from fundfacts.retrieve import Evidence
from fundfacts.sources import allowed_urls


@pytest.mark.parametrize("q,expect", [
    ("Expense ratio of HDFC Flexi Cap?", "0.74%"),
    ("ELSS lock-in?", "3 years"),
    ("Minimum SIP for HDFC ELSS?", "₹500"),
    ("exit load on mid cap", "1.00%"),
    ("benchmark of HDFC large cap", "NIFTY 100"),
    ("riskometer of HDFC mid cap", "Very High"),
])
def test_factual_answers(q, expect):
    a = ask(q)
    assert a.kind == "answer"
    assert expect in a.text
    assert a.citation["url"] in allowed_urls()
    assert a.last_updated
    assert len(split_sentences(a.text)) <= 3


def test_refusal_has_educational_link_and_no_date():
    a = ask("Should I buy HDFC Flexi Cap?")
    assert a.kind == "refusal" and a.citation and a.last_updated is None


def test_pii_not_echoed():
    a = ask("My PAN is ABCDE1234F, what is the exit load?")
    assert a.kind == "pii_block" and "ABCDE1234F" not in a.text and a.citation is None


def test_clarifies_when_scheme_missing():
    assert ask("What is the exit load?").kind == "clarify"


def test_validator_catches_made_up_numbers_and_advice():
    ev = [Evidence("TER: 0.74", "u", "t", "T1", "2026-12-01", "flexi_cap", "expense_ratio", 1.0, "fact")]
    assert validate("The expense ratio of HDFC Flexi Cap Fund (Direct Plan) is 0.74%.", "expense ratio?", ev) == []
    assert any("numbers" in p for p in validate("The expense ratio of HDFC Flexi Cap Fund (Direct Plan) is 0.65%.", "expense ratio?", ev))
    assert any("advice" in p for p in validate("It is 0.74%, so you should buy it.", "q", ev))


def test_label_style_llm_answer_falls_back_to_template(monkeypatch):
    from fundfacts import generate
    monkeypatch.setattr(generate, "call_groq", lambda messages, timeout=25: ("TER: 0.98", "fake-model"))
    a = ask("TER of HDFC large cap direct plan?")
    assert a.kind == "answer" and "0.98%" in a.text and a.text.startswith("The expense ratio")
    assert a.debug["fallback"] == "fact_template"


def test_good_llm_answer_is_kept(monkeypatch):
    from fundfacts import generate
    good = "The expense ratio of HDFC Large Cap Fund (Direct Plan) is 0.98%."
    monkeypatch.setattr(generate, "call_groq", lambda messages, timeout=25: (good, "fake-model"))
    a = ask("TER of HDFC large cap direct plan?")
    assert a.text == good and a.debug["llm_model"] == "fake-model"


def test_llm_with_wrong_number_is_rejected(monkeypatch):
    from fundfacts import generate
    bad = "The expense ratio of HDFC Large Cap Fund (Direct Plan) is 0.65%."
    monkeypatch.setattr(generate, "call_groq", lambda messages, timeout=25: (bad, "fake-model"))
    a = ask("TER of HDFC large cap direct plan?")
    assert "0.65" not in a.text and "0.98%" in a.text


def test_percentage_without_unit_is_rejected(monkeypatch):
    from fundfacts import generate
    bad = "The TER of HDFC Large Cap Fund (Direct Plan) is 0.98."
    monkeypatch.setattr(generate, "call_groq", lambda messages, timeout=25: (bad, "fake-model"))
    a = ask("TER of HDFC large cap direct plan?")
    assert "0.98%" in a.text


def test_unfinished_last_sentence_is_dropped():
    from fundfacts.generate import tidy_ending
    assert tidy_ending("Use CAMS or KFintech with your PAN. You can") == "Use CAMS or KFintech with your PAN."
    assert tidy_ending("The exit load is Nil") == "The exit load is Nil."
