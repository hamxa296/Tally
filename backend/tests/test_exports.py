"""Spending exports as CSV (REQ-REP-07)."""
import csv
import io
import zipfile
from datetime import datetime, timedelta, timezone

from app.services import exports, reports
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_labels_reports import _close_sessions, _labels, _spend  # noqa: F401

PKT = timezone(timedelta(hours=5))


def _rows(resp):
    text = resp.content.decode("utf-8")
    assert text.startswith("﻿")  # Excel reads UTF-8 with a BOM
    return list(csv.DictReader(io.StringIO(text[1:])))


def _setup(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    now = datetime.now(PKT).replace(hour=12)
    first = now.replace(day=1)
    prev = (first - timedelta(days=3))
    food = _labels(client, h)["Food"]["id"]
    _spend(client, h, a["id"], everyday["id"], "450", "FOODPANDA PK", first + timedelta(hours=1))
    _spend(client, h, a["id"], everyday["id"], "300", "Careem Rides", first + timedelta(hours=2))
    _spend(client, h, a["id"], None, "120", "=HYPERLINK(\"x\")", first + timedelta(hours=3))   # left unsorted
    _spend(client, h, a["id"], everyday["id"], "1000", "Cafe One", prev, label_id=food)        # last month
    client.post("/transactions", json={"account_id": a["id"], "amount": "5000", "direction": "credit",
                                       "occurred_at": (first + timedelta(hours=4)).isoformat(),
                                       "counterparty": "Dad"}, headers=h)
    return h, first.date(), prev.date()


def test_transactions_csv_has_one_row_per_payment_with_names_not_ids(client):
    h, first, prev = _setup(client)
    r = client.get(f"/exports/transactions?start={first}&end={reports.today()}", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and "tally-transactions-" in r.headers["content-disposition"]
    rows = _rows(r)
    assert [x["payee_or_payer"] for x in rows][:2] == ["FOODPANDA PK", "Careem Rides"]
    fp = rows[0]
    assert fp["amount_pkr"] == "450.00" and fp["signed_amount_pkr"] == "-450.00" and fp["direction"] == "out"
    assert fp["account"] == "Meezan" and fp["pot"] == "Everyday" and fp["label"] == "Food"
    assert fp["kind"] == "spending" and fp["counts_as"] == "spent"
    unsorted = rows[2]
    assert unsorted["kind"] == "unsorted" and unsorted["payee_or_payer"].startswith("'=")   # no formula injection
    assert rows[-1]["direction"] == "in" and rows[-1]["signed_amount_pkr"] == "5000.00"
    assert all(x["date"] >= first.isoformat() for x in rows)      # last month's payment left out


def test_summaries_by_label_pot_and_month(client):
    h, first, prev = _setup(client)
    q = f"start={prev.replace(day=1)}&end={reports.today()}"
    lab = _rows(client.get(f"/exports/by_label?{q}", headers=h))
    this = first.strftime("%Y-%m")
    assert {"month": this, "label": "Food", "spent_pkr": "450.00", "payments": "1"} in lab
    assert {"month": prev.strftime("%Y-%m"), "label": "Food", "spent_pkr": "1000.00", "payments": "1"} in lab
    pot = _rows(client.get(f"/exports/by_pot?{q}", headers=h))
    assert {"month": this, "pot": "Everyday", "spent_pkr": "750.00", "payments": "2"} in pot
    assert {"month": this, "pot": "Not sorted yet", "spent_pkr": "120.00", "payments": "1"} in pot
    mon = {x["month"]: x for x in _rows(client.get(f"/exports/by_month?{q}", headers=h))}
    assert mon[this]["spent_pkr"] == "870.00" and mon[this]["came_in_pkr"] == "5000.00"
    assert mon[this]["saved_pkr"] == "4130.00" and mon[this]["not_sorted_pkr"] == "120.00"


def test_all_is_a_zip_of_the_four(client):
    h, first, prev = _setup(client)
    r = client.get(f"/exports/all?start={first}", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert sorted(names) == ["by_label.csv", "by_month.csv", "by_pot.csv", "transactions.csv"]


def test_bad_requests_and_privacy(client):
    h, first, prev = _setup(client)
    assert client.get("/exports/transactions").status_code == 401
    assert client.get("/exports/secrets", headers=h).status_code == 404
    assert client.get(f"/exports/by_month?start={first}&end={prev}", headers=h).status_code == 400
    assert client.get("/exports/by_month?start=2000-01-01&end=2020-01-01", headers=h).status_code == 400
    other = signup(client, "other@example.com")
    assert _rows(client.get(f"/exports/transactions?start={prev}", headers=other)) == []   # nobody else sees yours


def test_filename():
    from datetime import date
    assert exports.filename("by_label", date(2026, 11, 1), date(2026, 11, 30)) == "tally-by-label-2026-11-01_to_2026-11-30.csv"
    assert exports.filename("all", date(2026, 11, 5), date(2026, 11, 5)) == "tally-all-2026-11-05.zip"
