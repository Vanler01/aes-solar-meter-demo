# AES Solar Meter Demo

Small system for the AES internship homework: load solar-inverter readings from a CSV into a database, serve them through an API, and show them on one web page.

![page](docs/screenshot.png)

## Run

**Option A, Python (tested)**: needs Python 3.11+
```bash
git clone https://github.com/Vanler01/aes-solar-meter-demo.git && cd aes-solar-meter-demo
make setup      # or: make setup PY=python3.12  (if your default python3 is very new)
make run        # http://localhost:8000   (the CSV is loaded automatically on first start)
make test       # 18 tests
```
Without `make`:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```

**Option B, Docker**
```bash
docker compose up --build    # http://localhost:8000
```
> The Dockerfile has **not been run yet**: Docker was not running on the machine where this was written. Option A is the tested path.

Load another CSV by hand (it is safe to run twice, because duplicates are skipped):
```bash
.venv/bin/python -m app.ingest path/to/file.csv
# read=1723 inserted=1722 duplicates_skipped=1 rejected=0
```

## What it does

| Requirement | Where |
|---|---|
| CSV → database | `app/ingest.py` → SQLite `data/meter.db` (table `readings`, key `(device_id, ts_epoch)`) |
| API: data by time range | `GET /api/readings?device_id=INV-01&from=2026-12-02T12:00&to=2026-12-02T14:00` |
| API: daily kWh | `GET /api/energy/daily?device_id=INV-01` |
| Web page: pick a device, power chart, daily kWh table | `GET /` (`app/static/index.html`) |
| Extra: data-quality report | `GET /api/anomalies?device_id=INV-02`, also shown on the page |
| Extra | `GET /devices`, `GET /health`, Swagger UI at `/docs` |

`from` / `to` accept a date (`2026-12-01`) or ISO time. A time without an offset is read as Thai time (+07:00). A bare date in `to` means the whole day. The maximum range is 31 days.

### Example (real output)
```text
$ curl 'localhost:8000/api/energy/daily?device_id=INV-02'
{"device_id":"INV-02","method":"meter counter (next-day start - day start)","days":[
 {"date":"2026-12-01","kwh":19.025,"kwh_power_integral":19.025,"readings":288,"fault_readings":0,"peak_w":2614.0,...},
 {"date":"2026-12-02","kwh":15.674,"kwh_power_integral":15.675,"readings":288,"fault_readings":0,"peak_w":2404.0,...},
 {"date":"2026-12-03","kwh":19.032,"kwh_power_integral":17.53,"readings":288,"fault_readings":8,"peak_w":2620.0,...}]}

$ curl 'localhost:8000/api/readings?device_id=INV-01&from=2026-12-03&to=2026-12-01'
{"detail":"`to` must be after `from`"}        # HTTP 422
```

## Odd things in the data (ข้อมูลแปลก ๆ ที่เจอ)

Full table with numbers: [`docs/data-notes.md`](docs/data-notes.md).

1. **A duplicate row**: INV-01 at 2026-12-02 00:55 appears twice. It is stored once.
2. **30 minutes missing**: INV-01 has no rows from 2026-12-02 13:00 to 13:25. **The energy counter kept counting** (+1.233 kWh at 13:30), so the logger lost the rows; the inverter did not stop.
3. **Fault without a real outage**: INV-02 shows 1 ERROR and 7 FAULT rows on 2026-12-03 10:00–10:35, with power `-1` / `0`, **but the energy counter still rose about 0.19 kWh every 5 minutes**. The panel was producing, and only the power reading or the link failed.
4. **Negative power** (−1 W) in that ERROR row.
5. Both inverters drop about 45% at the same moment on 2026-12-02 11:00–14:05 while status stays OK. This looks like weather or curtailment at the site, not a device fault.

**Why this matters for daily kWh:** summing `power × 5 min` gives 25.055 kWh (INV-01, 12-02) and 17.530 kWh (INV-02, 12-03). The cumulative counter gives **26.116** and **19.032**. The API therefore uses the counter, and shows the power sum next to it. A difference between the two flags a day with a data problem.

**Policy:** rows that cannot be read are rejected with line numbers. Rows that can be read but look odd are **kept and flagged**, never deleted.

## Structure
```
app/
  db.py         SQLite schema + connection
  ingest.py     CSV → DB (validate, flag, skip duplicates, one transaction)
  analysis.py   daily kWh (SQL + simple Python reference), anomaly checks
  main.py       FastAPI endpoints
  static/index.html   page: plain JS + <canvas> (no chart library, works offline)
tests/          18 pytest tests (ingest, timezone, API validation, kWh numbers, concurrency)
scripts/bench.py    benchmark (sample + synthetic 1-year file)
docs/           data-notes · bugs · benchmark
```

## Quality checks run
- `pytest`: **18 passed** (2.1 s)
- Mutation check: 2 bugs were planted back on purpose, and a test failed each time ([`docs/bugs.md`](docs/bugs.md))
- Odd-input probes (SQL injection, Thai text, 5,000 characters, other timezones, HTML) gave correct 404/422 answers and no crash
- Load: 400 requests with 50 in parallel returned 400/400 OK in 4.2 s ([`docs/benchmark.md`](docs/benchmark.md))

## Done / not done
- ✅ All requirements in the brief, plus a data-quality API, tests, and a benchmark
- 🟡 Docker files are written but have not been run
- ⬜ Not done: login, PostgreSQL, alerts (LINE/email) when a FAULT appears, and hourly averages for long ranges. Ideas are in [`NOTES-for-interview.md`](NOTES-for-interview.md)

## Use of AI
I built this with an AI coding assistant (Claude Code), with me reviewing every step. I chose the design: SQLite, keeping and flagging odd rows, counter-based kWh, and no chart library. I checked the data findings against the CSV and ran every number in this README myself. I can explain each file.
