"""A katalógus mezőinek egyetlen, közös listája.

Miért kell? Korábban a mezőnevek három helyen (INSERT, UPDATE, seed) ismétlődtek;
ha valaki egy új mezőt csak az egyikbe írt be, csendben elveszett az adat.
Most minden SQL-utasítás és szkript ebből a listából dolgozik.

Fontos fogalmi különbség: a ``records`` a felvételek (rekordok) száma, a
``subject_count`` a vizsgálati személyeké. A kettő nem ugyanaz, ezért külön mező.
"""

from __future__ import annotations

CATALOG_TABLE = "ecg_dataset_catalog"
META_TABLE = "app_metadata"

# (oszlopnév, SQLite típus). Az ``id`` és a ``name`` külön kezelt.
CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "TEXT NOT NULL"),
    ("short_name", "TEXT"),
    ("records", "INTEGER"),            # rekordok (felvételek) száma
    ("records_label", "TEXT"),         # mit jelent itt egy „rekord”
    ("subject_count", "INTEGER"),      # személyek száma – NEM azonos a rekordszámmal
    ("frequency", "INTEGER"),          # mintavételezési frekvencia (Hz)
    ("leads", "INTEGER"),              # EKG-elvezetések száma (csak EKG-jel)
    ("signal_channels", "INTEGER"),    # a fejlécben szereplő összes jel (EKG + légzés, vérnyomás stb.)
    ("category", "TEXT NOT NULL"),     # klinikai fókusz
    ("duration", "TEXT"),              # felvételi időtartam szövegesen, a leírólap szerint
    ("duration_min_s", "REAL"),        # a legrövidebb felvétel hossza másodpercben
    ("duration_max_s", "REAL"),        # a leghosszabb felvétel hossza másodpercben
    ("annotations", "TEXT"),
    ("file_format", "TEXT"),
    ("version", "TEXT"),
    ("doi", "TEXT"),
    ("source_database_id", "TEXT"),    # pl. "mitdb/1.0.0"
    ("source_url", "TEXT NOT NULL DEFAULT ''"),
    ("provenance_url", "TEXT"),
    ("license", "TEXT"),
    ("access_conditions", "TEXT"),
    ("lightwave_database_id", "TEXT"),  # csak a PhysioNeten igazolt LightWAVE-azonosító
    ("last_verified", "TEXT"),          # ISO dátum: ÉÉÉÉ-HH-NN
    ("description", "TEXT NOT NULL DEFAULT ''"),
)

FIELD_NAMES: tuple[str, ...] = tuple(name for name, _ in CATALOG_COLUMNS)

# Adatbázisszintű integritási megszorítások (CHECK). Ugyanazokat a szabályokat a
# Pydantic-séma is ellenőrzi; az adatbázis a második védvonal arra az esetre, ha
# valaki a betöltő szkript megkerülésével írna a táblába.
CATALOG_CHECKS: tuple[str, ...] = (
    "records IS NULL OR records >= 0",
    "subject_count IS NULL OR subject_count >= 0",
    "frequency IS NULL OR frequency > 0",
    "leads IS NULL OR leads > 0",
    "signal_channels IS NULL OR signal_channels > 0",
    "leads IS NULL OR signal_channels IS NULL OR leads <= signal_channels",
    "duration_min_s IS NULL OR duration_min_s > 0",
    "duration_min_s IS NULL OR duration_max_s IS NULL OR duration_min_s <= duration_max_s",
    "last_verified IS NULL OR date(last_verified) IS last_verified",  # IS: az érvénytelen dátum NULL-t ad, az = azt átengedné
)

# Többértékű attribútum: az annotációtípusok külön kapcsolótáblában vannak
# (egy adatbázishoz több típus tartozhat), rögzített szótárból.
ANNOTATION_TABLE = "dataset_annotation_type"
ANNOTATION_TYPES: tuple[str, ...] = ("beat", "rhythm", "st", "waveform", "diagnostic", "signal-quality")

# A szabad szöveges keresés mezői. A kliens (frontend/src/domain/search.ts) és a
# szerver (/datasets/search) ugyanezt a listát használja; a közös tesztesetek
# (shared/filter_cases.json) ellenőrzik, hogy a kettő ugyanazt az eredményt adja.
SEARCH_FIELDS: tuple[str, ...] = (
    "name", "short_name", "category", "description", "annotations", "records_label",
    "doi", "source_database_id", "version", "file_format", "license", "access_conditions",
)

SORTABLE_FIELDS = {
    "name": "name COLLATE NOCASE",
    "records": "records",
    "frequency": "frequency",
    "subject_count": "subject_count",
    "leads": "leads",
    "category": "category COLLATE NOCASE",
    "last_verified": "last_verified",
}
