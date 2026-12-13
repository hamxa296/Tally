"""Send one made-up bank alert to Tally during a live demo, the way a forwarded email would arrive.

    python scripts/demo_alert.py --api http://127.0.0.1:8765 --email demo.student@example.com --password <pw> spend
    python scripts/demo_alert.py ... otp        # a one-time code: discarded, nothing stored (REQ-ING-08)
    python scripts/demo_alert.py ... spend      # run it twice: the second copy is a duplicate (REQ-IMP-04)
    python scripts/demo_alert.py ... login      # a login alert: ignored, not a transaction
    python scripts/demo_alert.py ... unknown    # a format Tally does not know: goes to Review, nothing posted (REQ-IMP-05)
    python scripts/demo_alert.py ... income     # money in to Meezan, lands in Pending

It goes through POST /imports/email, which runs the same screening, parser, duplicate check and
posting as the email inbox does (only the forwarding and DKIM checks of the inbox are skipped,
because nothing was forwarded). All names, numbers and IDs are made up.
"""
import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))
NOW = datetime.now(PKT)
FOOT = ("| Do not reply to this email. Responses to this email are not monitored. NayaPay (Private) Limited is "
        "authorised and regulated by the State Bank of Pakistan as an Electronic Money Institution. |")


def nayapay_card(amount: int, merchant: str, txid: str) -> dict:
    when = NOW.replace(hour=13, minute=5).strftime("%d %b %Y, %I:%M %p")
    body = (f"NayaPay Email\n| Your transaction was successful |\n"
            f"| | {merchant} POS Transaction {when} | - Rs. {amount:,} |\n"
            f"| AMOUNT DETAILS |\n| Amount Paid | Rs. {amount:,} |\n| Service Fee (Incl. Tax) | Rs. 0 |\n"
            f"| Total Amount | Rs. {amount:,} |\n| TRANSACTION DETAILS |\n| Transaction ID | {txid} |\n"
            f"| ADDITIONAL INFORMATION |\n| Card | Visa ●●●●7730 |\n| Merchant Category | Eating Places, Restaurants |\n"
            f"| Merchant Details | {merchant} |\n{FOOT}\n")
    return {"sender": "service@nayapay.com", "subject": f"You spent Rs. {amount:,} at {merchant} 💳", "body": body}


ALERTS = {
    "spend": nayapay_card(350, "TUCK SHOP GIKI TOPI PK", f"DEMO{NOW:%Y%m%d}0001"),
    "spend2": nayapay_card(1200, "CAFE JUNCTION TOPI PK", f"DEMO{NOW:%Y%m%d}0002"),
    "otp": {"sender": "service@nayapay.com", "subject": "Your OTP to login without password",
            "body": "Hi Demo! We received a request to generate a One Time PIN (OTP) for logging in without "
                    "password. Please enter the following One Time PIN in the NayaPay app to proceed: 482913 "
                    "This OTP is valid for 5 minutes.\n" + FOOT},
    "login": {"sender": "no-reply@meezanbank.com", "subject": "Login Alert",
              "body": "Dear Customer,\nYou have successfully logged on to Meezan Internet Banking at "
                      f"{NOW:%d-%b-%Y %H:%M}.\n"},
    "unknown": {"sender": "service@nayapay.com", "subject": "You sent Rs. 900 to Demo Friend 💸",
                "body": "NayaPay Email\nNew layout: Demo Friend received Rs. 900 from you. Total Amount shown in the app.\n" + FOOT},
    "income": {"sender": "no-reply@meezanbank.com", "subject": "Credit Transaction Alert",
               "body": "Dear Customer,\nPKR 2,500.00 received to your account xxx4821 with the following details:\n"
                       "Beneficiary Account : A.RAZA AC# RAAST PYMT PK00NAYA00000\nBranch : MEEZAN DIGITAL CENTRE\n"
                       f"Transaction Date : {NOW:%d-%b-%Y}\nTransaction Time : 12:30\n"},
}


def call(base, path, body, token=None):
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path} failed ({e.code}): {e.read().decode()[:300]}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("alert", choices=sorted(ALERTS))
    a = p.parse_args()
    token = call(a.api, "/auth/login", {"email": a.email, "password": a.password})["access_token"]
    r = call(a.api, "/imports/email", ALERTS[a.alert], token)
    print(f"{a.alert}: outcome={r['outcome']}  detail={r.get('detail')}  transaction={r.get('transaction_id')}")


if __name__ == "__main__":
    main()
