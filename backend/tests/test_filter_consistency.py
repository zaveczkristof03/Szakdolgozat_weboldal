"""Kliens- és szerveroldali szűrés egyezése.

A felület a böngészőben szűr (frontend/src/domain/search.ts), a /datasets/search
végpont a szerveren (SQL). A két megvalósítás közös tesztesetekből dolgozik
(shared/filter_cases.json): ugyanezeket az eseteket a frontend domain-tesztjei is
lefuttatják. Ha valaki csak az egyik oldalon módosít egy szabályt, valamelyik
oldal tesztje megbukik.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

CASES_PATH = Path(__file__).resolve().parents[2] / "shared" / "filter_cases.json"
CASES = json.loads(CASES_PATH.read_text(encoding="utf-8"))["cases"]

# A kliens szűrőneve → a szerver lekérdezési paramétere.
PARAMETER_NAMES = {
    "search": "q", "minFrequency": "min_frequency", "category": "category", "leads": "leads",
    "license": "license", "annotation": "annotation_type", "fileFormat": "file_format",
}


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_server_search_matches_the_shared_case(catalog_client, case: dict) -> None:
    params = {PARAMETER_NAMES[key]: value for key, value in case["filters"].items()}
    response = catalog_client.get("/datasets/search", params={**params, "page_size": 100})
    assert response.status_code == 200, response.text
    names = sorted(item["short_name"] or item["name"] for item in response.json()["items"])
    assert names == sorted(case["expected"])


def test_server_and_client_search_the_same_fields() -> None:
    """A szabad szöveges keresés mezőlistája a két oldalon azonos."""
    from app.fields import SEARCH_FIELDS

    source = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "domain" / "search.ts").read_text(encoding="utf-8")
    body = source.split("export function datasetSearchText", 1)[1].split("]", 1)[0]
    client_fields = [part.strip().removeprefix("db.") for part in body.split("[", 1)[1].replace("\n", " ").split(",") if part.strip()]
    assert client_fields == list(SEARCH_FIELDS)


def test_sorting_puts_missing_values_last_in_both_directions(catalog_client) -> None:
    for direction in ("asc", "desc"):
        items = catalog_client.get("/datasets/search", params={"sort_by": "subject_count", "sort_direction": direction, "page_size": 100}).json()["items"]
        values = [item["subject_count"] for item in items]
        known = [value for value in values if value is not None]
        assert values == known + [None] * (len(values) - len(known))
        assert known == sorted(known, reverse=direction == "desc")
