# Benchmark

Reproduce: `make bench` (= `python scripts/bench.py`). Uses a temp folder; the synthetic year is generated with a fixed seed (same file every run).
Machine: Apple Silicon (arm64) MacBook, 16 GB · Python 3.12.10 · 2026-12-12. In-process `TestClient` (no network), 1 warm-up + 30 runs, median and p95.

## Final numbers (v0.1.0)

| data | operation | median | p95 |
|---|---|---|---|
| sample (3 days) | ingest 1,722 rows | 14 ms | — |
| sample (3 days) | GET /api/readings (1 day) | 4.6 ms | 5.2 ms |
| sample (3 days) | GET /api/readings (3 days) | 11.2 ms | 11.6 ms |
| sample (3 days) | GET /api/energy/daily | 1.4 ms | 1.8 ms |
| sample (3 days) | GET /api/anomalies | 3.4 ms | 3.9 ms |
| synthetic 365 days | ingest 210,240 rows | 1,530 ms | — |
| synthetic 365 days | GET /api/readings (1 day) | 5.0 ms | 5.5 ms |
| synthetic 365 days | GET /api/readings (31 days) | 100.6 ms | 105.2 ms |
| synthetic 365 days | GET /api/energy/daily (365 days) | 33.5 ms | 34.3 ms |
| synthetic 365 days | GET /api/anomalies (365 days) | 251.4 ms | 254.7 ms |

## Changes that were measured

| Change | Before | After | Why |
|---|---|---|---|
| Daily kWh: Python loop over all rows → SQL `GROUP BY local_date` | 241.9 ms (1 year) | 33.5 ms | **7.2× faster**. Python had to pull 105,120 rows to get 365 answers; SQLite returns 365 rows. Same numbers: `test_sql_daily_matches_python_reference` |
| `def` endpoints in thread pool → `async def` on the event loop | 400 requests, 50 parallel: **32.96 s** | **4.16 s** | **7.9× faster**, 400/400 OK. Queries take ms; 32+ threads fighting for Python's GIL on every fetched row cost more than they saved (100 jobs: 1 thread 0.22 s vs 32 threads 6.7 s) |

## Reading the numbers
- Real use (3 days, 2 devices) is far below anything a person can notice (< 12 ms).
- Weak spot at scale: `/api/anomalies` over a full year (251 ms) still scans every row in Python. Next step: limit it to a date range like `/api/readings`, or store anomalies at ingest.
- 31-day readings (8,928 rows → ~1 MB JSON) is mostly JSON encoding. For long ranges the page should ask for hourly averages instead of raw 5-minute rows.
- Not measured: PostgreSQL, Docker overhead, a real network.
