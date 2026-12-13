"""Fill a demo account with made-up data, through the public API only.

Used for the CS325 presentation, so no real account or real money appears in class.
Everything goes through the same endpoints the app uses, so every validation, the ledger
invariant and the per-user isolation apply exactly as for a real user. It touches nothing but
the one account whose email and password you give it.

    python scripts/seed_demo.py --api http://127.0.0.1:8765 --email demo.student@example.com --password <pick-one>
    python scripts/seed_demo.py --api https://tally-api-xi.vercel.app --email <demo email> --password <pick-one>

The account is registered if it does not exist yet. Run it only on a fresh, empty account:
it refuses to seed an account that already has accounts in it. Standard library only.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))
FULL_NAME = "Demo Student"   # banks show this name on own transfers, so pairing works


class Api:
    def __init__(self, base: str):
        self.base, self.token = base.rstrip("/"), None

    def call(self, method: str, path: str, body=None, ok=(200, 201, 204)):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code in ok:
                return None
            raise SystemExit(f"{method} {path} failed ({e.code}): {e.read().decode()[:400]}")


def at(day: date, hh: int, mm: int) -> str:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=PKT).isoformat()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--api", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    a = p.parse_args()
    api = Api(a.api)

    # ---------------------------------------------------------------- sign in (register if new)
    try:
        api.token = api.call("POST", "/auth/register", {"email": a.email, "password": a.password,
                                                       "full_name": FULL_NAME})["access_token"]
        print("Registered", a.email)
    except SystemExit as e:
        if "(409)" not in str(e):
            raise
        api.token = api.call("POST", "/auth/login", {"email": a.email, "password": a.password})["access_token"]
        print("Signed in", a.email)
    if api.call("GET", "/accounts"):
        sys.exit("This account already has accounts in it. Seed a fresh account instead.")

    today = datetime.now(PKT).date()
    start = today - timedelta(days=28)
    d = lambda n: start + timedelta(days=n)  # noqa: E731

    # ---------------------------------------------------------------- accounts (UC-03)
    def account(name, kind, opening, institution=None, identifier=None):
        return api.call("POST", "/accounts", {"name": name, "kind": kind, "opening_balance": opening,
                                             "institution": institution, "identifier": identifier,
                                             "as_of": at(start - timedelta(days=1), 9, 0)})["id"]
    meezan = account("Meezan Bank", "bank", "85000", "meezan", "4821")
    nayapay = account("NayaPay", "wallet", "14000", "nayapay", "7730")
    cash = account("Cash", "cash", "3500")

    # ---------------------------------------------------------------- pots (UC-04) and moving money into them (UC-10)
    pots = {p["kind"]: p["id"] for p in api.call("GET", "/pots") if p["kind"] != "user"}
    unalloc = pots["unallocated"]

    def pot(name, home, amount, protected=False):
        pid = api.call("POST", "/pots", {"name": name, "account_id": home, "protected": protected})["id"]
        api.call("POST", "/reallocations", {"from_pot": unalloc, "to_pot": pid, "amount": amount})
        return pid
    mess = pot("Mess", meezan, "26000", protected=True)
    fee = pot("Semester fee", meezan, "40000", protected=True)
    books = pot("Books & printing", meezan, "4000")
    clothes = pot("Clothing", meezan, "8000")
    food = pot("Food & chai", nayapay, "7000")
    transport = pot("Transport", nayapay, "4500")
    pocket = pot("Pocket cash", cash, "3500")
    # Left over on purpose: shows "Not in a pot yet" on the Pots page.

    labels = {l["name"].lower(): l["id"] for l in api.call("GET", "/labels")}

    def label(name):
        key = name.lower()
        if key not in labels:
            labels[key] = api.call("POST", "/labels", {"name": name})["id"]
        return labels[key]

    # ---------------------------------------------------------------- history: typed-in payments, sorted
    def spend(acc, amount, who, when, pot_id, lbl=None, intent="purchase", direction="debit"):
        body = {"account_id": acc, "amount": amount, "direction": direction, "occurred_at": when,
                "counterparty": who, "operation_id": uuid.uuid4().hex}
        if lbl:
            body["label_id"] = label(lbl)
        txn = api.call("POST", "/transactions", body)["transaction"]
        if pot_id:
            api.call("POST", f"/transactions/{txn['id']}/assign", {"intent": intent, "pot_id": pot_id,
                                                                 "operation_id": uuid.uuid4().hex})
        return txn["id"]

    history = [
        (nayapay, "180", "Tuck Shop", 0, 10, 40, food, "Food"),
        (nayapay, "650", "Careem", 1, 18, 5, transport, "Transport"),
        (cash, "120", "Raju Chai Dhaba", 1, 21, 30, pocket, "Food"),
        (nayapay, "1450", "Foodpanda", 3, 22, 10, food, "Food"),
        (meezan, "900", "Saeed Book Bank", 4, 13, 0, books, "Books"),
        (nayapay, "220", "Tuck Shop", 5, 11, 15, food, "Food"),
        (nayapay, "480", "InDrive", 6, 9, 40, transport, "Transport"),
        (cash, "300", "Photostat Corner", 7, 15, 20, pocket, "Books"),
        (meezan, "3200", "Daraz", 8, 20, 45, clothes, "Shopping"),
        (nayapay, "160", "Tuck Shop", 9, 10, 55, food, "Food"),
        (nayapay, "1250", "Foodpanda", 11, 23, 0, food, "Food"),
        (nayapay, "700", "Careem", 12, 17, 30, transport, "Transport"),
        (cash, "150", "Raju Chai Dhaba", 13, 21, 10, pocket, "Food"),
        (nayapay, "240", "Tuck Shop", 15, 11, 5, food, "Food"),
        (meezan, "650", "Photostat Corner", 16, 14, 30, books, "Books"),
        (nayapay, "520", "InDrive", 18, 8, 50, transport, "Transport"),
        (nayapay, "200", "Tuck Shop", 19, 10, 20, food, "Food"),
        (nayapay, "1600", "Foodpanda", 21, 22, 40, food, "Food"),
        (cash, "250", "Raju Chai Dhaba", 22, 20, 0, pocket, "Food"),
        (nayapay, "180", "Tuck Shop", 24, 11, 0, food, "Food"),
        (nayapay, "610", "Careem", 25, 18, 20, transport, "Transport"),
    ]
    for acc, amt, who, day, hh, mm, pot_id, lbl in history:
        spend(acc, amt, who, at(d(day), hh, mm), pot_id, lbl)

    # Monthly allowance arrives in Meezan and is sorted as income (into Unallocated, then shared out)
    spend(meezan, "30000", "Allowance from home", at(d(14), 12, 0), unalloc, intent="income", direction="credit")
    api.call("POST", "/reallocations", {"from_pot": unalloc, "to_pot": food, "amount": "3000"})
    api.call("POST", "/reallocations", {"from_pot": unalloc, "to_pot": transport, "amount": "2000"})

    # ---------------------------------------------------------------- an own transfer, from two bank alerts
    # Meezan sends 5,000 to the user's own NayaPay; NayaPay says it arrived. Tally pairs the two legs (UC-06 8a).
    tday = d(17)
    meezan_out = (
        "Dear Customer,\n"
        "PKR 5,000.00 sent from your account xxx4821 with the following details:\n"
        "Beneficiary Account Title: : DEMO STUDENT\n"
        "Branch : MEEZAN DIGITAL CENTRE\n"
        f"Transaction Date : {tday.strftime('%d-%b-%Y')}\n"
        "Transaction Time : 16:02\n")
    nayapay_in = (
        "NayaPay Email\n| Cha-Ching! |\n"
        f"| | Demo Student Meezan-4821 {tday.strftime('%d %b %Y')}, 04:02 PM | Rs. 5,000 |\n"
        "| AMOUNT DETAILS |\n| Amount Received | Rs. 5,000 |\n| Service Fee (Incl. Tax) | Rs. 0 |\n"
        "| Total Amount | Rs. 5,000 |\n| TRANSACTION DETAILS |\n"
        f"| Transaction ID | DEMOMEZNPK{tday.strftime('%Y%m%d')}0001 |\n"
        "| ADDITIONAL INFORMATION |\n| Source Acc. Title | Demo Student |\n| Source Bank | Meezan Bank |\n"
        "| Raast ID / IBAN | ●●●●4821 |\n| Destination Acc. Title | Demo Student |\n| Channel | Raast |\n")
    r1 = api.call("POST", "/imports/email", {"sender": "no-reply@meezanbank.com",
                                             "subject": "Debit Transaction Alert", "body": meezan_out})
    r2 = api.call("POST", "/imports/email", {"sender": "service@nayapay.com",
                                             "subject": "You got Rs. 5,000 from Demo Student 🎉", "body": nayapay_in})
    print("Own transfer alerts:", r1["outcome"], "/", r2["outcome"], "paired" if (r2.get("paired_with") or r1.get("paired_with")) else "")

    # ---------------------------------------------------------------- rules (UC-08 1a)
    api.call("POST", "/rules", {"counterparty_text": "Raju Chai Dhaba", "intent": "purchase", "pot_id": pocket})

    # ---------------------------------------------------------------- bills, limits (feature 4.8)
    month_end = date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)
    api.call("POST", "/commitments", {"name": "Mess bill", "amount": "24000", "pot_id": mess,
                                      "due_date": (today + timedelta(days=6)).isoformat(), "repeat": "month"})
    api.call("POST", "/commitments", {"name": "Semester fee", "amount": "38500", "pot_id": fee,
                                      "due_date": (today + timedelta(days=34)).isoformat()})
    api.call("POST", "/commitments", {"name": "Mobile package", "amount": "1200",
                                      "due_date": month_end.isoformat(), "repeat": "month"})
    api.call("PUT", "/limits", {"period": "week", "amount": "2500", "pot_id": food})
    api.call("PUT", "/limits", {"period": "day", "amount": "1500"})

    # ---------------------------------------------------------------- loans (UC-15)
    api.call("POST", "/loans", {"direction": "lent", "person": "Ahmed Raza", "amount": "2000",
                                "started_at": at(d(10), 19, 0), "note": "Lent for his ticket home",
                                "due_at": at(today + timedelta(days=10), 12, 0)})
    lent2 = api.call("POST", "/loans", {"direction": "lent", "person": "Bilal Khan", "amount": "1500",
                                        "started_at": at(d(5), 13, 0), "note": "Lunch money"})
    api.call("POST", f"/loans/{lent2['id']}/payments",
             {"amount": "500", "paid_at": at(d(20), 18, 0)})
    api.call("POST", "/loans", {"direction": "borrowed", "person": "Usman Tariq", "amount": "1000",
                                "started_at": at(d(23), 21, 0), "note": "Borrowed at the canteen"})

    # ---------------------------------------------------------------- left in Review for the live demo (UC-07, UC-08)
    spend(nayapay, "210", "Tuck Shop", at(today - timedelta(days=1), 11, 10), None, None)   # history says Food & chai
    spend(nayapay, "1800", "Ali Hassan", at(today - timedelta(days=1), 20, 15), None, None)  # dinner, part his share
    spend(nayapay, "590", "Careem", at(today, 8, 45), None, None)                             # history says Transport

    # Payday on the 1st shows the daily safe-to-spend figure; AI help on so Ask Tally can be shown
    # (it only answers where the server has a Groq key, as on the live app).
    api.call("PATCH", "/auth/me", {"income_day": 1, "llm_opt_in": True})

    s = api.call("GET", "/summary")
    print(f"Done. Combined PKR {s['combined_balance']}, protected {s['reserved']}, free {s['available']}, "
          f"waiting in Review {s['review_items']}")


if __name__ == "__main__":
    main()
