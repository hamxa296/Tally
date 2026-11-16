"""Approved categorisation rules (SRS 4.7, REQ-RUL-01..05).

Rules are deterministic and run on every new pending transaction, before any model suggestion.
Safety (REQ-RUL-05): a rule never assigns a loan intent, and never takes money out of a protected
pot; such transactions stay in Review for the user to confirm.
"""
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Account, Actor, Counterparty, Direction, Intent, Pot, PotKind, Rule, Transaction, TxnStatus
from app.services import ledger
from app.services.ledger import InvalidOperation, NotFound

# Loans need their details and transfers need their other side, so a rule can never sort either.
FORBIDDEN_INTENTS = {Intent.loan_given, Intent.loan_repayment, Intent.own_transfer}


def validate(db: Session, user_id: int, rule: Rule) -> None:
    """Raise InvalidOperation if the rule could break a safety rule or points at someone else's data."""
    if rule.intent in FORBIDDEN_INTENTS:
        raise InvalidOperation("Loans and transfers between your accounts need details each time, so they can't be a rule")
    if rule.intent in ledger.NO_POT_INTENTS:
        if rule.pot_id is not None:
            raise InvalidOperation(f"{rule.intent.value} is not assigned to a pot")
    else:
        if rule.pot_id is None:
            raise InvalidOperation("Choose a pot for this rule")
        pot = db.get(Pot, rule.pot_id)
        if pot is None or pot.user_id != user_id:
            raise NotFound("Pot not found")
        if pot.kind == PotKind.pending or pot.archived:
            raise InvalidOperation("Choose an active pot other than Pending")
        if pot.protected and rule.direction != Direction.credit:
            raise InvalidOperation(
                f"{pot.name} is protected, so spending from it always needs your confirmation. "
                "A rule can only put money in (set direction to money in)")
    for model, fid in ((Account, rule.account_id), (Counterparty, rule.counterparty_id)):
        if fid is not None:
            obj = db.get(model, fid)
            if obj is None or obj.user_id != user_id:
                raise NotFound(f"{model.__name__} not found")
    if rule.min_amount is not None and rule.max_amount is not None and rule.min_amount > rule.max_amount:
        raise InvalidOperation("Minimum amount is more than the maximum")
    if not any([rule.counterparty_text, rule.counterparty_id, rule.account_id, rule.source,
                rule.min_amount is not None, rule.max_amount is not None]):
        raise InvalidOperation("A rule needs at least one condition besides direction, such as who it's with")


def matches(rule: Rule, txn: Transaction) -> bool:
    if not rule.enabled:
        return False
    if rule.direction is not None and txn.direction != rule.direction:
        return False
    if rule.account_id is not None and txn.account_id != rule.account_id:
        return False
    if rule.counterparty_id is not None and txn.counterparty_id != rule.counterparty_id:
        return False
    if rule.counterparty_text and rule.counterparty_text.casefold() not in (txn.counterparty or "").casefold():
        return False
    if rule.source:
        if not (txn.source == rule.source or txn.source.startswith(rule.source + ":")):
            return False
    if rule.min_amount is not None and txn.amount < rule.min_amount:
        return False
    if rule.max_amount is not None and txn.amount > rule.max_amount:
        return False
    return True


def ordered(db: Session, user_id: int) -> list[Rule]:
    return list(db.scalars(select(Rule).where(Rule.user_id == user_id).order_by(Rule.priority, Rule.id)))


def apply(db: Session, user_id: int, txn: Transaction, rules: list[Rule] | None = None) -> Rule | None:
    """Sort one pending transaction with the first matching rule. Returns the rule used, if any."""
    if txn.status != TxnStatus.pending:
        return None
    for rule in rules if rules is not None else ordered(db, user_id):
        if not matches(rule, txn):
            continue
        if rule.pot_id is not None:
            pot = db.get(Pot, rule.pot_id)
            # Re-check at apply time: the pot may have become protected or archived since.
            if pot is None or pot.archived or (pot.protected and txn.direction == Direction.debit):
                return None  # leave it for the user (REQ-RUL-05)
            if txn.direction == Direction.debit and ledger.balances(db, user_id).pots.get(pot.id, 0) < txn.amount:
                return None  # the pot can't cover it (REQ-LED-17): leave it in Review
        ledger.assign_transaction(db, user_id, txn.id, rule.intent, rule.pot_id, actor=Actor.rule)
        with ledger.atomic(db):
            txn.rule_id = rule.id
            rule.times_applied += 1
        return rule
    return None


def run_pending(db: Session, user_id: int) -> int:
    """Apply rules to every pending transaction (oldest first). Returns how many were sorted."""
    rules = ordered(db, user_id)
    if not rules:
        return 0
    pending = db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending).order_by(Transaction.occurred_at))
    return sum(1 for t in list(pending) if apply(db, user_id, t, rules))


def next_priority(db: Session, user_id: int) -> int:
    return (db.scalar(select(func.max(Rule.priority)).where(Rule.user_id == user_id)) or 0) + 10


def reorder(db: Session, user_id: int, ids: list[int]) -> None:
    owned = {r.id: r for r in ordered(db, user_id)}
    if sorted(ids) != sorted(owned):
        raise InvalidOperation("Send every rule id exactly once")
    with ledger.atomic(db):
        for i, rid in enumerate(ids):
            owned[rid].priority = (i + 1) * 10


def delete(db: Session, user_id: int, rule_id: int) -> None:
    rule = db.get(Rule, rule_id)
    if rule is None or rule.user_id != user_id:
        raise NotFound("Rule not found")
    with ledger.atomic(db):
        db.execute(update(Transaction).where(Transaction.rule_id == rule_id).values(rule_id=None))
        db.delete(rule)
