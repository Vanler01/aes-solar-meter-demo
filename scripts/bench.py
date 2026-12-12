"""Benchmark: ingest speed and API latency, on the sample file and on a synthetic 1-year file.

Run:  python scripts/bench.py            (writes a Markdown table to stdout)
All data goes to a temp folder; nothing in data/ is touched.
"""
import importlib
import math
import os
import random
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def make_year_csv(path: Path, days: int = 365) -> int:
    """Synthetic data shaped like the sample: 2 devices, 5-min rows, sine-shaped daytime power."""
    rnd = random.Random(42)  # fixed seed -> same file every run
    t0 = datetime.fromisoformat("2026-01-01T00:00:00+07:00")
    n = 0
    with open(path, "w") as f:
        f.write("timestamp,device_id,power_w,energy_total_kwh,voltage_v,status\n")
        for dev, peak, e in (("INV-01", 4200, 1000.0), ("INV-02", 2500, 500.0)):
            for i in range(days * 288):
                t = t0 + timedelta(minutes=5 * i)
                h = t.hour + t.minute / 60
                p = max(0.0, math.sin((h - 6) / 12 * math.pi)) * peak * rnd.uniform(0.9, 1.0) if 6 <= h <= 18 else 0.0
                e += p * 5 / 60 / 1000
                f.write(f"{t.isoformat()},{dev},{p:.0f},{e:.3f},{rnd.uniform(228, 236):.1f},OK\n")
                n += 1
    return n


def timed(fn, runs: int) -> list[float]:
    out = []
    for _ in range(runs):
        s = time.perf_counter()
        fn()
        out.append((time.perf_counter() - s) * 1000)
    return out


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def bench_dataset(label: str, csv: Path, tmp: Path, day: str, month_from: str, month_to: str) -> list[str]:
    from app import db, ingest
    ing = timed(lambda: ingest.ingest_csv(csv, db.connect(tmp / f"ing-{time.time_ns()}.db")), 3)
    os.environ["AES_DB_PATH"] = str(tmp / f"api-{label}.db")
    os.environ["AES_CSV"] = str(csv)
    os.environ["AES_AUTO_INGEST"] = "1"
    import app.main
    importlib.reload(app.main)
    from fastapi.testclient import TestClient
    c = TestClient(app.main.app)
    rows = c.get("/health").json()["readings"]
    calls = {
        "GET /api/readings (1 day)": lambda: c.get("/api/readings", params={"device_id": "INV-01", "from": day, "to": day}),
        "GET /api/readings (31 days)": lambda: c.get("/api/readings", params={"device_id": "INV-01", "from": month_from, "to": month_to}),
        "GET /api/energy/daily (all days)": lambda: c.get("/api/energy/daily", params={"device_id": "INV-01"}),
        "GET /api/anomalies (all days)": lambda: c.get("/api/anomalies", params={"device_id": "INV-01"}),
    }
    lines = [f"| {label} | ingest {rows:,} rows | {statistics.median(ing):.0f} ms | — | 3 |"]
    for name, fn in calls.items():
        fn()  # warm-up
        xs = timed(fn, 30)
        lines.append(f"| {label} | {name} | {statistics.median(xs):.1f} ms | {pct(xs, 95):.1f} ms | 30 |")
    return lines


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        year = tmp / "year.csv"
        make_year_csv(year)
        print(f"Machine: {os.uname().machine} · Python {sys.version.split()[0]} · {datetime.now():%Y-%m-%d %H:%M}\n")
        print("| data | operation | median | p95 | runs |\n|---|---|---|---|---|")
        for line in bench_dataset("sample (3 days)", ROOT / "data" / "sample_meter_data.csv", tmp,
                                  "2026-12-02", "2026-12-01", "2026-12-03"):
            print(line)
        for line in bench_dataset("synthetic (365 days)", year, tmp, "2026-06-15", "2026-06-01", "2026-07-01"):
            print(line)


if __name__ == "__main__":
    main()
