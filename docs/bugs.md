# Bug ledger

Append only. Each fixed bug has a test that fails without the fix (checked by planting the bug back: "mutation check").

| ID | Status | Found | Symptom | Root cause | Fix | Guard (test) |
|---|---|---|---|---|---|---|
| B1 | fixed | 2026-12-12, load probe (400 requests, 50 parallel) | 1 × HTTP 500 + 1 wrong 404 out of 400; log: `sqlite3.InterfaceError: bad parameter or other API misuse` | One SQLite connection shared by FastAPI's thread pool (`check_same_thread=False` only hides the check) | Per-thread connection (`get_conn()`) + endpoints made `async def` | `test_parallel_requests_do_not_crash` — mutation check: putting the shared connection back → test fails |
| B2 | fixed | 2026-12-12, test run | Running the tests created `data/meter.db` in the project | DB path read from env at **import** time, before the test set it | `db.default_db()` reads the env at call time | Covered by the client fixture; `data/*.db` also in `.gitignore` |
| B3 | fixed (gap in tests) | 2026-12-12, mutation check | Changing daily kWh to "last reading of the day" did **not** fail any test | Sample nights are 0 W, so both formulas agree on this data | Added a synthetic boundary case | `test_daily_boundary_uses_next_day_start` — mutation check: fails with the shortcut |

## Probes that passed (no bug)
SQL injection in `device_id` (→ 404, parameters are bound), Thai text, 5,000-character `from`, `Z` and `+00:00` offsets (converted correctly to Thai time), empty `from`, `to` before `from`, > 31 days, unknown device, HTML in `device_id` (returned as JSON text, page never renders it), CSV with BOM + CRLF, bad numbers, bad timestamps, missing cells, wrong header.
