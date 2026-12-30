"""Transactions, imports and the review inbox (SRS 4.4, 4.6)."""
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from sqlalchemy import func

from app.models import Counterparty, Intent, Loan, LoanPayment, ReviewItem, Transaction, TxnStatus, User
from app.money import to_paisa, to_pkr
from app.schemas import (
    AssignIn, SplitIn, SplitPartOut, TransferSortIn, LoanSortIn, LoanSortOut, PotMoveIn, TransferPendingOut, TransferPotsIn, CounterpartyOut, CounterpartyPatch, EmailIn, EmailResult, ImportIn, MergeIn, ImportResult, PotShareIn, ReviewOut, SuggestionOut, TransactionCreated, TransactionIn, TransactionOut,
)
from app import forwarding
from app.services import counterparties, imports, ingest, labels, ledger, loans, notify, rules, splits, suggest

router = APIRouter(tags=["transactions"])
LOCAL_TZ = ZoneInfo("Asia/Karachi")


def part_outs(db: Session, parent_ids: list[int]) -> dict[int, list[SplitPartOut]]:
    """The parts of each split payment, with the loan a repayment part went to."""
    if not parent_ids:
        return {}
    rows = list(db.scalars(select(Transaction).where(Transaction.parent_id.in_(parent_ids)).order_by(Transaction.id)))
    pays = {p.transaction_id: p for p in db.scalars(select(LoanPayment).where(
        LoanPayment.transaction_id.in_([r.id for r in rows]))) } if rows else {}
    names = {l.id: l.person for l in db.scalars(select(Loan).where(Loan.id.in_([p.loan_id for p in pays.values()])))} if pays else {}
    # Who a loan is with when it hangs on the payment itself, because several pots paid for it (REQ-REV-15)
    who: dict[int, str] = dict(db.execute(select(Loan.transaction_id, Loan.person).where(Loan.transaction_id.in_(parent_ids))).all())
    for col in (LoanPayment.transaction_id, LoanPayment.settlement_txn_id):
        who |= dict(db.execute(select(col, Loan.person).join(Loan, Loan.id == LoanPayment.loan_id).where(col.in_(parent_ids))).all())
    out: dict[int, list[SplitPartOut]] = {}
    for r in rows:
        pay = pays.get(r.id)
        out.setdefault(r.parent_id, []).append(SplitPartOut(
            id=r.id, amount=to_pkr(r.amount), intent=r.intent, pot_id=r.pot_id, account_id=r.account_id,
            loan_id=pay.loan_id if pay else None, loan_person=names.get(pay.loan_id) if pay
            else who.get(r.parent_id) if r.intent in LOAN_INTENTS else None))
    return out


def txn_out(t: Transaction, parts: list[SplitPartOut] | None = None) -> TransactionOut:
    return TransactionOut(parts=parts or [], id=t.id, account_id=t.account_id, amount=to_pkr(t.amount), direction=t.direction,
                          occurred_at=t.occurred_at, counterparty=t.counterparty, source=t.source,
                          status=t.status, intent=t.intent, pot_id=t.pot_id, fee=to_pkr(t.fee or 0),
                          category=t.category, counterparty_id=t.counterparty_id, related_txn_id=t.related_txn_id,
                          rule_id=t.rule_id, pot_move_pending=t.pot_move_pending,
                          auto_sorted=bool(t.auto_sorted), label_id=t.label_id)


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(status_: TxnStatus | None = Query(None, alias="status"), limit: int = Query(100, le=500),
                      offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Read-only: unanswered suggestions are applied by the scheduler's /internal/poll-inbox run (every minute)
    # and, in "unsure" mode, as each alert arrives, so listing never writes to the ledger.
    q = select(Transaction).where(Transaction.user_id == user.id, Transaction.parent_id.is_(None))
    if status_:
        q = q.where(Transaction.status == status_)
    else:
        q = q.where(Transaction.status != TxnStatus.discarded)
    q = q.order_by(Transaction.occurred_at.desc(), Transaction.id.desc()).limit(limit).offset(offset)
    rows = list(db.scalars(q))
    parts = part_outs(db, [t.id for t in rows if t.status == TxnStatus.assigned])
    return [txn_out(t, parts.get(t.id)) for t in rows]


def _shares(pots: list[PotShareIn] | None) -> list[tuple[int, int]] | None:
    """What each pot pays, when several pay together (REQ-REV-15)."""
    if not pots:
        return None
    try:
        return [(p.pot_id, to_paisa(p.amount)) for p in pots]
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter each amount as a number") from exc


@router.post("/transactions/{txn_id}/split", response_model=TransactionOut, tags=["review"])
def split(txn_id: int, body: SplitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sort one payment into several parts, each with its own pot (and loan, for a repayment)."""
    try:
        parts = [splits.Part(amount=to_paisa(p.amount), intent=p.intent, pot_id=p.pot_id, loan_id=p.loan_id,
                             account_id=p.account_id, person=(p.person or '').strip() or None)
                 for p in body.parts]
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter each amount as a number") from exc
    t = splits.split_transaction(db, user.id, txn_id, parts, operation_id=body.operation_id)
    from app.services import peers
    peers.push(db, user.id)  # a repayment part reaches a linked person's Tally (REQ-P2P-03)
    return txn_out(t, part_outs(db, [t.id]).get(t.id))


@router.post("/transactions", response_model=TransactionCreated, status_code=201)
def create_transaction(body: TransactionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Manually record a transaction (also used for cash)."""
    when = body.occurred_at if body.occurred_at.tzinfo else body.occurred_at.replace(tzinfo=LOCAL_TZ)
    t, created = ledger.record_transaction(
        db, user.id, body.account_id, body.paisa, body.direction, when, counterparty=body.counterparty,
        source="manual", external_ref=body.external_ref, operation_id=body.operation_id,
    )
    if created and body.label_id is not None:
        labels.set_label(db, user.id, t.id, body.label_id)
    if created:
        rules.apply(db, user.id, t)
    return TransactionCreated(transaction=txn_out(t), duplicate=not created)


LOAN_INTENTS = {Intent.loan_given, Intent.loan_repayment}


def _no_loans_here(intent: Intent) -> None:
    """Loans are sorted through /transactions/{id}/loan, which records the loan itself (REQ-LON-09)."""
    if intent in LOAN_INTENTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Sort loans with their details (who, and whether it is new or a repayment)")


@router.post("/transactions/{txn_id}/loan", response_model=LoanSortOut, tags=["loans"])
def sort_as_loan(txn_id: int, body: LoanSortIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sort a transaction as a loan and record it on the Loans page in the same step (REQ-LON-09)."""
    due = body.due_at if body.due_at is None or body.due_at.tzinfo else body.due_at.replace(tzinfo=LOCAL_TZ)
    v = loans.sort_as_loan(db, user.id, txn_id, action=loans.LoanAction(body.action), pot_id=body.pot_id,
                           loan_id=body.loan_id, person=body.person, due_at=due, note=body.note,
                           person_id=body.person_id, kind=body.kind,
                           keep_extra=body.extra == "keep", extra_pot_id=body.extra_pot_id,
                           shares=_shares(body.pots))
    from app.routers.loans import loan_out
    from app.services import peers
    peers.push(db, user.id)
    db.refresh(v.loan)
    return LoanSortOut(transaction=txn_out(db.get(Transaction, txn_id)), loan=loan_out(v))


@router.post("/transactions/{txn_id}/transfer", response_model=TransactionOut, tags=["review"])
def sort_as_transfer(txn_id: int, body: TransferSortIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Sort as a transfer between own accounts, with both sides: links the other side if Tally has it,
    otherwise adds it to the chosen account (REQ-CPY-09)."""
    return txn_out(ledger.complete_transfer(db, user.id, txn_id, body.other_account_id))


@router.get("/transfers/suspected", tags=["review"])
def transfers_counted_as_spending(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pairs that look like a transfer between the user's own accounts but are counted as spending,
    income or other, so their stats are off. The user confirms each one."""
    return [{"out": txn_out(o), "in": txn_out(i)} for o, i in ledger.suspected_transfers(db, user.id)]


@router.post("/transfers/link", response_model=TransactionOut, tags=["review"])
def link_transfer(out_id: int = Body(...), in_id: int = Body(...), user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Count two transactions as one transfer between the user's own accounts (undoing how each was sorted)."""
    return txn_out(ledger.link_as_transfer(db, user.id, out_id, in_id))


@router.get("/transfers/unpaired", response_model=list[TransactionOut], tags=["review"])
def transfers_missing_other_side(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Own transfers recorded with only one side (before REQ-CPY-09), for the user to complete."""
    return [txn_out(t) for t in ledger.unpaired_transfers(db, user.id)]


@router.post("/transactions/{txn_id}/assign", response_model=TransactionOut)
def assign(txn_id: int, body: AssignIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _no_loans_here(body.intent)
    if body.intent == Intent.own_transfer:  # never one-sided: needs its other side (REQ-CPY-09)
        return txn_out(ledger.complete_transfer(db, user.id, txn_id))
    shares = _shares(body.pots)
    if shares:
        t = splits.pay_from_pots(db, user.id, txn_id, body.intent, shares, operation_id=body.operation_id)
    else:
        t = ledger.assign_transaction(db, user.id, txn_id, body.intent, body.pot_id,
                                      operation_id=body.operation_id, to_account_id=body.account_id)
    if body.label_id is not None:   # after sorting, so a refused sort leaves the label alone too
        t = labels.set_label(db, user.id, txn_id, body.label_id)
    return txn_out(t, part_outs(db, [t.id]).get(t.id) if shares else None)


@router.post("/transactions/{txn_id}/discard", response_model=TransactionOut, tags=["review"])
def discard(txn_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Remove a transaction from Review (a duplicate, a test, not a real payment). Its money is taken
    back off the account; it can be restored."""
    return txn_out(ledger.discard_transaction(db, user.id, txn_id))


@router.post("/transactions/{txn_id}/restore", response_model=TransactionOut, tags=["review"])
def restore(txn_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return txn_out(ledger.restore_transaction(db, user.id, txn_id))


@router.post("/transactions/{txn_id}/unassign", response_model=TransactionOut)
def unassign(txn_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(Transaction, txn_id)
    if t is not None and t.user_id == user.id:
        ledger.check_unsort_cover(db, user.id, t)  # never leaves a pot below zero (see check_unsort_cover)
    return txn_out(ledger.unassign_transaction(db, user.id, txn_id))


@router.post("/transactions/{txn_id}/reassign", response_model=TransactionOut)
def reassign(txn_id: int, body: AssignIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _no_loans_here(body.intent)
    if body.intent == Intent.own_transfer:
        t = db.get(Transaction, txn_id)
        if t is not None and t.user_id == user.id and t.intent == Intent.own_transfer and t.related_txn_id:
            return txn_out(t)  # already a complete transfer: nothing to change
        return txn_out(ledger.complete_transfer(db, user.id, txn_id))
    if (shares := _shares(body.pots)):
        t = splits.pay_from_pots(db, user.id, txn_id, body.intent, shares, operation_id=body.operation_id)
        return txn_out(t, part_outs(db, [t.id]).get(t.id))
    return txn_out(ledger.reassign_transaction(db, user.id, txn_id, body.intent, body.pot_id))


@router.post("/imports/records", response_model=ImportResult)
def import_json(body: ImportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = imports.import_records(db, user.id, body.records, source="json")
    return ImportResult(**s.__dict__)


@router.post("/imports/csv", response_model=ImportResult)
def import_csv(text: str = Body(..., media_type="text/csv"), user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    """Upload CSV with header: date,amount,direction,account,counterparty,reference (REQ-IMP-06)."""
    try:
        records = imports.parse_csv(text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    s = imports.import_records(db, user.id, records, source="csv")
    return ImportResult(**s.__dict__)


@router.get("/review", response_model=list[ReviewOut])
def review_inbox(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Items that could not be posted. Pending transactions are listed via /transactions?status=pending."""
    rows = db.scalars(select(ReviewItem).where(ReviewItem.user_id == user.id, ReviewItem.resolved.is_(False))
                      .order_by(ReviewItem.created_at))
    return [ReviewOut(id=r.id, reason=r.reason, detail=r.detail, created_at=r.created_at,
                      has_email=bool(r.raw_text)) for r in rows]


@router.get("/review/{item_id}/email")
def review_email(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The kept copy of an email Tally couldn't read, so the user can read it here (REQ-ING-15)."""
    item = db.get(ReviewItem, item_id)
    if item is None or item.user_id != user.id or item.resolved or not item.raw_text:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No email kept for this item")
    text = item.raw_text
    if "<" in text and ">" in text:  # older items kept the HTML: show it as text
        from app.parsers.base import html_to_text
        text = "\n".join(line.strip() for line in html_to_text(text).splitlines() if line.strip())
    return {"text": text}


@router.post("/review/{item_id}/resolve", status_code=204)
def resolve(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Mark handled and delete the raw content (REQ-ING-06)."""
    item = db.get(ReviewItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review item not found")
    with ledger.atomic(db):
        item.resolved, item.raw_text = True, None


@router.post("/imports/email", response_model=EmailResult)
def import_email(body: EmailIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Paste one Meezan, NayaPay or Askari alert email. The forwarding worker will call the same pipeline.

    Login alerts and failed payments are ignored; emails with OTPs or passwords are discarded unstored.
    """
    r = ingest.ingest_email(db, user, body.sender, body.subject, body.body)
    notify.after_alert(db, user.id, r)
    db.commit()
    return EmailResult(outcome=r.outcome.value, detail=r.detail, transaction_id=r.transaction_id,
                       paired_with=r.paired_with)


def _cp_out(db: Session, c: Counterparty) -> CounterpartyOut:
    n = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.counterparty_id == c.id))
    return CounterpartyOut(id=c.id, display_name=c.display_name, kind=c.kind, institution=c.institution,
                           account_last_digits=c.account_last_digits, is_self=c.is_self, notes=c.notes,
                           transactions=n)


@router.get("/counterparties", response_model=list[CounterpartyOut], tags=["counterparties"])
def list_counterparties(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Counterparty).where(Counterparty.user_id == user.id).order_by(Counterparty.display_name))
    return [_cp_out(db, c) for c in rows]


@router.patch("/counterparties/{cp_id}", response_model=CounterpartyOut, tags=["counterparties"])
def update_counterparty(cp_id: int, body: CounterpartyPatch, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    """Rename, mark as yourself (enables automatic own-transfer pairing) or add a note like 'roommate'."""
    c = counterparties.update(db, user.id, cp_id, display_name=body.display_name, is_self=body.is_self,
                              kind=body.kind, notes=body.notes)
    return _cp_out(db, c)


@router.post("/counterparties/{cp_id}/merge", response_model=CounterpartyOut, tags=["counterparties"])
def merge_counterparty(cp_id: int, body: MergeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _cp_out(db, counterparties.merge(db, user.id, cp_id, body.merge_id))


@router.get("/settings/forwarding-filters", tags=["settings"])
def forwarding_filters(user: User = Depends(current_user), db: Session = Depends(get_db),
                       settings: Settings = Depends(get_settings)):
    """Gmail filters for the banks this user has accounts at (all supported banks if none yet), as
    queries to paste and as one file for Gmail's "Import filters" that sets them all up at once."""
    from app.models import Account
    from app.services import mailbox
    mine = {a.institution for a in db.scalars(select(Account).where(Account.user_id == user.id)) if a.institution}
    banks = [b for b in forwarding.FILTERS if b in mine] or list(forwarding.FILTERS)
    address = mailbox.address_for(mailbox.get_or_create(db, user.id).token, settings.inbox_address)
    return {"filters": {b: forwarding.FILTERS[b] for b in banks}, "steps": forwarding.STEPS,
            "import_xml": forwarding.import_xml(banks, address)}


@router.get("/suggestions", response_model=list[SuggestionOut], tags=["review"])
def suggestions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A suggested intent and pot for each Pending transaction, with the earlier transactions it is based on.
    Read-only: apply one with POST /transactions/{id}/assign (REQ-SUG-04)."""
    if (user.sort_mode or "ask") == "off":  # REQ-SUG-09: the user sorts everything by hand
        return []
    return [SuggestionOut(**vars(s)) for s in suggest.suggest_pending(db, user.id)]


# ---------------------------------------------------------------- own transfers: which pots moved (REQ-CPY-06/07)
@router.get("/transfers/pending-pots", response_model=list[TransferPendingOut], tags=["review"])
def transfers_needing_pots(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Own transfers between accounts that hold pots, waiting for the user to say which pots moved."""
    rows = db.scalars(select(Transaction).where(Transaction.user_id == user.id,
                                                Transaction.pot_move_pending.is_(True))
                      .order_by(Transaction.occurred_at.desc()))
    out = []
    for t in rows:
        other = db.get(Transaction, t.related_txn_id)
        if other is None:
            continue
        s = ledger.suggest_transfer_pots(db, user.id, t.id)
        out.append(TransferPendingOut(
            transaction_id=t.id, amount=to_pkr(other.amount), occurred_at=t.occurred_at,
            from_account_id=t.account_id, to_account_id=other.account_id,
            suggestion=PotMoveIn(from_pot=s.from_pot, to_pot=s.to_pot, amount=to_pkr(s.amount)) if s else None))
    return out


@router.post("/transactions/{txn_id}/transfer-pots", response_model=TransactionOut, tags=["review"])
def move_transfer_pots(txn_id: int, body: TransferPotsIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    moves = [ledger.PotMove(m.from_pot, m.to_pot, to_paisa(m.amount)) for m in body.moves]
    ledger.move_transfer_pots(db, user.id, txn_id, moves, confirm_protected=body.confirm_protected,
                              operation_id=body.operation_id)
    return txn_out(db.get(Transaction, txn_id))


@router.delete("/transactions/{txn_id}/transfer-pots", response_model=TransactionOut, tags=["review"])
def undo_transfer_pots(txn_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ledger.undo_transfer_pots(db, user.id, txn_id)
    return txn_out(db.get(Transaction, txn_id))
