"""Random sequences of everyday actions (sort, re-sort, split, loan, transfer, undo, discard) keep the books
straight: accounts always equal pots, a refused action changes nothing, and every loan-sorted payment
is on the Loans page. Audit, 19 Dec 2026: features were added one by one, so this checks them together."""
import random
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AccountKind, Direction, Intent, Loan, LoanPayment, Transaction, TxnStatus
from app.services import ledger, loans, moves, splits
from app.services.ledger import InvalidOperation, NotFound

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
REFUSED = (InvalidOperation, NotFound, ledger.TransferNeedsOtherSide)


def snapshot(db, uid):
    b = ledger.balances(db, uid)
    rows = db.execute(select(Transaction.id, Transaction.status, Transaction.intent, Transaction.pot_id,
                             Transaction.related_txn_id).where(Transaction.user_id == uid)).all()
    nloans = len(db.scalars(select(Loan.id).where(Loan.user_id == uid)).all())
    return b.accounts, b.pots, sorted(map(tuple, rows)), nloans


def check(db, uid):
    ledger.check_invariant(db, uid)
    linked = set(db.scalars(select(Loan.transaction_id).where(Loan.user_id == uid)))
    linked |= set(db.scalars(select(LoanPayment.transaction_id).join(Loan).where(Loan.user_id == uid)))
    linked |= set(db.scalars(select(LoanPayment.settlement_txn_id).join(Loan).where(Loan.user_id == uid)))
    for t in db.scalars(select(Transaction).where(Transaction.user_id == uid)):
        if t.status == TxnStatus.pending:
            assert t.id not in linked, f"txn {t.id} is in Review but still on a loan"
        if t.status == TxnStatus.assigned and t.intent in (Intent.loan_given, Intent.loan_repayment):
            assert t.id in linked, f"txn {t.id} is sorted as a loan but not on the Loans page"


@pytest.mark.parametrize("seed", range(40))
def test_random_days_keep_the_books_straight(db, user, seed):
    rnd = random.Random(seed)
    uid = user.id
    accts = [ledger.create_account(db, uid, n, AccountKind.bank, 0) for n in ("Meezan", "NayaPay")]
    homes = [accts[0].id, accts[1].id, None] if seed % 2 else [None, None, None]   # odd seeds: pots live in accounts
    pots = [ledger.create_pot(db, uid, n, account_id=h) for n, h in zip(("Food", "Mess", "Savings"), homes)]
    unalloc = ledger.system_pot(db, uid, ledger.PotKind.unallocated)
    pot_ids = [p.id for p in pots] + [unalloc.id]
    txns: list[int] = []
    when = T0

    def pick():
        return rnd.choice(txns) if txns else None

    for step in range(120):
        when += timedelta(minutes=rnd.randint(1, 90))
        op = rnd.choice(["record", "record", "assign", "assign", "reassign", "unassign", "split",
                         "lend", "repay", "transfer", "link", "discard", "restore", "move",
                         "del_loan", "del_payment", "settle_offline", "settle_up", "adopt", "hide_old", "move_done", "set_pots"])
        before = snapshot(db, uid)
        try:
            if op == "record":
                d = rnd.choice([Direction.credit, Direction.credit, Direction.debit])
                t, _ = ledger.record_transaction(db, uid, rnd.choice(accts).id, rnd.choice([500, 1000, 2500, 4000]) * 100,
                                                 d, when, counterparty=rnd.choice(["Ali", "Mart", "Me", "Sara"]))
                txns.append(t.id)
            elif op == "assign" and (i := pick()):
                t = db.get(Transaction, i)
                intent = Intent.income if t.direction == Direction.credit else rnd.choice([Intent.purchase, Intent.other])
                ledger.assign_transaction(db, uid, i, intent, rnd.choice(pot_ids))
            elif op == "reassign" and (i := pick()):
                t = db.get(Transaction, i)
                intent = Intent.income if t.direction == Direction.credit else Intent.purchase
                ledger.reassign_transaction(db, uid, i, intent, rnd.choice(pot_ids))
            elif op == "unassign" and (i := pick()):
                t = db.get(Transaction, i)
                ledger.check_unsort_cover(db, uid, t)
                ledger.unassign_transaction(db, uid, i)
            elif op == "split" and (i := pick()):
                t = db.get(Transaction, i)
                a = t.amount // 2
                intent = Intent.income if t.direction == Direction.credit else Intent.purchase
                splits.split_transaction(db, uid, i, [splits.Part(amount=a, intent=intent, pot_id=rnd.choice(pot_ids)),
                                                      splits.Part(amount=t.amount - a, intent=intent, pot_id=rnd.choice(pot_ids))])
            elif op == "lend" and (i := pick()):
                t = db.get(Transaction, i)
                act = loans.LoanAction.lend if t.direction == Direction.debit else loans.LoanAction.borrow
                loans.sort_as_loan(db, uid, i, action=act, pot_id=rnd.choice(pot_ids), person=rnd.choice(["Ali", "Sara"]))
            elif op == "repay" and (i := pick()):
                t = db.get(Transaction, i)
                want = "borrowed" if t.direction == Direction.debit else "lent"
                open_ = [x for x in db.scalars(select(Loan).where(Loan.user_id == uid)) if x.direction.value == want]
                if open_:
                    loans.sort_as_loan(db, uid, i, action=loans.LoanAction.repay, pot_id=rnd.choice(pot_ids),
                                       loan_id=rnd.choice(open_).id, keep_extra=rnd.random() < .5)
            elif op == "transfer" and (i := pick()):
                t = db.get(Transaction, i)
                other = accts[1] if t.account_id == accts[0].id else accts[0]
                ledger.complete_transfer(db, uid, i, other.id if rnd.random() < .7 else None)
            elif op == "link" and len(txns) >= 2:
                a, b = rnd.sample(txns, 2)
                ledger.link_as_transfer(db, uid, a, b)
            elif op == "discard" and (i := pick()):
                ledger.discard_transaction(db, uid, i)
            elif op == "restore" and (i := pick()):
                ledger.restore_transaction(db, uid, i)
            elif op == "del_loan" and (ls := db.scalars(select(Loan).where(Loan.user_id == uid)).all()):
                loans.delete_loan(db, uid, rnd.choice(ls).id)
            elif op == "del_payment" and (ps := db.scalars(select(LoanPayment).join(Loan).where(Loan.user_id == uid)).all()):
                p = rnd.choice(ps)
                loans.delete_payment(db, uid, p.loan_id, p.id)
            elif op == "settle_offline" and (ls := db.scalars(select(Loan).where(Loan.user_id == uid, Loan.person_id.is_not(None))).all()):
                loans.settle_offline(db, uid, rnd.choice(ls).person_id)
            elif op == "settle_up" and (i := pick()) and \
                    (ps := db.scalars(select(Loan.person_id).where(Loan.user_id == uid, Loan.person_id.is_not(None))).all()):
                loans.sort_as_loan(db, uid, i, action=loans.LoanAction.settle, pot_id=rnd.choice(pot_ids),
                                   person_id=rnd.choice(ps))
            elif op == "adopt":
                loans.adopt_sorted_loans(db, uid, person=rnd.choice(["Ali", None]))
            elif op == "hide_old":
                loans.hide_old_loans(db, uid)
            elif op == "move_done" and (ms := moves.open_moves(db, uid)):
                moves.mark_done(db, uid, rnd.choice(ms).id)
            elif op == "set_pots":
                ledger.set_pot_balances(db, uid, {rnd.choice(pot_ids[:3]): rnd.choice([0, 1000, 5000]) * 100},
                                        confirm_protected=True)
            elif op == "move":
                a, b = rnd.sample(pot_ids, 2)
                ledger.reallocate(db, uid, a, b, rnd.choice([500, 1500]) * 100)
        except REFUSED:
            db.rollback()
            assert snapshot(db, uid) == before, f"seed {seed} step {step}: refused {op} still changed something"
        check(db, uid)
