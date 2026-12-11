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

MAX_RECORDS = 600         # ennyi felvétel fejlécét olvassuk legfeljebb adatbázisonként
MAX_FOLDERS = 4           # mappákra bontott listánál szintenként ennyi mappába lépünk be
# Ahol a RECORDS lista több változatot is felsorol, csak a katalógusban leírtat nézzük.
RECORD_FILTERS: dict[str, str] = {"ptb-xl/1.0.3": "records500/"}
RECORD_LIST_DIRS: dict[str, str] = {"challenge-2017/1.0.0": "training/"}

# Jelnév → jeltípus. EKG: a standard elvezetések, a módosított (ML…, MV…, mod.…)
# és a bipoláris mellkasi elvezetések (CM5, CC5, V1-V2 …), a Frank-féle ortogonális
# és az EASI-elvezetések (E-S, A-S, A-I), a régi D1–D4 jelölés, illetve az „ECG”
# szót tartalmazó nevek. Minden más (RESP, BP, noise…) nem EKG.
import re  # noqa: E402

ECG_PATTERNS = (
    r"(I|II|III|AVR|AVL|AVF|V[1-6])",          # standard 12 elvezetés
    r"(ML|M)(I{1,3}|[1-6])|MV[1-6]|MOD\.?V[1-6]",  # módosított (Holter, Mason–Likar)
    r"C[MC][1-6]|V[1-6]V[1-6]",                # bipoláris mellkasi
    r"V[XYZ]|[XYZ]",                           # Frank-féle ortogonális
    r"[EA]S|AI",                               # EASI
    r"D[1-4]|DI{1,3}",                         # európai jelölés
    r".*ECG.*",
)
ECG_REGEX = re.compile("^(?:" + "|".join(ECG_PATTERNS) + ")$")


def normalize(name: str) -> str:
    return name.strip().upper().replace(" ", "").replace("-", "")


def classify(name: str) -> str:
    """``ecg`` vagy ``other`` (légzés, vérnyomás, zaj- és jelölőcsatorna stb.)."""
    return "ecg" if ECG_REGEX.match(normalize(name)) else "other"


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
    has_signal_file: bool | None = bool(files)
    try:
        for f in files:
            code = requests.head(f"{BASE_URL}{pn_dir}/{f}", timeout=60, allow_redirects=True).status_code
            if code == 404:
                has_signal_file = False
            elif code != 200:  # pl. 429 (túl sok kérés) vagy 5xx: nem tudjuk eldönteni
                has_signal_file = None
                break
    except Exception:  # noqa: BLE001 – hálózati hiba: nem tudjuk, ezt jelöljük
        has_signal_file = None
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
        "records_without_signal_file": [r["record"] for r in ok if r["has_signal_file"] is False],
        "signal_file_check_failed": sum(r["has_signal_file"] is None for r in ok),
        "channel_layouts": sorted({" ".join(r["signal_names"]) for r in ok})[:12],
        "signal_channels": span("n_sig"),
        "ecg_leads": span("ecg"),
        "frequencies": sorted({r["fs"] for r in ok if r["fs"]}),
        "frequency_counts": {str(fs): sum(r["fs"] == fs for r in ok) for fs in sorted({r["fs"] for r in ok if r["fs"]})},
        "ecg_lead_counts": {str(n): sum(r["ecg"] == n for r in ok) for n in sorted({r["ecg"] for r in ok})},
        "channel_counts": {str(n): sum(r["n_sig"] == n for r in ok) for n in sorted({r["n_sig"] for r in ok})},
        "records_by_frequency": {str(fs): [r["record"] for r in ok if r["fs"] == fs][:10] for fs in sorted({r["fs"] for r in ok if r["fs"]})},
        "seconds": span("seconds"),
        "signal_names": sorted({n for r in ok for n in r["signal_names"]}),
        "non_ecg_signals": sorted({n for r in ok for n in r["signal_names"] if classify(n) != "ecg"}),
        "units": sorted({u for r in ok for u in r["units"]}),
    }


def main() -> int:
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
        session = requests.Session()
        session.mount("https://", requests.adapters.HTTPAdapter(max_retries=requests.adapters.Retry(total=4, backoff_factor=2)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(lambda r: read_one(wfdb, session, database, r), records))
        summary = summarize(rows)
        summary["records_listed"] = total
        summary["catalog"] = {k: entry.get(k) for k in ("records", "frequency", "leads", "signal_channels")}
        result[database] = summary
        print("AUDIT " + json.dumps({"db": database, **summary}, ensure_ascii=False), flush=True)
    OUTPUT_PATH.write_text(
        json.dumps({"generated": date.today().isoformat(), "max_records": MAX_RECORDS, "databases": result},
                   ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"Kész: {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
