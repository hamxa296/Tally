"""People for loans (REQ-LON-11..13): one person per friend, netted per person. SCL SC-10."""
from datetime import datetime, timezone

import pytest

from app.models import LoanDirection
from app.services import ledger, loans
from app.services.ledger import InvalidOperation

T0 = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)


def make(db, user, who, direction=LoanDirection.lent, amount=500_00):
    return loans.create_loan(db, user.id, direction=direction, person=who, principal=amount, started_at=T0).loan


def test_the_same_name_is_always_the_same_person(db, user):
    a, b, c = make(db, user, "Hassan"), make(db, user, "  hassan "), make(db, user, "HASSAN")
    assert a.person_id == b.person_id == c.person_id and {a.person, b.person, c.person} == {"Hassan"}


def test_rename_updates_loans_and_refuses_a_taken_name(db, user):
    a, b = make(db, user, "Hassan"), make(db, user, "Ali")
    loans.rename_person(db, user.id, a.person_id, "Hassan Raza")
    db.refresh(a)
    assert a.person == "Hassan Raza"
    with pytest.raises(InvalidOperation, match="Merge"):
        loans.rename_person(db, user.id, b.person_id, "hassan raza")


def test_merge_moves_loans_and_removes_the_extra_person(db, user):
    a, b = make(db, user, "Hassan"), make(db, user, "Hasan")
    loans.merge_people(db, user.id, b.person_id, a.person_id)
    db.refresh(b)
    assert b.person_id == a.person_id and b.person == "Hassan"
    with pytest.raises(InvalidOperation):
        loans.merge_people(db, user.id, a.person_id, a.person_id)


def test_repayment_can_carry_a_label(db, user):
    loan = make(db, user, "Hassan")
    v = loans.add_payment(db, user.id, loan.id, amount=100_00, note="burger at Tuck")
    assert v.loan.payments[0].note == "burger at Tuck"
