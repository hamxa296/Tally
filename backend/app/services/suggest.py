"""Categorisation suggestions (SRS 4.5).

A suggester proposes an intent and a pot for a Pending transaction, with a short explanation and the
IDs of the user's earlier confirmed transactions it relied on. Suggestions are computed on request and
never written to the database (REQ-SUG-04): only the user's confirmation, through the normal
assign endpoint, changes anything.

Providers (SC-01): `PayeeBaseline` is the payee-only baseline every candidate must beat. The ML
classifier and the hosted LLM plug in behind the same `Suggester` interface once TBD-2 is decided;
whatever they return goes through `validate`, so a malformed or invented answer is simply dropped.
"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Direction, Intent, Pot, PotKind, Transaction, TxnStatus
from app.services.ledger import NO_POT_INTENTS

LOAN_INTENTS = {Intent.loan_given, Intent.loan_repayment}
OUT_INTENTS = {Intent.purchase, Intent.own_transfer, Intent.loan_given, Intent.reversal, Intent.other}
IN_INTENTS = {Intent.income, Intent.own_transfer, Intent.loan_repayment, Intent.reversal, Intent.other}
MAX_EVIDENCE = 5


@dataclass
class Suggestion:
    transaction_id: int
    intent: Intent
    pot_id: int | None
    explanation: str
    evidence_ids: list[int]
    confidence: float  # 0..1, share of matching history that agrees
    provider: str
    flags: list[str] = field(default_factory=list)  # reasons the UI must ask before applying


class Suggester(Protocol):
    name: str

    def suggest(self, txn: Transaction, history: list[Transaction], pots: dict[int, Pot]) -> Suggestion | None: ...


def _when(t: Transaction):
    """UTC-naive time for sorting (SQLite returns naive datetimes, new objects are aware)."""
    d = t.occurred_at
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def _norm(name: str | None) -> str:
    return " ".join((name or "").casefold().split())


class PayeeBaseline:
    """Same counterparty, same direction -> the intent and pot used most often before."""
    name = "payee_baseline"

    def suggest(self, txn, history, pots):
        key_id, key_name = txn.counterparty_id, _norm(txn.counterparty)
        if key_id is None and not key_name:
            return None
        same = [h for h in history if h.direction == txn.direction and (
            (key_id is not None and h.counterparty_id == key_id) or (key_name and _norm(h.counterparty) == key_name))]
        if not same:
            return None
        votes = Counter((h.intent, h.pot_id) for h in same)
        (intent, pot_id), n = votes.most_common(1)[0]
        evidence = [h.id for h in sorted(same, key=_when, reverse=True)
                    if (h.intent, h.pot_id) == (intent, pot_id)][:MAX_EVIDENCE]
        who = txn.counterparty or "this payee"
        where = pots[pot_id].name if pot_id in pots else intent.value.replace("_", " ")
        times = "once" if n == 1 else f"{n} times"
        return Suggestion(txn.id, intent, pot_id, f"You put {who} in {where} {times} before.",
                          evidence, round(n / len(same), 2), self.name)


def history_for(db: Session, user_id: int, limit: int = 2000) -> list[Transaction]:
    """The user's own confirmed transactions only (REQ-SUG-02); newest first."""
    return list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.assigned, Transaction.intent.is_not(None),
    ).order_by(Transaction.occurred_at.desc()).limit(limit)))


def validate(s: Suggestion, txn: Transaction, history_ids: set[int], pots: dict[int, Pot]) -> Suggestion | None:
    """Fixed-schema and evidence checks (REQ-SUG-03). Anything wrong -> no suggestion."""
    if s.transaction_id != txn.id or not isinstance(s.intent, Intent):
        return None
    allowed = OUT_INTENTS if txn.direction == Direction.debit else IN_INTENTS
    if s.intent not in allowed:
        return None
    if s.intent in NO_POT_INTENTS:
        if s.pot_id is not None:
            return None
    else:
        pot = pots.get(s.pot_id) if s.pot_id is not None else None
        if pot is None or pot.archived or pot.kind == PotKind.pending:
            return None
    if not s.evidence_ids or not set(s.evidence_ids) <= history_ids or len(s.evidence_ids) > MAX_EVIDENCE:
        return None
    if not isinstance(s.explanation, str) or not s.explanation.strip() or len(s.explanation) > 300:
        return None
    # REQ-SUG-05: always ask for loans, protected pots and anything with thin history.
    flags = []
    if s.intent in LOAN_INTENTS:
        flags.append("loan")
    if s.pot_id is not None and pots[s.pot_id].protected:
        flags.append("protected_pot")
    if len(s.evidence_ids) < 2:
        flags.append("little_history")
    s.flags = flags
    return s


def suggest_pending(db: Session, user_id: int, suggester: Suggester | None = None) -> list[Suggestion]:
    suggester = suggester or PayeeBaseline()
    pending = list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending)))
    if not pending:
        return []
    history = history_for(db, user_id)
    ids = {h.id for h in history}
    pots = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    out = []
    for t in pending:
        try:
            s = suggester.suggest(t, history, pots)
        except Exception:  # noqa: BLE001 - a broken model must never block review (REQ-SUG-03)
            s = None
        if s is not None and (s := validate(s, t, ids, pots)) is not None:
            out.append(s)
    return out
