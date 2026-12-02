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
    assert validate("The expense ratio is 0.74%.", "expense ratio?", ev) == []
    assert any("numbers" in p for p in validate("The expense ratio is 0.65%.", "expense ratio?", ev))
    assert any("advice" in p for p in validate("It is 0.74%, so you should buy it.", "q", ev))
