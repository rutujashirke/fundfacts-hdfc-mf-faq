"""The allow-list. `data/sources.csv` is the only place a URL can enter the system."""
from __future__ import annotations

import csv
from dataclasses import dataclass

from . import config


class SourceNotAllowed(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    id: str
    tier: str
    scheme: str
    doc_type: str
    title: str
    url: str
    as_of_date: str
    snapshot: str


def load_sources() -> list[Source]:
    with open(config.SOURCES_CSV, newline="", encoding="utf-8") as f:
        return [Source(**row) for row in csv.DictReader(f)]


def allowed_urls() -> set[str]:
    return {s.url for s in load_sources()}


def assert_allowed(url: str) -> None:
    if url not in allowed_urls():
        raise SourceNotAllowed(f"URL is not in data/sources.csv: {url}")


def by_id() -> dict[str, Source]:
    return {s.id: s for s in load_sources()}
