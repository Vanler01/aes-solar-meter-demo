# Notes for the interview (15-minute talk + demo)

## 0. Before leaving home
- [ ] `make run` works with Wi-Fi **off** (the page uses no CDN) · laptop charged
- [ ] Browser tabs ready: `localhost:8000` · `localhost:8000/docs` · `docs/data-notes.md`
- [ ] Note: `/docs` (Swagger UI) loads its files from a CDN, so it needs internet. Without Wi-Fi, show the API with `curl` instead
- [ ] Terminal ready with `make test` and one `curl`

## 1. Problem (1 min)
Two solar inverters log every 5 minutes for 3 days. The brief: load the data into a DB, provide a range API and a daily kWh API, and build one page with a device picker, a power chart and a kWh table.

## 2. Architecture (2 min)
```
CSV ──ingest.py──▶ SQLite (readings) ──FastAPI──▶ JSON API ──▶ index.html (canvas chart + table)
                     │  key (device, time)        /api/readings  /api/energy/daily  /api/anomalies
                     └─ flags: status_not_ok, negative_power
```
- **FastAPI**: Python, automatic input checks, free Swagger docs at `/docs`.
- **SQLite**: one file, no server. The SQL is standard, so moving to PostgreSQL means changing only `db.py`.
- **No chart library**: about 60 lines of canvas code. It works offline, and I can explain every line.

## 3. Odd data found: the most important part (5 min). Demo: switch INV-01 → INV-02
1. Duplicate row → the primary key stores it once (ingest says `duplicates_skipped=1`).
2. 30-minute gap on INV-01 → the line breaks and the gap is shaded yellow; the table shows 282/288.
3. **The counter kept counting during the gap** (+1.233 kWh), so the logger lost the rows; the inverter did not stop.
4. INV-02 ERROR/FAULT for 40 minutes with power 0/−1, **while the counter still rose**. That means a sensor or communication fault, not a real outage. Show the red dots.
5. Both devices drop together at midday on 12-02, a site-level cause (cloud?). Ask them: *"Do you see this kind of curtailment at your sites?"*

## 4. Decisions (3 min)
| Decision | Why | Option not taken |
|---|---|---|
| Daily kWh from the **cumulative counter** | It survives missing rows and broken power readings. The power sum is shown only as a check | Sum of power × 5 min: 1.06 and 1.50 kWh too low on the bad days |
| Keep and flag odd rows | An operator needs to see faults; deleting hides them | Deleting or cleaning them |
| Cut days in **Thai time** | Cutting in UTC moves 00:00–06:59 into the previous day | — |
| Ingest is idempotent | Re-running the job must not double the data | Plain INSERT |
| `async def` endpoints | Measured 7.9× faster under 50 parallel requests | Thread pool (it also crashed with a shared connection, bug B1) |

## 5. How I checked it (2 min)
- 18 tests, including the exact kWh numbers, validation and concurrency.
- **Mutation check**: I planted 2 bugs back on purpose and a test caught each. The first try found a gap in the tests (B3), so I added a test.
- Load test: 400 requests, 50 in parallel → it crashed once, which is how I found **B1**. Fixed, then measured again.
- Benchmark on a synthetic 1-year file: daily kWh went from 242 ms to 33 ms after moving the grouping into SQL.

## 6. With more time (1 min)
1. **Alert** (LINE/email) when status ≠ OK or when counter and power disagree. This is the most useful next step for operations.
2. PostgreSQL + TimescaleDB and hourly averages for long ranges.
3. Ingest from the real logger (MQTT/Modbus or an API) instead of a CSV, scheduled.
4. A "compare devices" view: kWh per kW installed, so different sizes compare fairly.
5. Run the Dockerfile and add CI (GitHub Actions running pytest).

## 7. Added the night before (show if time allows)
- Language switch (Thai / English / Chinese), top right; the choice is remembered.
- Date pickers only allow days that have data; From can't be after To.
- Chart time labels are spaced by width, so they don't overlap on narrow screens.

## Likely questions
- *"Why not React?"* One page, short deadline, and I must explain every line. Plain JS is enough here.
- *"What if the counter resets?"* `find_anomalies` flags `counter_drops`. The daily kWh would then need a reset-aware sum (add positive steps only). That isn't needed for this data.
- *"How much was AI?"* I used Claude Code to write the code faster. I made the decisions and checked the data and numbers myself; see the README.
- *"Can it handle more data?"* A 1-year synthetic file loads in 1.5 s, and day queries take 5 ms. The weak spot is the year-wide anomalies call (251 ms); the next fix is to limit it by date.
- *"Does it update in real time?"* Not now: the brief is a fixed 3-day file, and the page reloads data when opened or when a filter changes. For live data: first poll the latest range every 60 s; for real use, the logger sends readings over MQTT into the DB and the server pushes to the page with SSE or WebSocket. The idempotent ingest already handles resent rows.
