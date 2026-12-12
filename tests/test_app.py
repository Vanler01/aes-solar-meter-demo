"""Tests run against a temporary database built from the real sample CSV."""
import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "sample_meter_data.csv"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AES_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("AES_CSV", str(CSV))
    monkeypatch.setenv("AES_AUTO_INGEST", "1")
    import app.db, app.main
    importlib.reload(app.db)
    importlib.reload(app.main)
    return TestClient(app.main.app)


# ---------- ingest ----------
def test_ingest_counts_and_idempotent(tmp_path):
    from app import db, ingest
    conn = db.connect(tmp_path / "a.db")
    r = ingest.ingest_csv(CSV, conn)
    assert (r.rows_read, r.inserted, r.duplicates, len(r.rejected)) == (1723, 1722, 1, 0)
    again = ingest.ingest_csv(CSV, conn)          # running twice must not add rows
    assert (again.inserted, again.duplicates) == (0, 1723)
    assert conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 1722


def test_ingest_rejects_bad_rows_and_keeps_flags(tmp_path):
    from app import db, ingest
    bad = tmp_path / "bad.csv"
    bad.write_text(
        "﻿timestamp,device_id,power_w,energy_total_kwh,voltage_v,status\r\n"  # BOM + CRLF
        "2026-12-01T10:00:00+07:00,INV-09,-5,10,230,error\r\n"     # kept, flagged
        "2026-12-01T10:05:00+07:00,INV-09,abc,10,230,OK\r\n"       # not a number
        "not-a-date,INV-09,1,10,230,OK\r\n"                         # bad timestamp
        "2026-12-01T10:15:00+07:00,INV-09,,10,230,OK\r\n"          # missing value
        "2026-12-01T10:20:00,INV-09,7,10.1,230,OK\r\n",            # no offset -> Thai time
        encoding="utf-8",
    )
    conn = db.connect(tmp_path / "b.db")
    r = ingest.ingest_csv(bad, conn)
    assert r.inserted == 2 and [ln for ln, _ in r.rejected] == [3, 4, 5]
    row = dict(conn.execute("SELECT * FROM readings WHERE power_w < 0").fetchone())
    assert row["status"] == "ERROR" and row["flags"] == "negative_power,status_not_ok"
    naive = dict(conn.execute("SELECT * FROM readings WHERE power_w = 7").fetchone())
    assert naive["ts"].endswith("+07:00")


def test_ingest_rejects_wrong_header(tmp_path):
    from app import db, ingest
    f = tmp_path / "h.csv"
    f.write_text("time,device,power\n1,2,3\n")
    with pytest.raises(ValueError):
        ingest.ingest_csv(f, db.connect(tmp_path / "c.db"))


def test_day_is_cut_in_thai_time(tmp_path):
    """00:30 +07:00 on 2 Dec is still 1 Dec in UTC — it must count as 2 Dec."""
    from app.ingest import parse_row
    rec = parse_row({"timestamp": "2026-12-02T00:30:00+07:00", "device_id": "X", "power_w": "0",
                     "energy_total_kwh": "1", "voltage_v": "230", "status": "OK"})
    assert rec["local_date"] == "2026-12-02"


# ---------- API ----------
def test_devices(client):
    d = client.get("/api/devices").json()
    assert [x["device_id"] for x in d] == ["INV-01", "INV-02"]
    assert [x["readings"] for x in d] == [858, 864]


def test_readings_range(client):
    r = client.get("/api/readings", params={"device_id": "INV-01", "from": "2026-12-02T12:00", "to": "2026-12-02T14:00"})
    body = r.json()
    assert r.status_code == 200
    # 25 slots from 12:00 to 14:00 inclusive, minus 6 missing (13:00-13:25)
    assert body["count"] == 19
    assert body["readings"][0]["ts"] == "2026-12-02T12:00:00+07:00"


def test_readings_bare_date_means_whole_day(client):
    r = client.get("/api/readings", params={"device_id": "INV-02", "from": "2026-12-01", "to": "2026-12-01"})
    assert r.json()["count"] == 288


@pytest.mark.parametrize("params,code", [
    ({"device_id": "INV-01", "from": "yesterday", "to": "2026-12-02"}, 422),
    ({"device_id": "INV-01", "from": "2026-12-03", "to": "2026-12-01"}, 422),
    ({"device_id": "INV-01", "from": "2026-01-01", "to": "2026-12-31"}, 422),
    ({"device_id": "NOPE", "from": "2026-12-01", "to": "2026-12-02"}, 404),
    ({"device_id": "INV-01"}, 422),
])
def test_readings_validation(client, params, code):
    assert client.get("/api/readings", params=params).status_code == code


def test_daily_energy_uses_meter_counter(client):
    days = {d["date"]: d for d in client.get("/api/energy/daily", params={"device_id": "INV-01"}).json()["days"]}
    assert days["2026-12-01"]["kwh"] == 31.484
    assert days["2026-12-02"]["kwh"] == 26.116            # meter is right ...
    assert days["2026-12-02"]["kwh_power_integral"] == 25.055  # ... integral misses the 30-min gap
    assert days["2026-12-02"]["readings"] == 282           # 288 - 6 missing
    days2 = {d["date"]: d for d in client.get("/api/energy/daily", params={"device_id": "INV-02"}).json()["days"]}
    assert days2["2026-12-03"]["kwh"] == 19.032
    assert days2["2026-12-03"]["fault_readings"] == 8


def test_anomalies(client):
    a1 = client.get("/api/anomalies", params={"device_id": "INV-01"}).json()
    assert len(a1["gaps"]) == 1 and a1["gaps"][0]["missing_readings"] == 6
    a2 = client.get("/api/anomalies", params={"device_id": "INV-02"}).json()
    assert len(a2["status_not_ok"]) == 8 and len(a2["negative_power"]) == 1
    assert len(a2["counter_vs_power_mismatch"]) == 8 and a2["counter_drops"] == []


def test_page_and_health(client):
    assert client.get("/health").json()["readings"] == 1722
    assert "<canvas" in client.get("/").text


def test_sql_daily_matches_python_reference(client):
    """The fast SQL version must give exactly the same numbers as the simple Python version."""
    import app.main as m
    from app import analysis
    for dev in ("INV-01", "INV-02"):
        assert analysis.daily_energy_sql(m.get_conn(), dev) == analysis.daily_energy(m._rows(dev))


def test_parallel_requests_do_not_crash(client):
    """B1 regression: one shared connection crashed with InterfaceError under parallel load."""
    from concurrent.futures import ThreadPoolExecutor
    import app.main as m
    from app import analysis

    def work(i):
        dev = ("INV-01", "INV-02")[i % 2]
        return len(analysis.daily_energy_sql(m.get_conn(), dev)) + len(m._rows(dev))

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(work, range(80)))
    assert set(results) == {3 + 858, 3 + 864}


def test_daily_boundary_uses_next_day_start():
    """Energy made between 23:55 and 00:00 belongs to the old day. Night is 0 W in the sample,
    so only a synthetic case can catch a 'last reading of the day' shortcut (mutation test found this)."""
    from app.analysis import daily_energy
    rows = [
        {"local_date": "2026-01-01", "ts": "a", "ts_epoch": 0, "energy_total_kwh": 10.0, "power_w": 0, "status": "OK"},
        {"local_date": "2026-01-01", "ts": "b", "ts_epoch": 300, "energy_total_kwh": 11.0, "power_w": 0, "status": "OK"},
        {"local_date": "2026-01-02", "ts": "c", "ts_epoch": 600, "energy_total_kwh": 11.5, "power_w": 0, "status": "OK"},
    ]
    assert [d["kwh"] for d in daily_energy(rows)] == [1.5, 0.0]
