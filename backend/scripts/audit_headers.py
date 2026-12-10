"""A katalógus technikai metaadatainak ellenőrzése a WFDB-fejlécfájlok alapján.

Mit csinál?
- A ``data/catalog.json`` minden adatbázisánál végigolvassa a PhysioNet RECORDS
  listáját, és felvételek egy mintájának (kis adatbázisnál az összesnek, nagynál
  egyenletesen kiválasztott legfeljebb ``MAX_RECORDS`` felvételnek) beolvassa a
  fejlécét (``.hea``). A jelfájlokat NEM tölti le, csak azt nézi meg, léteznek-e.
- Fejlécenként rögzíti: a jelek (csatornák) számát, ebből az EKG-jelek számát
  (jelnév alapján, lásd ``classify``), a mintavételezési frekvenciát, a felvétel
  hosszát másodpercben, és hogy a jelfájl tényleg letölthető-e.
- Az eredményt a ``data/header_audit.json`` fájlba írja adatbázisonként
  összesítve (minimum/maximum, előforduló értékek), a katalógus értékei mellé.

Miért kell? A leírólapok sokszor a fájlban lévő jelek számát adják meg, ami nem
mindig az EKG-elvezetések száma (1.3. és 2.5. alfejezet a dolgozatban). A fejléc
gépi olvasása független, megismételhető ellenőrzés a kézi adatgyűjtés mellé.
Az eredményt a ``tests/test_header_audit.py`` veti össze a katalógussal.

Futtatás a backend mappából (internet kell hozzá, kb. 5–10 perc):
    python scripts/audit_headers.py
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
CATALOG_PATH = BACKEND_DIR / "data" / "catalog.json"
OUTPUT_PATH = BACKEND_DIR / "data" / "header_audit.json"
BASE_URL = "https://physionet.org/files/"

MAX_RECORDS = 60          # ennyi felvétel fejlécét olvassuk legfeljebb adatbázisonként
MAX_FOLDERS = 4           # mappákra bontott listánál szintenként ennyi mappába lépünk be
# Ahol a RECORDS lista több változatot is felsorol, csak a katalógusban leírtat nézzük.
RECORD_FILTERS: dict[str, str] = {"ptb-xl/1.0.3": "records500/"}
RECORD_LIST_DIRS: dict[str, str] = {"challenge-2017/1.0.0": "training/"}

# Jelnév → jeltípus. EKG: a standard és módosított elvezetések, a Frank-féle
# ortogonális elvezetések, illetve az „ECG” szót tartalmazó nevek.
STANDARD_LEADS = {"I", "II", "III", "AVR", "AVL", "AVF", "V1", "V2", "V3", "V4", "V5", "V6"}
MODIFIED_LEADS = {"MLI", "MLII", "MLIII", "ML2", "ML3", "MV1", "MV2", "MV3", "MV4", "MV5", "MV6", "D3", "V"}
FRANK_LEADS = {"VX", "VY", "VZ", "X", "Y", "Z"}


def normalize(name: str) -> str:
    return name.strip().upper().replace(" ", "").replace("-", "")


def classify(name: str) -> str:
    """``ecg`` vagy ``other`` (légzés, vérnyomás, jelölőcsatorna stb.)."""
    n = normalize(name)
    if n in STANDARD_LEADS or n in MODIFIED_LEADS or n in FRANK_LEADS or "ECG" in n:
        return "ecg"
    return "other"


def pick_evenly(items: list[str], k: int) -> list[str]:
    if len(items) <= k:
        return items
    step = len(items) / k
    return [items[int(i * step)] for i in range(k)]


def list_records(wfdb: Any, database: str) -> tuple[int | None, list[str]]:
    """(a gyökérlista hossza, ha nem mappákból áll; a mintába vett felvételek útvonala)."""
    prefix = RECORD_LIST_DIRS.get(database, "")
    wanted = RECORD_FILTERS.get(database)

    def walk(prefix: str, depth: int) -> list[str]:
        location = f"{database}/{prefix.rstrip('/')}" if prefix else database
        entries = [e for e in wfdb.get_record_list(location) if e]
        folders = [e for e in entries if e.endswith("/")]
        records = [f"{prefix}{e}" for e in entries if not e.endswith("/")]
        if wanted:
            records = [r for r in records if r.startswith(wanted)]
        if folders and depth < 3:
            for folder in pick_evenly(folders, MAX_FOLDERS):
                records.extend(walk(f"{prefix}{folder}", depth + 1))
        return records

    location = f"{database}/{prefix.rstrip('/')}" if prefix else database
    root = [e for e in wfdb.get_record_list(location) if e]
    total = None if any(e.endswith("/") for e in root) else len(
        [e for e in root if not wanted or e.startswith(wanted)]
    )
    return total, pick_evenly(walk(prefix, 0), MAX_RECORDS)


def read_one(wfdb: Any, requests: Any, database: str, record: str) -> dict[str, Any]:
    folder, name = (record.rsplit("/", 1) if "/" in record else ("", record))
    pn_dir = f"{database}/{folder}" if folder else database
    try:
        header = wfdb.rdheader(name, pn_dir=pn_dir)
    except Exception as exc:  # noqa: BLE001 – a hibát rögzítjük, nem állunk meg
        return {"record": record, "error": f"{type(exc).__name__}: {exc}"}
    names = list(header.sig_name or [])
    files = sorted(set(header.file_name or []))
    has_signal_file = bool(files) and all(
        requests.head(f"{BASE_URL}{pn_dir}/{f}", timeout=30, allow_redirects=True).status_code == 200
        for f in files
    )
    fs = float(header.fs) if header.fs else None
    return {
        "record": record,
        "n_sig": int(header.n_sig or 0),
        "ecg": sum(classify(n) == "ecg" for n in names),
        "signal_names": names,
        "units": list(header.units or []),
        "fs": fs,
        "seconds": round(header.sig_len / fs, 1) if fs and header.sig_len else None,
        "has_signal_file": has_signal_file,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if "error" not in r]

    def span(key: str) -> list[float | None]:
        values = [r[key] for r in ok if r.get(key) is not None]
        return [min(values), max(values)] if values else [None, None]

    return {
        "records_checked": len(rows),
        "header_errors": len(rows) - len(ok),
        "records_without_signal_file": [r["record"] for r in ok if not r["has_signal_file"]],
        "signal_channels": span("n_sig"),
        "ecg_leads": span("ecg"),
        "frequencies": sorted({r["fs"] for r in ok if r["fs"]}),
        "seconds": span("seconds"),
        "signal_names": sorted({n for r in ok for n in r["signal_names"]}),
        "non_ecg_signals": sorted({n for r in ok for n in r["signal_names"] if classify(n) != "ecg"}),
        "units": sorted({u for r in ok for u in r["units"]}),
    }


def print_notices(start: int, end: int) -> int:
    """A kész eredmény tömör kiírása GitHub Actions-megjegyzésként (adatbázisonként egy sor)."""
    data = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))["databases"]
    for database, s in list(data.items())[start:end]:
        compact = {k: s.get(k) for k in ("records_listed", "records_checked", "header_errors",
                                         "records_without_signal_file", "signal_channels", "ecg_leads",
                                         "frequencies", "seconds", "non_ecg_signals", "units", "catalog", "error")}
        print(f"::notice title={database}::{json.dumps(compact, ensure_ascii=False)}")
    return 0


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--notices":
        return print_notices(int(sys.argv[2]), int(sys.argv[3]))
    try:
        import requests
        import wfdb
    except ImportError:
        print("Hiányzó csomag: pip install wfdb", file=sys.stderr)
        return 1
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    result: dict[str, Any] = {}
    for entry in catalog:
        database = entry.get("source_database_id")
        if not database:
            continue
        print(f"{database} …", flush=True)
        try:
            total, records = list_records(wfdb, database)
        except Exception as exc:  # noqa: BLE001
            result[database] = {"error": f"RECORDS: {type(exc).__name__}: {exc}"}
            continue
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(lambda r: read_one(wfdb, requests, database, r), records))
        summary = summarize(rows)
        summary["records_listed"] = total
        summary["catalog"] = {k: entry.get(k) for k in ("records", "frequency", "leads", "signal_channels")}
        result[database] = summary
        print(f"   {summary['records_checked']} fejléc, csatorna {summary['signal_channels']}, "
              f"EKG {summary['ecg_leads']}, fs {summary['frequencies']}", flush=True)
    OUTPUT_PATH.write_text(
        json.dumps({"generated": date.today().isoformat(), "max_records": MAX_RECORDS, "databases": result},
                   ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"Kész: {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
