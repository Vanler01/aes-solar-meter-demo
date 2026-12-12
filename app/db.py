"""SQLite storage for inverter readings.

Why SQLite: one file, no server, ships with Python. The schema is plain SQL,
so moving to PostgreSQL later only means changing the connection code.
"""
import os
import sqlite3
from pathlib import Path

def default_db() -> Path:
    # read at call time (not import time) so tests can point it at a temp file
    return Path(os.environ.get("AES_DB_PATH", Path(__file__).resolve().parent.parent / "data" / "meter.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    device_id        TEXT    NOT NULL,
    ts               TEXT    NOT NULL,  -- original ISO 8601 text, e.g. 2026-12-01T00:05:00+07:00
    ts_epoch         INTEGER NOT NULL,  -- seconds since 1970 UTC: used for sorting / range queries
    local_date       TEXT    NOT NULL,  -- YYYY-MM-DD in Thai time (+07:00): used for daily kWh
    power_w          REAL    NOT NULL,
    energy_total_kwh REAL    NOT NULL,  -- cumulative meter (never resets in this data)
    voltage_v        REAL    NOT NULL,
    status           TEXT    NOT NULL,
    -- comma list of data-quality flags set at ingest, e.g. "negative_power,status_not_ok"
    flags            TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (device_id, ts_epoch)   -- makes ingest idempotent: same reading twice = one row
);
CREATE INDEX IF NOT EXISTS idx_readings_date ON readings (device_id, local_date);

CREATE TABLE IF NOT EXISTS ingest_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT    NOT NULL,
    started_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    rows_read   INTEGER NOT NULL,
    inserted    INTEGER NOT NULL,
    duplicates  INTEGER NOT NULL,
    rejected    INTEGER NOT NULL
);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open the database and make sure the tables exist."""
    path = Path(path or default_db())
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # rows behave like dicts
    conn.executescript(SCHEMA)
    return conn
