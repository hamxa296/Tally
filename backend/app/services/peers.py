"""Loans kept in step between two Tally users (REQ-P2P-01..06).

Two users pair once per person: Hamza links his "Hassan" with Hassan's "Hamza". From then on every loan
and repayment either of them records with that person appears on the other side straight away, in the
opposite direction, marked for review. The other side confirms it, proposes a different amount (the
first side accepts or keeps theirs), or removes their copy. Nothing about either user is shared beyond
the loans with that one person and the name they go by.
"""
import secrets
import zlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.models import Loan, LoanDirection, LoanPayment, Person, User
from app.services.ledger import InvalidOperation, NotFound, atomic


def display_name(user: User) -> str:
    return (user.full_name or "").strip() or user.email.split("@")[0]


def _pkr(paisa: int) -> str:
    return f"PKR {paisa / 100:,.0f}" if paisa % 100 == 0 else f"PKR {paisa / 100:,.2f}"


def _paid(loan: Loan) -> int:
    return sum(p.amount for p in loan.payments)


def _peer_person(db: Session, person: Person) -> Person | None:
    if person.peer_person_id is None:
        return None
    other = db.get(Person, person.peer_person_id)
    return other if other is not None and other.peer_person_id == person.id else None


# ---------------------------------------------------------------- pairing
def invite(db: Session, user_id: int, person_id: int) -> str:
    with atomic(db):
        person = db.get(Person, person_id)
        if person is None or person.user_id != user_id:
            raise NotFound("Person not found")
        if _peer_person(db, person):
            raise InvalidOperation(f"{person.name} is already linked")
        if not person.pair_token or _expired(person):
            person.pair_token = secrets.token_urlsafe(18)
            person.pair_token_at = datetime.now(timezone.utc)
    return person.pair_token


LINK_LIFE = timedelta(days=7)  # a link pasted in a group chat must not stay usable for ever


def _expired(person: Person) -> bool:
    at = person.pair_token_at
    if at is None:
        return True  # links made before expiry existed
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - at > LINK_LIFE


def _by_token(db: Session, token: str) -> Person:
    person = db.scalar(select(Person).where(Person.pair_token == token))
    if person is None or _expired(person):
        raise InvalidOperation("This link is not valid any more. Ask for a new one.")
    return person


def _linked_users(db: Session, a: int, b: int) -> bool:
    return any((o := _peer_person(db, p)) is not None and o.user_id == b
               for p in db.scalars(select(Person).where(Person.user_id == a, Person.peer_person_id.is_not(None))))


def preview(db: Session, user: User, token: str) -> dict:
    person = _by_token(db, token)
    owner = db.get(User, person.user_id)
    name = display_name(owner)
    from app.services.loans import person_key
    mine = [p for p in db.scalars(select(Person).where(Person.user_id == user.id).order_by(Person.name))
            if _peer_person(db, p) is None]
    match = next((p.id for p in mine if p.name_key == person_key(name)), None)
    return {"owner_name": name, "own": owner.id == user.id, "suggested_person_id": match,
            "people": [(p.id, p.name) for p in mine]}


def accept(db: Session, user: User, token: str, person_id: int | None) -> Person:
    """The invited user says which of their people is the inviter (or a new one), and the two are linked."""
    from app.services.loans import person_for
    with atomic(db):
        theirs = _by_token(db, token)
        owner = db.get(User, theirs.user_id)
        if owner.id == user.id:
            raise InvalidOperation("This is your own link. Send it to the other person.")
        if _linked_users(db, user.id, owner.id):
            raise InvalidOperation(f"You are already linked with {display_name(owner)}.")
        if person_id is not None:
            mine = db.get(Person, person_id)
            if mine is None or mine.user_id != user.id:
                raise NotFound("Person not found")
        else:
            mine = person_for(db, user.id, display_name(owner))
        if _peer_person(db, mine):
            raise InvalidOperation(f"{mine.name} is already linked with someone else.")
        mine.peer_person_id, theirs.peer_person_id = theirs.id, mine.id
        theirs.pair_token = mine.pair_token = None
        theirs.pair_token_at = mine.pair_token_at = None
        db.flush()
    push(db, owner.id)
    push(db, user.id)
    return mine


def unpair(db: Session, user_id: int, person_id: int) -> Person:
    """Either side can unlink; each keeps their own loans and the other is told."""
    with atomic(db):
        person = db.get(Person, person_id)
        if person is None or person.user_id != user_id:
            raise NotFound("Person not found")
        other = _peer_person(db, person)
        if other is None:
            raise InvalidOperation(f"{person.name} is not linked")
        for loan in db.scalars(select(Loan).where(Loan.person_id == person.id, Loan.peer_loan_id.is_not(None))):
            peer = db.get(Loan, loan.peer_loan_id)
            _cut(loan, peer)
            if peer is not None:
                peer.review = peer.proposed_amount = None
                _notice(peer, f"{peer.person} unlinked your loans. Each of you keeps your own copy.")
        person.peer_person_id = other.peer_person_id = None
    return person


# ---------------------------------------------------------------- keeping the two sides in step
def _cut(loan: Loan, peer: Loan | None) -> None:
    loan.peer_loan_id = None
    for p in loan.payments:
        p.peer_payment_id = None
    if peer is not None:
        peer.peer_loan_id = None
        for p in peer.payments:
            p.peer_payment_id = None


def _notice(loan: Loan, text: str) -> None:
    if loan.review in (None, "notice"):
        loan.review, loan.review_note = "notice", text[:300]
    db = object_session(loan)
    if db is not None and loan.id is not None:
        _tell(db, loan.user_id, text, None, f"notice:{loan.id}:{zlib.crc32(text.encode())}")


def _tell(db: Session, user_id: int, title: str, body: str | None, key: str) -> None:
    """REQ-NOT-07: a linked friend changed a shared loan."""
    from app.services import notify
    notify.friend(db, user_id, title, body, key)


def _mirror_payment(db: Session, p: LoanPayment, onto: Loan, review: str | None) -> None:
    copy = LoanPayment(amount=p.amount, paid_at=p.paid_at, note=p.note, shared=True, review=review,
                       settlement_group=p.settlement_group,
                       settlement_cash=-p.settlement_cash if p.settlement_cash is not None else None)
    onto.payments.append(copy)
    db.flush()
    copy.peer_payment_id, p.peer_payment_id, p.shared = p.id, copy.id, True


def push(db: Session, user_id: int) -> None:
    """Send this user's new loans and repayments with linked people to the other side. Safe to repeat."""
    with atomic(db):
        for person in db.scalars(select(Person).where(Person.user_id == user_id, Person.peer_person_id.is_not(None))):
            other = _peer_person(db, person)
            if other is None:
                continue
            for loan in db.scalars(select(Loan).where(Loan.person_id == person.id)):
                if loan.peer_loan_id is None:
                    if loan.shared or _paid(loan) >= loan.principal:
                        continue  # was shared and cut, or already settled before linking
                    copy = Loan(user_id=other.user_id, person=other.name, person_id=other.id,
                                direction=LoanDirection.borrowed if loan.direction == LoanDirection.lent else LoanDirection.lent,
                                principal=loan.principal, started_at=loan.started_at, due_at=loan.due_at, note=loan.note,
                                shared=True, review="confirm", review_note=f"{other.name} added this loan")
                    db.add(copy)
                    db.flush()
                    copy.peer_loan_id, loan.peer_loan_id, loan.shared = loan.id, copy.id, True
                    for p in loan.payments:
                        _mirror_payment(db, p, copy, None)   # confirmed together with the loan
                    owe = copy.direction == LoanDirection.borrowed
                    _tell(db, other.user_id, f"{other.name} added a loan: {'you owe them' if owe else 'they owe you'} {_pkr(loan.principal)}",
                          "Tap to confirm it or say it's not right.", f"peer-loan:{copy.id}")
                    continue
                peer = db.get(Loan, loan.peer_loan_id)
                if peer is None:
                    continue
                for p in loan.payments:
                    if p.peer_payment_id is None and not p.shared:
                        _mirror_payment(db, p, peer, None if peer.review == "confirm" else "confirm")
                        _tell(db, peer.user_id, f"{peer.person} recorded a repayment of {_pkr(p.amount)}",
                              "Tap to confirm it.", f"peer-pay:{p.id}")


def loan_edited(db: Session, loan: Loan, old_principal: int) -> None:
    """An edit on one side reaches the other; a changed amount there is marked for review."""
    if loan.peer_loan_id is None:
        return
    peer = db.get(Loan, loan.peer_loan_id)
    if peer is None:
        return
    peer.note, peer.due_at = loan.note, loan.due_at
    if loan.principal != old_principal:
        peer.principal = loan.principal
        peer.proposed_amount = None
        peer.review = "confirm"
        peer.review_note = f"{peer.person} changed the amount from {_pkr(old_principal)} to {_pkr(loan.principal)}"
        _tell(db, peer.user_id, peer.review_note, "Tap to confirm the new amount.", f"peer-edit:{peer.id}:{loan.principal}")
        loan.review = loan.review if loan.review == "notice" else None
        loan.proposed_amount = None


def loan_removed(db: Session, loan: Loan) -> None:
    if loan.peer_loan_id is None:
        return
    peer = db.get(Loan, loan.peer_loan_id)
    _cut(loan, peer)
    if peer is not None:
        peer.review = None
        _notice(peer, f"{peer.person} deleted this loan on their side. Your copy stays until you delete it.")
    db.flush()


def payment_removed(db: Session, pay: LoanPayment) -> None:
    """A repayment removed on one side is removed on the other, which is told."""
    if pay.peer_payment_id is None:
        return
    copy = db.get(LoanPayment, pay.peer_payment_id)
    pay.peer_payment_id = None
    if copy is not None:
        loan = copy.loan
        loan.payments.remove(copy)
        _notice(loan, f"{loan.person} removed a repayment of {_pkr(copy.amount)}")
    db.flush()


def detach_user(db: Session, user_id: int) -> None:
    """Deleting an account (REQ-AUTH-05) unlinks everything; the other side keeps their copies."""
    for loan in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.peer_loan_id.is_not(None))):
        peer = db.get(Loan, loan.peer_loan_id)
        _cut(loan, peer)
        if peer is not None:
            peer.review = None
            _notice(peer, f"{peer.person} closed their Tally account. Your copy stays.")
    for person in db.scalars(select(Person).where(Person.user_id == user_id)):
        other = _peer_person(db, person)
        if other is not None:
            other.peer_person_id = None
        person.peer_person_id = None
    db.flush()


# ---------------------------------------------------------------- answering what the other side did
def answer(db: Session, user_id: int, loan_id: int, action: str, amount: int | None = None,
           payment_id: int | None = None) -> Loan:
    with atomic(db):
        loan = db.get(Loan, loan_id)
        if loan is None or loan.user_id != user_id:
            raise NotFound("Loan not found")
        peer = db.get(Loan, loan.peer_loan_id) if loan.peer_loan_id else None
        if payment_id is not None:
            _answer_payment(db, loan, peer, payment_id, action, amount)
        else:
            _answer_loan(db, loan, peer, action, amount)
        db.flush()
    return loan


def _answer_loan(db: Session, loan: Loan, peer: Loan | None, action: str, amount: int | None) -> None:
    state = loan.review
    if action == "ok" and state == "notice":
        loan.review = loan.review_note = None
    elif action == "confirm" and state == "confirm":
        loan.review = loan.review_note = None
    elif action == "propose" and state == "confirm" and peer is not None:
        if amount is None or amount <= 0 or amount == loan.principal:
            raise InvalidOperation("Enter the amount you think it is")
        if amount < max(_paid(loan), _paid(peer)):
            raise InvalidOperation("That is less than has already been repaid")
        loan.review, loan.proposed_amount, loan.review_note = "waiting", amount, None
        peer.review, peer.proposed_amount = "proposal", amount
        peer.review_note = f"{peer.person} says it was {_pkr(amount)}, not {_pkr(peer.principal)}"
    elif action == "remove" and state == "confirm":
        if peer is not None:
            _cut(loan, peer)
            peer.review = None
            _notice(peer, f"{peer.person} says this loan isn't right and removed it from their side")
        db.delete(loan)
    elif action == "accept" and state == "proposal" and peer is not None and loan.proposed_amount:
        x = loan.proposed_amount
        if loan.transaction_id is not None:
            raise InvalidOperation(f"This loan is a real payment of {_pkr(loan.principal)} in your account, so it "
                                   "can't be a different amount. Keep yours, or send that payment back to Review first.")
        if x < max(_paid(loan), _paid(peer)):
            raise InvalidOperation("That is less than has already been repaid. Keep yours, or remove a repayment first.")
        loan.principal = peer.principal = x
        for l in (loan, peer):
            l.review = l.review_note = l.proposed_amount = None
    elif action == "keep" and state == "proposal" and peer is not None:
        loan.review = loan.review_note = loan.proposed_amount = None
        peer.review, peer.proposed_amount = "confirm", None
        peer.review_note = f"{peer.person} kept {_pkr(loan.principal)}"
    else:
        raise InvalidOperation("There is nothing to answer here")


def _answer_payment(db: Session, loan: Loan, peer: Loan | None, payment_id: int, action: str, amount: int | None) -> None:
    pay = next((p for p in loan.payments if p.id == payment_id), None)
    if pay is None:
        raise NotFound("Repayment not found")
    copy = db.get(LoanPayment, pay.peer_payment_id) if pay.peer_payment_id else None
    state = pay.review
    if action == "confirm" and state == "confirm":
        pay.review = None
    elif action == "propose" and state == "confirm" and copy is not None:
        if amount is None or amount <= 0 or amount == pay.amount:
            raise InvalidOperation("Enter the amount you think it was")
        pay.review, pay.proposed_amount = "waiting", amount
        copy.review, copy.proposed_amount = "proposal", amount
    elif action == "remove" and state == "confirm":
        if copy is not None:
            copy.peer_payment_id = None
            _notice(copy.loan, f"{copy.loan.person} says the repayment of {_pkr(pay.amount)} didn't happen")
        loan.payments.remove(pay)
    elif action == "accept" and state == "proposal" and copy is not None and pay.proposed_amount:
        if pay.transaction_id is not None or pay.settlement_txn_id is not None:
            raise InvalidOperation(f"This repayment is a real payment of {_pkr(pay.amount)} in your account, so it "
                                   "can't be a different amount. Keep yours, or send that payment back to Review first.")
        pay.amount = copy.amount = pay.proposed_amount
        for p in (pay, copy):
            p.review = p.proposed_amount = None
    elif action == "keep" and state == "proposal" and copy is not None:
        pay.review = pay.proposed_amount = None
        copy.review, copy.proposed_amount = "confirm", None
    else:
        raise InvalidOperation("There is nothing to answer here")
