"""SQLite kapcsolat és séma.

Mit csinál?
- ``connect()`` megnyit egy kapcsolatot, és a ``with`` blokk végén LEZÁRJA.
  (A sima ``sqlite3.connect`` ``with`` blokkja csak commitol, nem zár.)
- ``initialize_database()`` létrehozza a táblákat, és lefuttatja a még
  hiányzó migrációkat.

Migráció = egyszeri, számozott sémamódosítás. A ``app_metadata`` táblában
tároljuk, hogy hányadik verziónál tart az adatbázis, így minden lépés csak
egyszer fut le. Minden olyan migráció előtt, amely a meglévő táblát átépíti,
automatikus biztonsági mentés készül a ``backups/`` mappába.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from . import config
from .fields import ANNOTATION_TABLE, ANNOTATION_TYPES, CATALOG_CHECKS, CATALOG_COLUMNS, CATALOG_TABLE, FIELD_NAMES, META_TABLE

# A tesztek ezt átállítják egy ideiglenes fájlra.
DB_PATH: Path = config.database_path()

SCHEMA_VERSION = 3


def quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


TABLE = quote_identifier(CATALOG_TABLE)
ANNOTATIONS = quote_identifier(ANNOTATION_TABLE)


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path or DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
    finally:
        connection.close()


def _catalog_table_sql(table_name: str) -> str:
    columns = ",\n    ".join(f"{quote_identifier(name)} {kind}" for name, kind in CATALOG_COLUMNS)
    checks = ",\n    ".join(f"CHECK ({rule})" for rule in CATALOG_CHECKS)
    return (
        f"CREATE TABLE IF NOT EXISTS {quote_identifier(table_name)} (\n"
        f"    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    {columns},\n    {checks}\n)"
    )


def _annotation_table_sql() -> str:
    allowed = ", ".join(f"'{value}'" for value in ANNOTATION_TYPES)
    return (
        f"CREATE TABLE IF NOT EXISTS {ANNOTATIONS} (\n"
        f"    dataset_id INTEGER NOT NULL REFERENCES {TABLE}(id) ON DELETE CASCADE,\n"
        f"    annotation_type TEXT NOT NULL CHECK (annotation_type IN ({allowed})),\n"
        f"    PRIMARY KEY (dataset_id, annotation_type)\n)"
    )


def _schema_version(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        f"SELECT value FROM {quote_identifier(META_TABLE)} WHERE key = 'schema_version'"
    ).fetchone()
    return int(row["value"]) if row else 1


def _set_schema_version(connection: sqlite3.Connection, version: int) -> None:
    connection.execute(
        f"INSERT OR REPLACE INTO {quote_identifier(META_TABLE)} (key, value) VALUES ('schema_version', ?)",
        (str(version),),
    )


def backup_database(path: Path, label: str) -> Path | None:
    """Konzisztens másolat az SQLite backup API-val. Üres/új DB-nél nem készít mentést."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.parent / "backups" / f"{path.stem}-before-{label}-{stamp}.db"
    target.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as source, connect(target) as destination:
        source.backup(destination)
    return target


def _existing_columns(connection: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {row["name"]: row for row in connection.execute(f"PRAGMA table_info({TABLE})")}


def _migrate_to_v2(connection: sqlite3.Connection, path: Path) -> None:
    """2. migráció: a rekordszám, frekvencia és elvezetésszám nullázható lesz.

    Miért? Korábban ezek NOT NULL mezők voltak 0 / 250 / 2 alapértékkel, így egy
    nem ismert értéket a rendszer csendben „kitalált”. Az új séma szerint a
    hiányzó érték NULL, és a felületen „Not recorded”-ként látszik.
    A meglévő értékek változatlanul átkerülnek.
    """
    columns = _existing_columns(connection)
    needs_rebuild = any(columns.get(name) is not None and columns[name]["notnull"] for name in ("records", "frequency", "leads"))
    if not needs_rebuild:
        return

    backup_database(path, "schema-v2")
    _rebuild_catalog_table(connection, "v2")


def _rebuild_catalog_table(connection: sqlite3.Connection, label: str) -> None:
    """Új szerkezetű tábla létrehozása, az adatok átmásolása, a régi tábla cseréje – egy tranzakcióban."""
    columns = _existing_columns(connection)
    present = [name for name in FIELD_NAMES if name in columns]
    column_list = ", ".join(["id", *present])
    new_table = quote_identifier(f"{CATALOG_TABLE}_{label}")
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.execute("BEGIN")
    connection.execute(_catalog_table_sql(f"{CATALOG_TABLE}_{label}"))
    connection.execute(f"INSERT INTO {new_table} ({column_list}) SELECT {column_list} FROM {TABLE}")
    connection.execute(f"DROP TABLE {TABLE}")
    connection.execute(f"ALTER TABLE {new_table} RENAME TO {TABLE}")
    connection.commit()
    connection.execute("PRAGMA foreign_keys = ON")


def _migrate_to_v3(connection: sqlite3.Connection, path: Path) -> None:
    """3. migráció: adatbázisszintű integritási megszorítások (CHECK) a katalógustáblán.

    Az SQLite meglévő táblához nem tud CHECK-et adni, ezért a táblát újraépítjük.
    Ha a régi adat megsértene egy szabályt, a másolás hibával leáll, a tranzakció
    visszagörgetődik, és a régi tábla érintetlen marad (előtte mentés is készül).
    """
    table_sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (CATALOG_TABLE,)
    ).fetchone()["sql"]
    if "CHECK" in table_sql:
        return
    backup_database(path, "schema-v3")
    try:
        _rebuild_catalog_table(connection, "v3")
    except sqlite3.IntegrityError:
        connection.rollback()
        connection.execute("PRAGMA foreign_keys = ON")
        raise


def initialize_database(path: Path | None = None) -> None:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.execute(_catalog_table_sql(CATALOG_TABLE))
        connection.execute(
            f"CREATE TABLE IF NOT EXISTS {quote_identifier(META_TABLE)} (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        # Régebbi adatbázisokban hiányozhatnak a később felvett oszlopok.
        existing = _existing_columns(connection)
        for name, kind in CATALOG_COLUMNS:
            if name not in existing:
                plain_kind = kind.replace(" NOT NULL", "")
                connection.execute(f"ALTER TABLE {TABLE} ADD COLUMN {quote_identifier(name)} {plain_kind}")
        connection.commit()

        if _schema_version(connection) < 2:
            _migrate_to_v2(connection, path)
        if _schema_version(connection) < 3:
            _migrate_to_v3(connection, path)
        connection.execute(_annotation_table_sql())
        _set_schema_version(connection, SCHEMA_VERSION)
        connection.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{CATALOG_TABLE}_name ON {TABLE} (name COLLATE NOCASE)"
        )
        connection.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{CATALOG_TABLE}_source ON {TABLE} (source_database_id)"
        )
        connection.commit()


def annotation_types_by_dataset(connection: sqlite3.Connection) -> dict[int, list[str]]:
    """Adatbázis-azonosító → annotációtípusok (a szótár sorrendjében)."""
    order = {value: index for index, value in enumerate(ANNOTATION_TYPES)}
    result: dict[int, list[str]] = {}
    for row in connection.execute(f"SELECT dataset_id, annotation_type FROM {ANNOTATIONS}"):
        result.setdefault(row["dataset_id"], []).append(row["annotation_type"])
    return {key: sorted(values, key=order.__getitem__) for key, values in result.items()}


def row_to_dict(row: sqlite3.Row, annotation_types: dict[int, list[str]] | None = None) -> dict[str, Any]:
    types = (annotation_types or {}).get(row["id"], [])
    return {"id": row["id"], **{name: row[name] for name in FIELD_NAMES}, "annotation_types": types}


def fetch_dataset(connection: sqlite3.Connection, dataset_id: int) -> sqlite3.Row | None:
    return connection.execute(f"SELECT * FROM {TABLE} WHERE id = ?", (dataset_id,)).fetchone()
