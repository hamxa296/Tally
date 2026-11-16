"""Registered loans: what you borrowed and lent, and repayments (REQ-LON-04..08)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import LoanDirection, Person, User
from app.money import to_paisa, to_pkr
from app.schemas import AdoptLoansOut, LoanIn, LoanPatchIn, LoanPaymentIn, LoanPaymentOut, LoanSummaryOut, PersonMerge, PersonOut, PersonPatch, RegisteredLoanOut
from app.services import loans

router = APIRouter(prefix="/loans", tags=["loans"])


def _utc(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def loan_out(v: loans.LoanView) -> RegisteredLoanOut:
    x = v.loan
    return RegisteredLoanOut(
        id=x.id, direction=x.direction, person=x.person, person_id=x.person_id, counterparty_id=x.counterparty_id,
        amount=to_pkr(x.principal), paid=to_pkr(v.paid), outstanding=to_pkr(max(v.outstanding, 0)),
        settled=v.settled, started_at=x.started_at, due_at=x.due_at, pot_id=x.pot_id, pot_name=v.pot_name,
        note=x.note, transaction_id=x.transaction_id, payments=[LoanPaymentOut(id=p.id, amount=to_pkr(p.amount), paid_at=p.paid_at,
                                              transaction_id=p.transaction_id, note=p.note) for p in x.payments])


@router.get("", response_model=LoanSummaryOut)
def list_loans(user: User = Depends(current_user), db: Session = Depends(get_db)):
    views = loans.list_registered(db, user.id)
    owe = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.borrowed)
    owed = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.lent)
    return LoanSummaryOut(i_owe=to_pkr(owe), owed_to_me=to_pkr(owed), loans=[loan_out(v) for v in views])


@router.post("/adopt", response_model=AdoptLoansOut)
def adopt(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn loan transactions sorted before loans had details into registered loans (REQ-LON-09)."""
    c, r, left = loans.adopt_sorted_loans(db, user.id)
    return AdoptLoansOut(loans_created=c, repayments_linked=r, left_unlinked=left)


@router.post("", response_model=RegisteredLoanOut, status_code=201)
def create_loan(body: LoanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return loan_out(loans.create_loan(
        db, user.id, direction=body.direction, person=body.person, principal=to_paisa(body.amount),
        started_at=_utc(body.started_at) or datetime.now(timezone.utc), due_at=_utc(body.due_at),
        pot_id=body.pot_id, note=body.note, counterparty_id=body.counterparty_id))


@router.patch("/{loan_id}", response_model=RegisteredLoanOut)
def update_loan(loan_id: int, body: LoanPatchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sent = body.model_fields_set
    extra = {k: (_utc(getattr(body, k)) if k == "due_at" else getattr(body, k))
             for k in ("due_at", "pot_id", "note") if k in sent}
    return loan_out(loans.update_loan(db, user.id, loan_id, person=body.person,
                                      principal=to_paisa(body.amount) if body.amount is not None else None, **extra))


@router.delete("/{loan_id}", status_code=204)
def delete_loan(loan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    loans.delete_loan(db, user.id, loan_id)
    return Response(status_code=204)


@router.post("/{loan_id}/payments", response_model=RegisteredLoanOut, status_code=201)
def add_payment(loan_id: int, body: LoanPaymentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return loan_out(loans.add_payment(db, user.id, loan_id,
                                      amount=to_paisa(body.amount) if body.amount else None,
                                      paid_at=_utc(body.paid_at), transaction_id=body.transaction_id, note=body.note))


@router.delete("/{loan_id}/payments/{payment_id}", response_model=RegisteredLoanOut)
def delete_payment(loan_id: int, payment_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return loan_out(loans.delete_payment(db, user.id, loan_id, payment_id))


people = APIRouter(prefix="/people", tags=["loans"])


def _person_out(db: Session, user_id: int) -> list[PersonOut]:
    """Everyone the user has loans with, with the net of what is still open (REQ-LON-11, -12)."""
    by_person: dict[int, list[loans.LoanView]] = {}
    for v in loans.list_registered(db, user_id):
        if v.loan.person_id is not None:
            by_person.setdefault(v.loan.person_id, []).append(v)
    out = []
    for p in db.scalars(select(Person).where(Person.user_id == user_id).order_by(Person.name)):
        views = by_person.get(p.id, [])
        owe = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.borrowed)
        owed = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.lent)
        out.append(PersonOut(id=p.id, name=p.name, loans=len(views), i_owe=to_pkr(owe), owed_to_me=to_pkr(owed),
                             net=to_pkr(owed - owe)))
    return out


@people.get("", response_model=list[PersonOut])
def list_people(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _person_out(db, user.id)


@people.patch("/{person_id}", response_model=PersonOut)
def rename_person(person_id: int, body: PersonPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    loans.rename_person(db, user.id, person_id, body.name)
    return next(p for p in _person_out(db, user.id) if p.id == person_id)


@people.post("/{person_id}/merge", response_model=PersonOut)
def merge_person(person_id: int, body: PersonMerge, user: User = Depends(current_user), db: Session = Depends(get_db)):
    loans.merge_people(db, user.id, person_id, body.into_id)
    return next(p for p in _person_out(db, user.id) if p.id == body.into_id)
