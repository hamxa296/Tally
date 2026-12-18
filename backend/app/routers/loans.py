"""Registered loans: what you borrowed and lent, and repayments (REQ-LON-04..08)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import LoanDirection, Person, User
from app.money import to_paisa, to_pkr
from app.schemas import AdoptLoansIn, AdoptLoansOut, InviteOut, LoanReviewIn, PairIn, PairPerson, PairPreview, LoanIn, LoanPatchIn, LoanPaymentIn, LoanPaymentOut, LoanSummaryOut, NotLoansOut, PersonMerge, SettleOfflineIn, SettleOfflineOut, PersonOut, PersonPatch, RegisteredLoanOut
from app.services import loans, peers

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
        note=x.note, kind=x.kind or "loan", transaction_id=x.transaction_id, linked=x.peer_loan_id is not None, review=x.review,
        review_note=x.review_note, proposed_amount=to_pkr(x.proposed_amount) if x.proposed_amount else None,
        payments=[LoanPaymentOut(id=p.id, amount=to_pkr(p.amount), paid_at=p.paid_at, transaction_id=p.transaction_id,
                                 note=p.note, review=p.review,
                                 proposed_amount=to_pkr(p.proposed_amount) if p.proposed_amount else None,
                                 settlement_group=p.settlement_group,
                                 settlement_cash=to_pkr(p.settlement_cash) if p.settlement_cash is not None else None)
                  for p in x.payments])


@router.get("", response_model=LoanSummaryOut)
def list_loans(user: User = Depends(current_user), db: Session = Depends(get_db)):
    peers.push(db, user.id)  # catches loans recorded from Review or a split since the last look
    views = loans.list_registered(db, user.id)
    owe = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.borrowed)
    owed = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.lent)
    return LoanSummaryOut(i_owe=to_pkr(owe), owed_to_me=to_pkr(owed), loans=[loan_out(v) for v in views])


@router.post("/adopt", response_model=AdoptLoansOut)
def adopt(body: AdoptLoansIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn loan transactions sorted before loans had details into registered loans (REQ-LON-09)."""
    ids = set(body.transaction_ids) if body and body.transaction_ids is not None else None
    c, r, left = loans.adopt_sorted_loans(db, user.id, ids, person=body.person if body else None,
                                          person_id=body.person_id if body else None)
    peers.push(db, user.id)
    return AdoptLoansOut(loans_created=c, repayments_linked=r, left_unlinked=left)


@router.post("/hide-old")
def hide_old(body: AdoptLoansIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Clear rows from "Sorted as loans before" and leave their transactions sorted as they are."""
    ids = set(body.transaction_ids) if body and body.transaction_ids is not None else None
    return {"hidden": loans.hide_old_loans(db, user.id, ids)}


@router.post("", response_model=RegisteredLoanOut, status_code=201)
def create_loan(body: LoanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = loans.create_loan(
        db, user.id, direction=body.direction, person=body.person, principal=to_paisa(body.amount),
        started_at=_utc(body.started_at) or datetime.now(timezone.utc), due_at=_utc(body.due_at),
        pot_id=body.pot_id, note=body.note, counterparty_id=body.counterparty_id, kind=body.kind)
    peers.push(db, user.id)
    return loan_out(v)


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
    v = loans.add_payment(db, user.id, loan_id, amount=to_paisa(body.amount) if body.amount else None,
                          paid_at=_utc(body.paid_at), transaction_id=body.transaction_id, note=body.note)
    peers.push(db, user.id)
    db.refresh(v.loan)
    return loan_out(v)


@router.post("/{loan_id}/review", response_model=RegisteredLoanOut | None)
def review(loan_id: int, body: LoanReviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Answer what the other person changed: confirm, propose an amount, remove, accept, keep, or ok (REQ-P2P-04)."""
    loan = peers.answer(db, user.id, loan_id, body.action, to_paisa(body.amount) if body.amount else None, body.payment_id)
    if body.action == "remove" and body.payment_id is None:
        return None
    db.refresh(loan)
    return next((loan_out(v) for v in loans.list_registered(db, user.id) if v.loan.id == loan.id), None)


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
                             net=to_pkr(owed - owe), linked=peers._peer_person(db, p) is not None))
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


@people.post("/{person_id}/not-loans", response_model=NotLoansOut)
def not_loans(person_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Someone who isn't really a loan (a shop, a fee): their loans go, and the transactions sorted as
    them go back to Review to be sorted again."""
    return NotLoansOut(sent_to_review=loans.clear_person(db, user.id, person_id))


@people.post("/{person_id}/settle-offline", response_model=SettleOfflineOut)
def settle_offline(person_id: int, body: SettleOfflineIn | None = None, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Mark everything with this person as settled outside Tally (cash, or an account Tally doesn't
    track). Nothing moves in pots or accounts."""
    n = loans.settle_offline(db, user.id, person_id, body.note if body else None)
    peers.push(db, user.id)
    return SettleOfflineOut(cleared=n)


@people.post("/{person_id}/invite", response_model=InviteOut)
def invite(person_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A link and QR code that pairs this person with their own Tally, once (REQ-P2P-01)."""
    return InviteOut(token=peers.invite(db, user.id, person_id))


@people.post("/{person_id}/unpair", response_model=PersonOut)
def unpair(person_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    peers.unpair(db, user.id, person_id)
    return next(p for p in _person_out(db, user.id) if p.id == person_id)


pair = APIRouter(prefix="/pair", tags=["loans"])


@pair.get("/{token}", response_model=PairPreview)
def open_pair(token: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = peers.preview(db, user, token)
    return PairPreview(owner_name=v["owner_name"], own=v["own"], suggested_person_id=v["suggested_person_id"],
                       people=[PairPerson(id=i, name=n) for i, n in v["people"]])


@pair.post("/{token}", response_model=PersonOut)
def accept_pair(token: str, body: PairIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = peers.accept(db, user, token, body.person_id)
    return next(x for x in _person_out(db, user.id) if x.id == p.id)
