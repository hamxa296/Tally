"""Commitments and spending limits (SRS 4.8)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import Commitment, User
from app.money import to_paisa, to_pkr
from app.schemas import LoanOut, CommitmentIn, CommitmentOut, CommitmentPatch, LimitIn, LimitOut, SpottedBillOut, SpottedDismissIn
from app.services import bills, budget, ledger, loans

router = APIRouter(tags=["budget"])


def limit_out(x: budget.LimitStatus) -> LimitOut:
    return LimitOut(id=x.id, pot_id=x.pot_id, label_id=x.label_id, period=x.period, limit=to_pkr(x.limit), spent=to_pkr(x.spent),
                    ratio=round(x.ratio, 4), level=x.level)


def commitment_out(c: Commitment) -> CommitmentOut:
    return CommitmentOut(id=c.id, name=c.name, amount=to_pkr(c.amount), due_date=c.due_date, pot_id=c.pot_id, done=c.done,
                         repeat=c.repeat)


@router.get("/limits", response_model=list[LimitOut])
def list_limits(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every limit with this period's spending and a warning level: warn at 80%, over at 100% (REQ-PRT-05)."""
    return [limit_out(x) for x in budget.limit_statuses(db, user.id)]


@router.put("/limits", response_model=LimitOut)
def set_limit(body: LimitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create or change the daily, weekly or monthly limit for one pot, one label (REQ-PRT-06), or overall."""
    lim = budget.set_limit(db, user.id, body.period, to_paisa(body.amount), body.pot_id, body.label_id)
    return next(limit_out(x) for x in budget.limit_statuses(db, user.id) if x.id == lim.id)


@router.delete("/limits/{limit_id}", status_code=204)
def delete_limit(limit_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    budget.delete_limit(db, user.id, limit_id)
    return Response(status_code=204)


@router.get("/commitments", response_model=list[CommitmentOut])
def list_commitments(include_done: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Commitment).where(Commitment.user_id == user.id)
    if not include_done:
        q = q.where(Commitment.done.is_(False))
    return [commitment_out(c) for c in db.scalars(q.order_by(Commitment.due_date))]


@router.post("/commitments", response_model=CommitmentOut, status_code=201)
def add_commitment(body: CommitmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = budget.add_commitment(db, user.id, body.name, to_paisa(body.amount), body.due_date, body.pot_id)
    if body.repeat:
        with ledger.atomic(db):
            c.repeat = body.repeat
    return commitment_out(c)


@router.patch("/commitments/{cid}", response_model=CommitmentOut)
def update_commitment(cid: int, body: CommitmentPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = budget.owned_commitment(db, user.id, cid)
    data = body.model_dump(exclude_unset=True)
    if "pot_id" in data:
        budget._check_pot(db, user.id, data["pot_id"])
    was_done = c.done
    with ledger.atomic(db):
        for k, v in data.items():
            if v is None and k in ("name", "amount", "due_date", "done"):
                continue
            if k == "amount":
                v = to_paisa(v)
                if v <= 0:
                    raise ledger.InvalidOperation("Amount must be more than zero")
            setattr(c, k, v)
        if c.done and not was_done:
            bills.paid(db, c)   # REQ-PRT-07: a repeating bill gets its next one
    return commitment_out(c)


@router.get("/commitments/spotted", response_model=list[SpottedBillOut])
def spotted_bills(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Payees that look like monthly bills not added yet (REQ-RCP-01)."""
    return [SpottedBillOut(key=x.key, name=x.name, amount=to_pkr(x.amount), months=x.months,
                           last_paid=x.last_paid, next_due=x.next_due, pot_id=x.pot_id) for x in bills.spot(db, user.id)]


@router.post("/commitments/spotted/dismiss", status_code=204)
def dismiss_spotted(body: SpottedDismissIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Not a bill: stop offering it."""
    bills.dismiss(db, user.id, body.key)
    return Response(status_code=204)


@router.delete("/commitments/{cid}", status_code=204)
def delete_commitment(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = budget.owned_commitment(db, user.id, cid)
    with ledger.atomic(db):
        db.delete(c)
    return Response(status_code=204)


@router.get("/loans/from-transactions", response_model=list[LoanOut], tags=["loans"])
def list_loans(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What each person owes you, from transactions you sorted as Loan given / Loan repaid (SRS 4.12)."""
    return [LoanOut(name=b.name, counterparty_id=b.counterparty_id, lent=to_pkr(b.lent), repaid=to_pkr(b.repaid),
                    outstanding=to_pkr(b.outstanding), last_at=b.last_at, transaction_ids=b.transaction_ids)
            for b in loans.balances(db, user.id)]
