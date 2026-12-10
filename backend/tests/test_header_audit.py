"""A katalógus technikai metaadatainak összevetése a WFDB-fejlécek gépi ellenőrzésével.

A ``data/header_audit.json`` fájlt a ``scripts/audit_headers.py`` állítja elő a
PhysioNetről letöltött fejlécfájlokból (a ``Header audit`` GitHub Actions-
munkafolyamat futtatja). Ez a teszt nem tölt le semmit: a rögzített eredményt
veti össze a kézzel gyűjtött katalógussal. Így ellenőrizhető, hogy egy formailag
helyes, de téves érték (pl. 2 elvezetés 1 helyett) ne maradhasson a katalógusban.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.catalog_sync import load_catalog

AUDIT_PATH = Path(__file__).resolve().parents[1] / "data" / "header_audit.json"
AUDIT = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))["databases"]
CATALOG = {row["source_database_id"]: row for row in load_catalog()}

# Ahol a RECORDS lista hossza indokoltan eltér a leírólapon közölt rekordszámtól.
RECORD_COUNT_EXCEPTIONS = {
    # A lista 3 zajfelvételt (bw, em, ma) is tartalmaz, ezek nem EKG-felvételek.
    "nstdb/1.0.0": 15,
    # A RECORDS listában 21 798 records500 bejegyzés van, a leírólap 21 799 felvételt közöl.
    "ptb-xl/1.0.3": 21798,
}


def mode(counts: dict[str, int]) -> int:
    """A leggyakoribb érték; holtversenynél a nagyobb. A 0 kimarad (jel nélküli vagy csak zajt tartalmazó felvétel)."""
    usable = {int(float(key)): value for key, value in counts.items() if float(key) > 0}
    return max(usable, key=lambda key: (usable[key], key))


@pytest.mark.parametrize("source_id", sorted(CATALOG))
def test_every_dataset_was_audited_without_header_errors(source_id: str) -> None:
    audit = AUDIT[source_id]
    assert audit["header_errors"] == 0
    assert audit["records_checked"] > 0


@pytest.mark.parametrize("source_id", sorted(CATALOG))
def test_catalog_frequency_matches_the_headers(source_id: str) -> None:
    audit, row = AUDIT[source_id], CATALOG[source_id]
    # Több frekvencia esetén (pl. Fantasia) a katalógus a leggyakoribbat közli, és a leírás jelzi az eltérést.
    assert row["frequency"] == mode(audit["frequency_counts"])
    if len(audit["frequencies"]) == 1:
        assert row["frequency"] == audit["frequencies"][0]


@pytest.mark.parametrize("source_id", sorted(CATALOG))
def test_catalog_leads_and_channels_match_the_headers(source_id: str) -> None:
    audit, row = AUDIT[source_id], CATALOG[source_id]
    assert row["leads"] == mode(audit["ecg_lead_counts"]), "EKG-elvezetések: a leggyakoribb érték a fejlécek szerint"
    assert row["signal_channels"] == mode(audit["channel_counts"]), "jelcsatornák: a leggyakoribb érték a fejlécek szerint"


@pytest.mark.parametrize("source_id", sorted(CATALOG))
def test_catalog_duration_range_covers_the_headers(source_id: str) -> None:
    audit, row = AUDIT[source_id], CATALOG[source_id]
    low, high = audit["seconds"]
    assert row["duration_min_s"] <= low + 0.1 and high - 0.1 <= row["duration_max_s"]
    if audit["records_checked"] == audit["records_listed"]:
        # Minden felvétel fejlécét megnéztük: a tartomány pontosan egyezik.
        assert (row["duration_min_s"], row["duration_max_s"]) == (low, high)


@pytest.mark.parametrize("source_id", sorted(CATALOG))
def test_record_count_matches_the_records_list(source_id: str) -> None:
    audit, row = AUDIT[source_id], CATALOG[source_id]
    if audit["records_listed"] is None:  # mappákra bontott lista (pl. Chapman–Shaoxing): nem számolható meg olcsón
        pytest.skip("a RECORDS lista mappákra bontott")
    assert audit["records_listed"] == RECORD_COUNT_EXCEPTIONS.get(source_id, row["records"])


def test_records_without_signal_files_are_documented() -> None:
    """Az AFDB két felvételéhez csak annotáció tartozik: ezt a rekordleírásnak jeleznie kell."""
    afdb = AUDIT["afdb/1.0.0"]
    assert sorted(afdb["records_without_signal_file"]) == ["00735", "03665"]
    assert "23" in CATALOG["afdb/1.0.0"]["records_label"]
