import pytest

from fundfacts.router import find_pii, route


@pytest.mark.parametrize("q", ["My PAN is ABCDE1234F", "aadhaar 1234 5678 9012", "call 9876543210",
                               "mail me at ravi@gmail.com", "OTP is 482913", "folio no 1234567890"])
def test_pii_blocked(q):
    assert route(q).intent == "pii"


@pytest.mark.parametrize("q", ["When will I get my account statement?", "Expense ratio of HDFC Flexi Cap?",
                               "minimum SIP of ₹100?"])
def test_no_false_pii(q):
    assert find_pii(q) == []


@pytest.mark.parametrize("q", ["Should I invest in HDFC Mid Cap?", "Which is better, flexi cap or large cap?",
                               "Is HDFC flexi cap good for long term?", "Recommend a tax saving fund"])
def test_advice_refused(q):
    assert route(q).intent == "advice"


@pytest.mark.parametrize("q", ["What returns did HDFC mid cap give?", "3 year CAGR of flexi cap",
                               "Has large cap outperformed the index?"])
def test_performance_refused(q):
    assert route(q).intent == "performance"


@pytest.mark.parametrize("q,scheme,fact", [
    ("Expense ratio of HDFC Flexi Cap?", "flexi_cap", "expense_ratio"),
    ("ELSS lock-in?", "elss", "lock_in"),
    ("Minimum SIP for midcap?", "mid_cap", "min_sip"),
    ("exit load on large cap", "large_cap", "exit_load"),
    ("riskometer of tax saver", "elss", "riskometer"),
    ("benchmark of hdfc flexicap", "flexi_cap", "benchmark"),
])
def test_slots(q, scheme, fact):
    r = route(q)
    assert r.intent == "fact" and r.schemes == [scheme] and r.fact_type == fact
