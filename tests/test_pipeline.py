import json

import pytest

from fundfacts import config
from fundfacts.sources import SourceNotAllowed, assert_allowed, load_sources


def test_allow_list_has_15_to_25_sources():
    assert 15 <= len(load_sources()) <= 25


def test_unknown_url_rejected():
    with pytest.raises(SourceNotAllowed):
        assert_allowed("https://some-blog.example.com/hdfc-flexi-cap-review")


def test_no_performance_text_in_index():
    text = config.DOCS_PATH.read_text(encoding="utf-8")
    for banned in ("Scheme Returns", "since inception", "Value of Investment", "NAV (01/12/2026)"):
        assert banned not in text


def test_every_scheme_has_every_core_fact():
    facts = json.loads(config.FACTS_PATH.read_text())
    for scheme in config.SCHEMES:
        have = {f["fact_type"] for f in facts if f["scheme"] == scheme}
        for ft in ("expense_ratio", "exit_load", "min_sip", "lock_in", "riskometer", "benchmark", "fund_manager"):
            assert ft in have, (scheme, ft)


def test_chunks_respect_size_and_boundaries():
    chunks = [json.loads(l) for l in config.CHUNKS_PATH.read_text().splitlines()]
    assert all(c["n_tokens"] <= config.CHUNK_MAX_TOKENS for c in chunks)
    assert len({c["chunk_id"] for c in chunks}) == len(chunks)
