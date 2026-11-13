"""Evaluate suggestion providers on one user's real, confirmed transactions (REQ-SUG-07).

    TALLY_DATABASE_URL=<db> python -m scripts.evaluate_suggestions you@example.com [--test-share 0.3]

Prints metrics only. It never prints or saves transactions, so the output is safe to paste into the
evaluation report. Run it on your own account after labelling at least 150 transactions.
"""
import argparse
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Pot, User
from app.services.evaluate import evaluate
from app.services.suggest import Combined, NaiveBayes, PayeeBaseline, history_for

PROVIDERS = [PayeeBaseline(), NaiveBayes(), Combined()]  # add the LLM adapter here once chosen (TBD-2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("email")
    ap.add_argument("--test-share", type=float, default=0.3)
    a = ap.parse_args()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == a.email.lower()))
        if user is None:
            print("No such user", file=sys.stderr)
            return 1
        labelled = history_for(db, user.id, limit=100_000)
        pots = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user.id))}
        print(f"{len(labelled)} confirmed transactions; chronological split, last {a.test_share:.0%} used for testing")
        if len(labelled) < 150:
            print("Warning: the SRS asks for at least 150 labelled records (REQ-SUG-07).")
        for p in PROVIDERS:
            print(evaluate(labelled, pots, p, a.test_share).row())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
