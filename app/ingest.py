"""Load the meter CSV into SQLite.

Rules (see docs/data-notes.md for why):
- Bad rows (missing column, not a number, bad timestamp) are rejected and listed, never guessed.
- Exact duplicates (same device + timestamp) are skipped by the PRIMARY KEY -> safe to run twice.
- Odd but valid rows (FAULT/ERROR status, negative power) are KEPT and flagged, not deleted:
  deleting them would hide the fault from the chart and from the people who must fix the inverter.

Run:  python -m app.ingest data/sample_meter_data.csv
"""
import csv
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db

THAI_TZ = timezone(timedelta(hours=7))
REQUIRED = ["timestamp", "device_id", "power_w", "energy_total_kwh", "voltage_v", "status"]


@dataclass
class IngestResult:
    rows_read: int = 0
    inserted: int = 0
    duplicates: int = 0
    rejected: list[tuple[int, str]] = field(default_factory=list)  # (line number, reason)


def parse_timestamp(text: str) -> datetime:
    """ISO 8601 -> aware datetime. A timestamp without offset is treated as Thai time."""
    t = datetime.fromisoformat(text.strip())
    return t if t.tzinfo else t.replace(tzinfo=THAI_TZ)


def parse_row(row: dict) -> dict:
    """Validate one CSV row. Raises ValueError with a readable reason."""
    missing = [c for c in REQUIRED if not (row.get(c) or "").strip()]
    if missing:
        raise ValueError(f"missing {', '.join(missing)}")
    ts = parse_timestamp(row["timestamp"])
    power = float(row["power_w"])
    energy = float(row["energy_total_kwh"])
    voltage = float(row["voltage_v"])
    status = row["status"].strip().upper()

    flags = []
    if power < 0:
        flags.append("negative_power")
    if status != "OK":
        flags.append("status_not_ok")
    return {
        "device_id": row["device_id"].strip(),
        "ts": ts.isoformat(),
        "ts_epoch": int(ts.timestamp()),
        "local_date": ts.astimezone(THAI_TZ).date().isoformat(),  # cut days in Thai time, not UTC
        "power_w": power,
        "energy_total_kwh": energy,
        "voltage_v": voltage,
        "status": status,
        "flags": ",".join(flags),
    }


def ingest_csv(path: Path | str, conn=None) -> IngestResult:
    conn = conn or db.connect()
    result = IngestResult()
    # utf-8-sig strips a BOM if Excel saved the file; newline="" lets csv handle CRLF
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or any(c not in reader.fieldnames for c in REQUIRED):
            raise ValueError(f"CSV header must contain: {', '.join(REQUIRED)}; got {reader.fieldnames}")
        with conn:  # one transaction: all rows or none
            for line_no, row in enumerate(reader, start=2):  # line 1 is the header
                result.rows_read += 1
                try:
                    rec = parse_row(row)
                except (ValueError, TypeError) as e:
                    result.rejected.append((line_no, str(e)))
                    continue
                cur = conn.execute(
                    """INSERT OR IGNORE INTO readings
                       (device_id, ts, ts_epoch, local_date, power_w, energy_total_kwh, voltage_v, status, flags)
                       VALUES (:device_id, :ts, :ts_epoch, :local_date, :power_w, :energy_total_kwh,
                               :voltage_v, :status, :flags)""",
                    rec,
                )
                if cur.rowcount:
                    result.inserted += 1
                else:
                    result.duplicates += 1
            conn.execute(
                "INSERT INTO ingest_runs (source, rows_read, inserted, duplicates, rejected) VALUES (?,?,?,?,?)",
                (str(path), result.rows_read, result.inserted, result.duplicates, len(result.rejected)),
            )
    return result


def main(argv: list[str]) -> int:
    path = argv[1] if len(argv) > 1 else "data/sample_meter_data.csv"
    r = ingest_csv(path)
    print(f"read={r.rows_read} inserted={r.inserted} duplicates_skipped={r.duplicates} rejected={len(r.rejected)}")
    for line_no, reason in r.rejected[:20]:
        print(f"  line {line_no}: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
