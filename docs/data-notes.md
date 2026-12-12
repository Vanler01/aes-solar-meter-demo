# Data notes — what is odd in `sample_meter_data.csv`

Checked with a script on 2026-12-12 (all numbers below come from that run; the same checks run live in `GET /api/anomalies` and in `tests/test_app.py`).

## Shape
- 1,723 data rows · columns `timestamp, device_id, power_w, energy_total_kwh, voltage_v, status`
- 2 devices × 3 days × 288 slots (every 5 min) = **1,728 expected**
- All timestamps carry `+07:00`; rows are already in time order; no empty cells.

## Findings

| # | What | Where | Effect if ignored | How the system handles it |
|---|---|---|---|---|
| 1 | **Exact duplicate row** | INV-01 · 2026-12-02 00:55 (twice, same values) | Counts and sums double that slot | `PRIMARY KEY (device_id, ts_epoch)` + `INSERT OR IGNORE` → stored once; ingest reports `duplicates_skipped=1` |
| 2 | **Missing 30 minutes** (6 rows) | INV-01 · 2026-12-02 13:00–13:25 | Chart draws a fake straight line; power-sum kWh too low | Chart breaks the line and shades the gap; daily table shows `282 / 288` |
| 3 | **Meter kept counting during the gap** | Counter jumps 1.233 kWh at 13:30 (normal step ≈ 0.17) | — | Proves the logger lost rows, not that the inverter stopped. Daily kWh from the counter = 26.116; power-sum = 25.055 (−1.061) |
| 4 | **ERROR + FAULT with `power_w = -1` / `0`** | INV-02 · 2026-12-03 10:00–10:35 (1 ERROR, 7 FAULT) | Looks like a 40-minute outage | Rows kept and flagged (`status_not_ok`, `negative_power`), drawn as red dots |
| 5 | **…but the counter still rose ~0.19 kWh per 5 min** | same 8 rows | Power-sum says 17.530 kWh for the day | Counter says **19.032 kWh**. The panel was producing; the power reading / comms failed. Flagged as `counter_vs_power_mismatch` |
| 6 | **Negative power** (−1 W) | INV-02 · 2026-12-03 10:00 | Breaks sums and charts | Clipped at 0 for the power-sum and the chart; raw value kept in DB |
| 7 | Both devices drop ~45% at the same time | 2026-12-02 11:00–~14:05 (INV-01 3,865→2,115 W, INV-02 2,404→1,263 W), status OK | Could be mistaken for a fault | Not flagged: same moment on both = site-level cause (cloud / curtailment). Worth asking the team |
| 8 | INV-01 peaks ~4.3 kW, INV-02 ~2.6 kW | all days | — | Different inverter sizes, not an error. Voltage 228–236 V on both (normal) |

Things checked and **not** found: counter going down or resetting, power at night, timezone mix, unparseable values.

## Decisions
- **Keep odd rows, flag them, never delete.** A FAULT row is exactly what an operator needs to see.
- **Reject only rows that cannot be read** (bad number, bad timestamp, missing cell) and list them with line numbers.
- **Daily kWh = counter at start of next day − counter at start of this day** (last day: last reading). The counter lives inside the inverter, so it survives lost rows and broken power readings (findings 3 and 5). The power-sum is shown next to it only as a check: when they differ, that day has a data problem.
- **Days are cut in Thai time** (`local_date` stored at ingest). Cutting in UTC would move 00:00–06:59 into the previous day.
