"""Personal loans (SRS 4.12, a Could feature).

A loan is recorded by sorting a transaction as `loan_given` (money out) and later `loan_repayment`
(money in). What someone owes is computed from those confirmed transactions, never stored, and a
repayment only counts once the user has sorted it as one: an incoming amount that happens to match
is never assumed to be a repayment (REQ-LON-03).
"""
import secrets
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Counterparty, Intent, Transaction


@dataclass
class LoanBalance:
    key: str
    name: str
    counterparty_id: int | None
    lent: int = 0
    repaid: int = 0
    last_at: datetime | None = None
    transaction_ids: list[int] = field(default_factory=list)

    @property
    def outstanding(self) -> int:
        return self.lent - self.repaid


def _linked_txns(db: Session, user_id: int) -> set[int]:
    """Ids of the transactions that are on the Loans page: they started a loan, repaid one, or settled up.
    When several pots paid (REQ-REV-15) this is the payment itself, and its parts are found by parent_id."""
    from app.models import Loan, LoanPayment
    linked = set(db.scalars(select(Loan.transaction_id).where(Loan.user_id == user_id,
                                                              Loan.transaction_id.is_not(None))))
    linked |= set(db.scalars(select(LoanPayment.transaction_id).join(Loan).where(
        Loan.user_id == user_id, LoanPayment.transaction_id.is_not(None))))
    linked |= set(db.scalars(select(LoanPayment.settlement_txn_id).join(Loan).where(  # settled up in one payment
        Loan.user_id == user_id, LoanPayment.settlement_txn_id.is_not(None))))
    return linked


def balances(db: Session, user_id: int) -> list[LoanBalance]:
    """Loan-sorted transactions that are not part of a registered loan (sorted before REQ-LON-09)."""
    linked = _linked_txns(db, user_id)
    rows = [t for t in db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.intent.in_([Intent.loan_given, Intent.loan_repayment]),
        Transaction.old_loan_hidden.is_(False),
    ).order_by(Transaction.occurred_at)) if t.id not in linked and t.parent_id not in linked]
    names = {c.id: c.display_name for c in db.scalars(select(Counterparty).where(Counterparty.user_id == user_id))}
    out: dict[str, LoanBalance] = {}
    for t in rows:
        key = f"cp:{t.counterparty_id}" if t.counterparty_id else f"name:{(t.counterparty or 'Someone').casefold()}"
        name = names.get(t.counterparty_id) or t.counterparty or "Someone"
        b = out.setdefault(key, LoanBalance(key, name, t.counterparty_id))
        if t.intent == Intent.loan_given:
            b.lent += t.amount
        else:
            b.repaid += t.amount
        b.last_at = t.occurred_at
        b.transaction_ids.append(t.id)
    return sorted(out.values(), key=lambda b: -b.outstanding)


# ---------------------------------------------------------------- registered loans (REQ-LON-04..08)
from app.models import Direction, Loan, LoanDirection, LoanPayment, Person, Pot, PotKind  # noqa: E402
from app.services.ledger import InvalidOperation, NotFound, _owned, atomic  # noqa: E402


@dataclass
class LoanView:
    loan: Loan
    paid: int
    pot_name: str | None

    @property
    def outstanding(self) -> int:
        return self.loan.principal - self.paid

    @property
    def settled(self) -> bool:
        return self.outstanding <= 0


def _view(db: Session, loan: Loan) -> LoanView:
    pot = db.get(Pot, loan.pot_id) if loan.pot_id else None
    return LoanView(loan, sum(p.amount for p in loan.payments), pot.name if pot else None)


def _check_pot(db: Session, user_id: int, pot_id: int | None) -> int | None:
    if pot_id is None:
        return None
    pot = _owned(db, Pot, pot_id, user_id)
    if pot.kind == PotKind.pending:
        raise InvalidOperation("Choose a pot other than Pending")
    return pot.id


def list_registered(db: Session, user_id: int) -> list[LoanView]:
    """Every loan with what is paid on it, in three queries however many loans there are."""
    from sqlalchemy.orm import selectinload
    loans = list(db.scalars(select(Loan).where(Loan.user_id == user_id).options(selectinload(Loan.payments))
                            .order_by(Loan.started_at.desc(), Loan.id.desc())))
    names = {p.id: p.name for p in db.scalars(select(Pot).where(Pot.user_id == user_id))} if loans else {}
    views = [LoanView(x, sum(p.amount for p in x.payments), names.get(x.pot_id)) for x in loans]
    return sorted(views, key=lambda v: v.settled)  # open loans first, newest first within each group


def person_key(name: str) -> str:
    return " ".join(name.split()).lower()


def person_for(db: Session, user_id: int, name: str) -> Person:
    """The one Person for this name: reused if the user already has them (any capitalisation or spacing),
    otherwise created (REQ-LON-11). The same friend can never be entered twice."""
    clean = " ".join(name.split())[:120]
    if not clean:
        raise InvalidOperation("Who is the loan with?")
    key = person_key(clean)
    found = db.scalar(select(Person).where(Person.user_id == user_id, Person.name_key == key))
    if found is not None:
        return found
    person = Person(user_id=user_id, name=clean, name_key=key)
    db.add(person)
    db.flush()
    return person


def _set_person(db: Session, user_id: int, loan: Loan, name: str) -> None:
    person = person_for(db, user_id, name)
    loan.person, loan.person_id = person.name, person.id


def rename_person(db: Session, user_id: int, person_id: int, name: str) -> Person:
    """Rename a person on all their loans. A name another person already has is refused: merge instead."""
    with atomic(db):
        person = _owned(db, Person, person_id, user_id)
        clean = " ".join(name.split())[:120]
        if not clean:
            raise InvalidOperation("A person needs a name")
        other = db.scalar(select(Person).where(Person.user_id == user_id, Person.name_key == person_key(clean),
                                               Person.id != person.id))
        if other is not None:
            raise InvalidOperation(f"You already have a {other.name}. Merge the two instead")
        person.name, person.name_key = clean, person_key(clean)
        for loan in db.scalars(select(Loan).where(Loan.person_id == person.id)):
            loan.person = person.name
    return person


def merge_people(db: Session, user_id: int, from_id: int, into_id: int) -> Person:
    """Move every loan of one person onto another and remove the first (REQ-LON-11)."""
    if from_id == into_id:
        raise InvalidOperation("Choose two different people")
    with atomic(db):
        src, dst = _owned(db, Person, from_id, user_id), _owned(db, Person, into_id, user_id)
        if src.peer_person_id is not None:
            raise InvalidOperation(f"{src.name} is linked with their own Tally. Unlink first, or merge the other way")
        for loan in db.scalars(select(Loan).where(Loan.person_id == src.id)):
            loan.person, loan.person_id = dst.name, dst.id
        db.flush()
        db.delete(src)
    return dst


def create_loan(db: Session, user_id: int, *, direction: LoanDirection, person: str, principal: int,
                started_at: datetime, due_at: datetime | None = None, pot_id: int | None = None,
                note: str | None = None, counterparty_id: int | None = None, kind: str = "loan") -> LoanView:
    if principal <= 0:
        raise InvalidOperation("Loan amount must be positive")
    if not person.strip():
        raise InvalidOperation("Who is the loan with?")
    with atomic(db):
        if counterparty_id is not None:
            _owned(db, Counterparty, counterparty_id, user_id)
        loan = Loan(user_id=user_id, direction=direction, person=person.strip(), principal=principal,
                    started_at=started_at, due_at=due_at, pot_id=_check_pot(db, user_id, pot_id),
                    note=(note or "").strip() or None, counterparty_id=counterparty_id,
                    kind="claim" if kind == "claim" and direction == LoanDirection.lent else "loan")
        _set_person(db, user_id, loan, person)
        db.add(loan)
        db.flush()
    return _view(db, loan)


_KEEP = object()


def update_loan(db: Session, user_id: int, loan_id: int, *, person: str | None = None,
                principal: int | None = None, due_at=_KEEP, pot_id=_KEEP, note=_KEEP) -> LoanView:
    with atomic(db):
        loan = _owned(db, Loan, loan_id, user_id)
        old_principal = loan.principal
        if person is not None:
            if not person.strip():
                raise InvalidOperation("Who is the loan with?")
            if loan.peer_loan_id is not None and person_key(person) != person_key(loan.person):
                raise InvalidOperation(f"This loan is shared with {loan.person}. Unlink them before moving it")
            _set_person(db, user_id, loan, person)
        if principal is not None:
            paid = sum(p.amount for p in loan.payments)
            if principal <= 0 or principal < paid:
                raise InvalidOperation("Amount must be positive and at least what has been repaid")
            loan.principal = principal
        if due_at is not _KEEP:
            loan.due_at = due_at
        if pot_id is not _KEEP:
            loan.pot_id = _check_pot(db, user_id, pot_id)
        if note is not _KEEP:
            loan.note = (note or "").strip() or None
        from app.services import peers
        peers.loan_edited(db, loan, old_principal)
    return _view(db, loan)


def _loan_txns(loan: Loan, settle_ups: bool = False) -> list[int]:
    """Ids of the transactions sorted as this loan and its repayments (and settle-ups, which can clear
    other loans with the same person too)."""
    ids = [p.transaction_id for p in loan.payments if p.transaction_id]
    if settle_ups:
        ids += [p.settlement_txn_id for p in loan.payments if p.settlement_txn_id]
    return ids + ([loan.transaction_id] if loan.transaction_id else [])


def _sortable_back(db: Session, user_id: int, txn_ids: list[int]) -> list[Transaction]:
    """The loan-sorted transactions among these that can go back to Review, after checking every pot can
    give the money back (so it is all or nothing). A loan part of a split payment takes the whole payment
    back to Review (a part can't be unsorted on its own, and leaving it would keep it sorted as a loan
    with no loan: an "old loan sort")."""
    txns: list[Transaction] = []
    for i in dict.fromkeys(txn_ids):
        t = db.get(Transaction, i)
        if t is None or t.user_id != user_id or t.status != _TxnStatus.assigned:
            continue
        # A loan several pots paid for hangs on the payment itself, whose parts carry the intent (REQ-REV-15)
        kinds = {t.intent} if t.intent is not None else set(
            db.scalars(select(Transaction.intent).where(Transaction.parent_id == t.id)))
        if not kinds & {Intent.loan_given, Intent.loan_repayment}:
            continue
        if t.parent_id is not None:
            t = db.get(Transaction, t.parent_id)
            if t is None or t.status != _TxnStatus.assigned:
                continue
        if t not in txns:
            txns.append(t)
    for t in txns:
        _ledger.check_unsort_cover(db, user_id, t)
    return txns


def _send_back(db: Session, user_id: int, txns: list[Transaction]) -> int:
    for t in txns:
        db.refresh(t)
        if t.status == _TxnStatus.assigned:
            _ledger.unassign_transaction(db, user_id, t.id)
    return len(txns)


def delete_loan(db: Session, user_id: int, loan_id: int) -> int:
    """Delete a loan and its repayments. The transactions sorted as them go back to Review, so a deleted
    loan never leaves them behind as 'sorted as a loan' with nothing on the Loans page. Returns how many."""
    from app.services import peers
    loan = _owned(db, Loan, loan_id, user_id)
    # A settle-up that only covered this loan has nothing left to count for once it goes: send it back too.
    alone = [p.settlement_txn_id for p in loan.payments if p.settlement_txn_id and not db.scalar(
        select(LoanPayment.id).where(LoanPayment.settlement_txn_id == p.settlement_txn_id,
                                     LoanPayment.loan_id != loan.id).limit(1))]
    txns = _sortable_back(db, user_id, _loan_txns(loan) + alone)
    with atomic(db):  # the loan goes and its payments go back to Review together
        peers.loan_removed(db, loan)
        db.delete(loan)
        db.flush()
        return _send_back(db, user_id, txns)


def clear_person(db: Session, user_id: int, person_id: int) -> int:
    """'Not a loan': someone who isn't really a loan (a shop, a fee, a mistake). Every loan with them is
    deleted, the transactions sorted as them go back to Review, and the person is removed."""
    from app.services import peers
    person = _owned(db, Person, person_id, user_id)
    if person.peer_person_id is not None:
        raise InvalidOperation(f"{person.name} is linked with their own Tally. Unlink first")
    rows = list(db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.person_id == person_id)))
    txns = _sortable_back(db, user_id, [i for x in rows for i in _loan_txns(x, settle_ups=True)])
    with atomic(db):
        for x in rows:
            peers.loan_removed(db, x)
            db.delete(x)
        db.flush()
        db.delete(person)
        db.flush()
        return _send_back(db, user_id, txns)


def add_payment(db: Session, user_id: int, loan_id: int, *, amount: int | None = None,
                paid_at: datetime | None = None, transaction_id: int | None = None,
                note: str | None = None) -> LoanView:
    """Record a repayment, typed in or taken from a real transaction (REQ-LON-06).

    A linked transaction must go the right way: money out when you repay what you borrowed, money in
    when someone repays you. Nothing is ever linked automatically (REQ-LON-03).
    """
    with atomic(db):
        loan = _owned(db, Loan, loan_id, user_id)
        if transaction_id is not None:
            txn = _owned(db, Transaction, transaction_id, user_id)
            want = Direction.debit if loan.direction == LoanDirection.borrowed else Direction.credit
            if txn.direction != want:
                raise InvalidOperation("That transaction goes the wrong way for this loan")
            if db.scalar(select(LoanPayment).where(LoanPayment.transaction_id == txn.id)) is not None:
                raise InvalidOperation("That transaction is already counted as a loan repayment")
            amount = amount or txn.amount - (txn.fee or 0)
            paid_at = paid_at or txn.occurred_at
        if amount is None or amount <= 0:
            raise InvalidOperation("Repayment must be positive")
        repay(db, user_id, loan, amount, paid_at or datetime.now().astimezone(), transaction_id, note)
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


OFFLINE_NOTE = "Settled outside Tally"


def settle_offline(db: Session, user_id: int, person_id: int, note: str | None = None,
                   paid_at: datetime | None = None) -> int:
    """Zero out everything open with a person when it was settled in cash, or never went through a
    tracked account: each open loan, either way, gets a typed-in repayment of what is left. No pot or
    account changes, since no tracked money moved. Returns how many loans were cleared."""
    who = _owned(db, Person, person_id, user_id)
    when = paid_at or datetime.now().astimezone()
    label = (note or "").strip()[:300] or OFFLINE_NOTE
    n = 0
    with atomic(db):
        for loan in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.person_id == who.id)):
            left = loan.principal - sum(p.amount for p in loan.payments)
            if left > 0:
                loan.payments.append(LoanPayment(amount=left, paid_at=when, note=label))
                n += 1
        db.flush()
    return n


EXTRA_NOTE = "Paid back more than was owed"


def repay(db: Session, user_id: int, loan: Loan, amount: int, paid_at: datetime,
          transaction_id: int | None = None, note: str | None = None, pot_id: int | None = None) -> Loan | None:
    """Record a repayment of `amount` on `loan`. People often round up (owe 685, send 700): what is still
    owed is paid off, and the extra 15 becomes a small loan the other way, so the person's balance shows
    -15 until it is settled some other time. Returns that extra loan, if there is one. Call inside atomic."""
    owed = loan.principal - sum(p.amount for p in loan.payments)
    part = min(amount, max(owed, 0))
    if part > 0:
        loan.payments.append(LoanPayment(amount=part, paid_at=paid_at, transaction_id=transaction_id,
                                         note=(note or "").strip()[:300] or None))
    extra = amount - part
    if extra <= 0:
        return None
    other = Loan(user_id=user_id, direction=LoanDirection.borrowed if loan.direction == LoanDirection.lent else LoanDirection.lent,
                 person=loan.person, person_id=loan.person_id, principal=extra, started_at=paid_at,
                 pot_id=pot_id if pot_id is not None else loan.pot_id, note=EXTRA_NOTE,
                 counterparty_id=loan.counterparty_id,
                 kind="loan")
    if transaction_id is not None and db.scalar(select(Loan.id).where(Loan.transaction_id == transaction_id)) is None:
        other.transaction_id = transaction_id  # sending that transaction back to Review undoes both
    db.add(other)
    db.flush()
    return other


def delete_payment(db: Session, user_id: int, loan_id: int, payment_id: int) -> LoanView:
    loan = _owned(db, Loan, loan_id, user_id)
    pay = db.get(LoanPayment, payment_id)
    if pay is None or pay.loan_id != loan.id:
        raise NotFound("Payment not found")
    # A repayment that came from a payment (or a settle-up) goes with it: the payment goes back to Review,
    # which removes every repayment it recorded. Otherwise the payment would stay sorted as a loan.
    txn_id = pay.transaction_id or pay.settlement_txn_id
    if txn_id and _send_back(db, user_id, _sortable_back(db, user_id, [txn_id])):
        db.refresh(loan)  # the repayment went with its transaction, which is back in Review
        return _view(db, loan)
    with atomic(db):
        pay = db.get(LoanPayment, payment_id)
        from app.services import peers
        peers.payment_removed(db, pay)
        db.delete(pay)
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


def owed_by_pot(db: Session, user_id: int, views: list[LoanView] | None = None) -> dict[int, int]:
    """Per pot: how much of it you still owe on borrowed loans kept there (REQ-LON-07).
    Pass `views` from list_registered when you already have them."""
    out: dict[int, int] = {}
    for v in list_registered(db, user_id) if views is None else views:
        if v.loan.direction == LoanDirection.borrowed and v.loan.pot_id and v.outstanding > 0:
            out[v.loan.pot_id] = out.get(v.loan.pot_id, 0) + v.outstanding
    return out


# ---------------------------------------------------------------- sorting a transaction as a loan (REQ-LON-09)
import enum as _enum  # noqa: E402

from app.services import ledger as _ledger  # noqa: E402
from app.models import Intent as _Intent, TxnStatus as _TxnStatus  # noqa: E402


class LoanAction(str, _enum.Enum):
    lend = "lend"        # money out: I lent it (new loan, they owe me)
    borrow = "borrow"    # money in: I borrowed it (new loan, I owe them)
    repay = "repay"      # a repayment on an existing loan, either way
    settle = "settle"    # one payment that clears everything with a person, both ways (REQ-LON-14)


def settle_plan(db: Session, user_id: int, person_id: int, out: bool) -> tuple[list[tuple[Loan, int]], int]:
    """Every open loan with this person and what is left on each, plus the net the user would pay (out) or
    receive (in). Positive net means money flows the way the transaction does."""
    rows = []
    net = 0
    for loan in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.person_id == person_id).order_by(Loan.started_at, Loan.id)):
        left = loan.principal - sum(p.amount for p in loan.payments)
        if left > 0:
            rows.append((loan, left))
            net += left if (loan.direction == LoanDirection.borrowed) == out else -left
    return rows, net


def sort_as_loan(db: Session, user_id: int, transaction_id: int, *, action: LoanAction, pot_id: int | None = None,
                 loan_id: int | None = None, person: str | None = None, due_at: datetime | None = None,
                 note: str | None = None, person_id: int | None = None, kind: str = "loan",
                 keep_extra: bool = False, extra_pot_id: int | None = None,
                 shares: list[tuple[int, int]] | None = None) -> LoanView:
    """Sorting a transaction as a loan in Review records the real loan (REQ-LON-09).

    Money out is either a new loan you gave or a repayment of money you borrowed; money in is either
    money you borrowed or someone repaying you. The transaction goes into the chosen pot as usual, and
    the loan register is updated in the same step, so a loan-sorted transaction is always on the
    Loans page. Fees are not part of the loan.

    A repayment of more than is owed normally leaves the extra owed back (see repay). With `keep_extra`
    the extra is kept instead: the payment is split into the repayment and an "other" part in
    `extra_pot_id` (default: the same pot), and nothing is owed back.

    `shares` (pot id, paisa) instead of `pot_id`: several pots pay for it together (REQ-REV-15). It is still
    one loan, or one repayment, recorded against the payment itself.
    """
    txn = _owned(db, Transaction, transaction_id, user_id)
    out = txn.direction == Direction.debit
    principal = txn.amount - (txn.fee or 0)
    if shares:
        from app.services import splits
        parts = splits.share_parts(db, user_id, txn, _Intent.loan_given, shares, whole=True)
        pot_id = max(shares, key=lambda x: x[1])[0]  # the loan names one pot: the one that paid the most
    elif pot_id is None:
        raise InvalidOperation("Choose a pot")
    target: Loan | None = None
    if action == LoanAction.lend and not out:
        raise InvalidOperation("Money coming in can't be a loan you gave; choose borrowed or a repayment")
    if action == LoanAction.borrow and out:
        raise InvalidOperation("Money going out can't be money you borrowed; choose lent or a repayment")
    plan: list[tuple[Loan, int]] = []
    if action == LoanAction.settle:
        if person_id is None:
            raise InvalidOperation("Choose who you are settling up with")
        who = _owned(db, Person, person_id, user_id)
        plan, net = settle_plan(db, user_id, who.id, out)
        if not plan:
            raise InvalidOperation(f"Nothing is open with {who.name}")
        if net != principal:
            if net <= 0:
                raise InvalidOperation(f"Overall, money with {who.name} goes the other way, so this can't settle it")
            raise InvalidOperation(f"Settling up with {who.name} needs exactly PKR {net / 100:,.0f}; this is PKR {principal / 100:,.0f}")
    elif action == LoanAction.repay:
        if loan_id is None:
            raise InvalidOperation("Choose which loan this repays")
        target = _owned(db, Loan, loan_id, user_id)
        want = LoanDirection.borrowed if out else LoanDirection.lent
        if target.direction != want:
            raise InvalidOperation("Money out repays a loan you borrowed; money in repays a loan you gave")
        # More than is owed is fine: the extra becomes a small loan the other way (see repay), or is kept
        owed = target.principal - sum(p.amount for p in target.payments)
        if keep_extra and principal > owed:
            if shares:
                return _repay_and_keep_shared(db, user_id, txn, target, owed, pot_id, parts)
            return _repay_and_keep(db, user_id, txn, target, owed, pot_id, extra_pot_id or pot_id)
    elif person_id is not None:
        person = _owned(db, Person, person_id, user_id).name  # someone already on the Loans page
    elif not (person or txn.counterparty or "").strip():
        raise InvalidOperation("Who is the loan with?")
    # One unit: undoing the old sort, sorting it as a loan and recording the loan all save together,
    # or none of it does (a loan-sorted payment is never left off the Loans page).
    with atomic(db):
        if out:
            _ledger.check_pots_cover(db, user_id, dict(shares) if shares else {pot_id: txn.amount}, resorting=txn)  # REQ-LED-17, before undoing
        else:  # money in that already moved on from its old pot can't be taken back out of it
            _ledger.check_unsort_cover(db, user_id, txn, {pot_id: txn.amount})
        if txn.status == _TxnStatus.assigned:
            _ledger.unassign_transaction(db, user_id, txn.id)  # re-sorting: undo the old sort first
            # Undoing the old sort can remove a loan or repayment this one counted on (re-sorting the
            # payment that started a loan as a settle-up with that person): work it out again.
            if action == LoanAction.settle:
                plan, net = settle_plan(db, user_id, person_id, out)
                if not plan or net != principal:
                    raise InvalidOperation("Sorting this again changes what is open with them. Send it back to Review first, then settle up")
            elif target is not None and db.get(Loan, target.id) is None:
                raise InvalidOperation("This payment is the loan it would repay. Send it back to Review first")
        intent = _Intent.loan_given if out else _Intent.loan_repayment
        if shares:
            splits.split_transaction(db, user_id, txn.id, parts)
        else:
            _ledger.assign_transaction(db, user_id, txn.id, intent, pot_id)
        if plan:
            group = f"s{txn.id}-{secrets.token_hex(6)}"
            cash = -principal if out else principal
            for x, left in plan:
                x.payments.append(LoanPayment(amount=left, paid_at=txn.occurred_at, settlement_txn_id=txn.id,
                                              note="Settled up", settlement_group=group, settlement_cash=cash))
            loan = plan[0][0]
        elif target is not None:
            repay(db, user_id, target, principal, txn.occurred_at, txn.id, pot_id=pot_id)
            loan = target
        else:
            loan = Loan(user_id=user_id, direction=LoanDirection.lent if out else LoanDirection.borrowed,
                        person=(person or txn.counterparty).strip()[:120], principal=principal,
                        started_at=txn.occurred_at, due_at=due_at, pot_id=pot_id,
                        note=(note or "").strip() or None, counterparty_id=txn.counterparty_id,
                        transaction_id=txn.id, kind="claim" if kind == "claim" and out else "loan")
            _set_person(db, user_id, loan, loan.person)
            db.add(loan)
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


def _repay_and_keep(db: Session, user_id: int, txn: Transaction, loan: Loan, owed: int,
                    pot_id: int, extra_pot_id: int) -> LoanView:
    """Someone paid back more than they owed and the user keeps the extra: split the payment into the
    repayment (what was owed, into `pot_id`) and the rest as other money (into `extra_pot_id`). Any bank
    fee stays with the rest. Undoing the sort undoes both, like any split."""
    if owed <= 0:
        raise InvalidOperation(f"Nothing is left to pay back on the loan with {loan.person}")
    from app.services import splits
    parts = [splits.Part(amount=owed, intent=_Intent.loan_repayment if txn.direction == Direction.credit else _Intent.loan_given,
                         pot_id=pot_id, loan_id=loan.id),
             splits.Part(amount=txn.amount - owed, intent=_Intent.other, pot_id=extra_pot_id)]
    for p in parts:  # the parts stay in the account the money arrived in, unless the pot lives elsewhere
        pot = _owned(db, Pot, p.pot_id, user_id)
        if pot.account_id is None and txn.account_id is not None:
            p.account_id = txn.account_id
    splits.split_transaction(db, user_id, txn.id, parts)
    db.refresh(loan)
    return _view(db, loan)


def _repay_and_keep_shared(db: Session, user_id: int, txn: Transaction, loan: Loan, owed: int, pot_id: int,
                           parts: list) -> LoanView:
    """_repay_and_keep when several pots paid: the repayment is taken from the pots in the order given, and
    what is left of them is the extra."""
    from app.services import splits
    if owed <= 0:
        raise InvalidOperation(f"Nothing is left to pay back on the loan with {loan.person}")
    out, left = [], owed
    for p in parts:
        back = min(left, p.amount)
        left -= back
        if back:
            out.append(splits.Part(back, p.intent, p.pot_id, account_id=p.account_id, whole=True))
        if p.amount > back:
            out.append(splits.Part(p.amount - back, _Intent.other, p.pot_id, account_id=p.account_id))
    with atomic(db):
        splits.split_transaction(db, user_id, txn.id, out)
        if db.get(Loan, loan.id) is None:
            raise InvalidOperation("This payment is the loan it would repay. Send it back to Review first")
        repay(db, user_id, loan, owed, txn.occurred_at, txn.id, pot_id=pot_id)
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


def hide_old_loans(db: Session, user_id: int, only: set[int] | None = None) -> int:
    """Clear old loan sorts from the Loans page without touching them: they stay sorted as they are
    (not sent back to Review, not turned into loans). `only` limits it to those transactions."""
    ids = {b_id for b in balances(db, user_id) for b_id in b.transaction_ids}
    if only is not None:
        ids &= only
    with atomic(db):
        for t in db.scalars(select(Transaction).where(Transaction.user_id == user_id, Transaction.id.in_(ids))):
            t.old_loan_hidden = True
    return len(ids)


def adopt_sorted_loans(db: Session, user_id: int, only: set[int] | None = None,
                       person: str | None = None, person_id: int | None = None) -> tuple[int, int, int]:
    """Turn loan transactions sorted before REQ-LON-09 into registered loans, oldest first.

    Money out sorted as a loan becomes a loan you gave. Money in sorted as "loan repaid" is added as a
    repayment to that person's oldest open loan it fits; if none fits it is left for the user to
    re-sort with details. Run only when the user asks. `only` limits it to those transactions (one
    person's row). `person` / `person_id` say who they are with, instead of the payee name on the
    transaction (which is often a full bank name, or a shop). A repayment with no loan to go on goes back to
    Review. Returns (loans created, repayments, left).
    """
    who: Person | None = None
    if person_id is not None:
        who = _owned(db, Person, person_id, user_id)
    elif person and person.strip():
        with atomic(db):
            who = person_for(db, user_id, person)
    from app.services.suggest import _same_person
    rows = [t for t in db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.intent.in_([Intent.loan_given, Intent.loan_repayment]),
        Transaction.old_loan_hidden.is_(False),
    ).order_by(Transaction.occurred_at, Transaction.id))]
    linked = _linked_txns(db, user_id)
    created = repaid = 0
    back: list[int] = []
    with atomic(db):
        for t in rows:
            if t.id in linked or t.parent_id in linked or (only is not None and t.id not in only):
                continue
            amount = t.amount - (t.fee or 0)
            if t.direction == Direction.debit:
                adopted = Loan(user_id=user_id, direction=LoanDirection.lent,
                               person=(who.name if who else t.counterparty or "Someone")[:120],
                               principal=amount, started_at=t.occurred_at, pot_id=t.pot_id,
                               counterparty_id=t.counterparty_id, transaction_id=t.id)
                _set_person(db, user_id, adopted, adopted.person)
                db.add(adopted)
                db.flush()
                created += 1
                continue
            mine = [x for x in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.direction == LoanDirection.lent)
                                          .order_by(Loan.started_at))
                    if (x.person_id == who.id if who else _same_person(x, t))
                    and x.principal - sum(p.amount for p in x.payments) > 0]
            # the oldest open loan it fits; failing that, the newest one (any extra shows as owed back)
            target = next((x for x in mine if amount <= x.principal - sum(p.amount for p in x.payments)),
                          mine[-1] if mine else None)
            if target is None:
                back.append(t.id)
                continue
            repay(db, user_id, target, amount, t.occurred_at, t.id)
            db.flush()
            repaid += 1
    left = len(back)
    if back:
        try:
            _send_back(db, user_id, _sortable_back(db, user_id, back))
        except _ledger.LedgerError:
            db.rollback()  # a pot can't give the money back: they stay listed for the user to sort out
    return created, repaid, left
