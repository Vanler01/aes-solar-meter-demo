"""Daily energy and data-quality checks (pure functions over rows from SQLite).

Daily kWh — two methods, shown side by side on purpose:
1. meter  (used as the answer): energy_total_kwh is a cumulative counter, so
       kWh(day) = counter at start of next day - counter at start of this day
   (the last day has no next day, so it uses its own last reading).
   This stays correct when rows are missing or when the power sensor is faulty,
   because the counter keeps counting inside the inverter.
2. power integral (for comparison only): sum(power_w * 5 min).
   This UNDER-counts whenever a 5-minute row is missing or power is reported as 0/-1
   during a fault. The gap between the two numbers is itself a data-quality signal.
"""
from collections import defaultdict

INTERVAL_S = 300                      # readings arrive every 5 minutes
EXPECTED_PER_DAY = 24 * 3600 // INTERVAL_S  # 288
MISMATCH_KWH = 0.05                   # tolerance when comparing Δcounter vs power × 5 min


def daily_energy(rows: list[dict]) -> list[dict]:
    """rows: one device, sorted by ts_epoch. Returns one dict per local (Thai) date."""
    by_day: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_day[r["local_date"]].append(r)
    days = sorted(by_day)
    out = []
    for i, day in enumerate(days):
        rs = by_day[day]
        start = rs[0]["energy_total_kwh"]
        if i + 1 < len(days):
            end = by_day[days[i + 1]][0]["energy_total_kwh"]
        else:
            end = rs[-1]["energy_total_kwh"]
        integral = sum(max(r["power_w"], 0) for r in rs) * INTERVAL_S / 3600 / 1000
        out.append({
            "date": day,
            "kwh": round(end - start, 3),
            "kwh_power_integral": round(integral, 3),
            "readings": len(rs),
            "expected_readings": EXPECTED_PER_DAY,
            "fault_readings": sum(1 for r in rs if r["status"] != "OK"),
            "peak_w": max(r["power_w"] for r in rs),
        })
    return out


def find_anomalies(rows: list[dict]) -> dict:
    """rows: one device, sorted by ts_epoch."""
    gaps, counter_drops, mismatches = [], [], []
    for a, b in zip(rows, rows[1:]):
        step = b["ts_epoch"] - a["ts_epoch"]
        d_kwh = b["energy_total_kwh"] - a["energy_total_kwh"]
        if step > INTERVAL_S:
            gaps.append({
                "after": a["ts"], "before": b["ts"],
                "missing_readings": step // INTERVAL_S - 1,
                "kwh_counted_during_gap": round(d_kwh, 3),
            })
        if d_kwh < 0:
            counter_drops.append({"at": b["ts"], "from": a["energy_total_kwh"], "to": b["energy_total_kwh"]})
        elif step == INTERVAL_S:
            expected = max(b["power_w"], 0) * INTERVAL_S / 3600 / 1000
            if abs(d_kwh - expected) > MISMATCH_KWH:
                mismatches.append({"at": b["ts"], "counter_kwh": round(d_kwh, 3),
                                   "power_kwh": round(expected, 3), "status": b["status"]})
    return {
        "gaps": gaps,
        "status_not_ok": [{"at": r["ts"], "status": r["status"], "power_w": r["power_w"]}
                          for r in rows if r["status"] != "OK"],
        "negative_power": [{"at": r["ts"], "power_w": r["power_w"]} for r in rows if r["power_w"] < 0],
        "counter_drops": counter_drops,
        "counter_vs_power_mismatch": mismatches,
    }


DAILY_SQL = """
WITH d AS (
    SELECT local_date,
           COUNT(*)                                        AS readings,
           SUM(CASE WHEN status <> 'OK' THEN 1 ELSE 0 END) AS fault_readings,
           MAX(power_w)                                    AS peak_w,
           SUM(MAX(power_w, 0)) * ? / 3600.0 / 1000        AS kwh_power_integral,
           MIN(ts_epoch) AS first_ep, MAX(ts_epoch) AS last_ep
    FROM readings WHERE device_id = ?
    GROUP BY local_date
)
SELECT d.*,
       (SELECT energy_total_kwh FROM readings r WHERE r.device_id = ? AND r.ts_epoch = d.first_ep) AS start_kwh,
       (SELECT energy_total_kwh FROM readings r WHERE r.device_id = ? AND r.ts_epoch = d.last_ep)  AS last_kwh
FROM d ORDER BY local_date
"""


def daily_energy_sql(conn, device_id: str) -> list[dict]:
    """Same result as daily_energy(), but SQLite does the grouping (one row per day comes back
    instead of 288). On a 1-year file this is the difference measured in docs/benchmark.md."""
    days = [dict(r) for r in conn.execute(DAILY_SQL, (INTERVAL_S, device_id, device_id, device_id))]
    out = []
    for i, d in enumerate(days):
        end = days[i + 1]["start_kwh"] if i + 1 < len(days) else d["last_kwh"]
        out.append({
            "date": d["local_date"],
            "kwh": round(end - d["start_kwh"], 3),
            "kwh_power_integral": round(d["kwh_power_integral"], 3),
            "readings": d["readings"],
            "expected_readings": EXPECTED_PER_DAY,
            "fault_readings": d["fault_readings"],
            "peak_w": d["peak_w"],
        })
    return out
