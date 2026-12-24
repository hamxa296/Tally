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
from app.services import features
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
    loan_id: int | None = None       # a loan this probably repays (REQ-LON-10)
    loan_action: str | None = None   # "repay" when loan_id is set; "settle" when person_id is set
    person_id: int | None = None     # settle: everything open with this person (REQ-LON-14)


class Suggester(Protocol):
    name: str

    def suggest(self, txn: Transaction, history: list[Transaction], pots: dict[int, Pot]) -> Suggestion | None: ...


def _when(t: Transaction):
    """UTC-naive time for sorting (SQLite returns naive datetimes, new objects are aware)."""
    d = t.occurred_at
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def _norm(name: str | None) -> str:
    return " ".join((name or "").casefold().split())


def _usable(pot_id: int | None, pots: dict[int, Pot]) -> bool:
    if pot_id is None:
        return True   # transfers and reversals have no pot
    p = pots.get(pot_id)
    return p is not None and not p.archived and p.kind != PotKind.pending


class PayeeBaseline:
    """Same counterparty, same direction -> the intent and pot used most often before."""
    name = "payee_baseline"

    def suggest(self, txn, history, pots):
        key_id, key_name = txn.counterparty_id, _norm(txn.counterparty)
        if key_id is None and not key_name:
            return None
        same = [h for h in history if h.direction == txn.direction and (
            (key_id is not None and h.counterparty_id == key_id) or (key_name and _norm(h.counterparty) == key_name))
            and _usable(h.pot_id, pots)]   # a pot since archived can't be suggested; the next best can
        if not same:
            return None
        votes = Counter((h.intent, h.pot_id) for h in same)   # newest first, so ties go to the latest
        (intent, pot_id), n = votes.most_common(1)[0]
        recent = sorted(same, key=_when, reverse=True)[:2]
        if len(recent) == 2 and (recent[0].intent, recent[0].pot_id) == (recent[1].intent, recent[1].pot_id) \
                and (recent[0].intent, recent[0].pot_id) != (intent, pot_id):
            # The habit changed (this payee moved to a new pot): the last two sorts agree, so follow them
            # instead of an old majority that would keep suggesting the old pot forever.
            intent, pot_id = recent[0].intent, recent[0].pot_id
            n = votes[(intent, pot_id)]
        evidence = [h.id for h in sorted(same, key=_when, reverse=True)
                    if (h.intent, h.pot_id) == (intent, pot_id)][:MAX_EVIDENCE]
        who = txn.counterparty or "this payee"
        where = pots[pot_id].name if pot_id in pots else intent.value.replace("_", " ")
        times = "once" if n == 1 else f"{n} times"
        return Suggestion(txn.id, intent, pot_id, f"You put {who} in {where} {times} before.",
                          evidence, round(n / len(same), 2), self.name)


class NaiveBayes:
    """ML classifier candidate (SC-01): multinomial naive Bayes over simple features, in pure Python so it
    costs almost nothing on a serverless function. Learns from the user's own confirmed history at
    request time (no stored model), so it also covers payees the baseline has never seen."""
    name = "naive_bayes"
    MIN_HISTORY = 10
    MIN_PROB = 0.6

    def __init__(self):
        self._cache: dict = {}

    def _model(self, history, direction):
        """Train once per (history list, direction) and reuse for every pending transaction in the request."""
        key = (id(history), len(history), direction)
        if key not in self._cache:
            same_dir = [h for h in history if h.direction == direction]
            if len(same_dir) < self.MIN_HISTORY:
                self._cache[key] = None
            else:
                hf, labels, feats, vocab = {}, Counter(), {}, set()
                for h in same_dir:
                    f = self.features(h)
                    hf[h.id] = set(f)
                    lab = (h.intent, h.pot_id)
                    labels[lab] += 1
                    c = feats.setdefault(lab, Counter())
                    c.update(f)
                    vocab.update(f)
                self._cache = {k: v for k, v in self._cache.items() if k[0] == id(history)}  # drop stale
                self._cache[key] = (same_dir, hf, labels, feats, vocab)
        return self._cache[key]

    @staticmethod
    def features(t: Transaction) -> list[str]:
        words = [w for w in _norm(t.counterparty).replace("-", " ").split() if len(w) > 1 and not w.isdigit()]
        f = [f"w:{w}" for w in words] or ["w:<none>"]
        f.append(f"amt:{max(0, t.amount).bit_length()}")      # log2 amount bucket
        f.append(f"src:{t.source}")
        f.append(f"acct:{t.account_id}")
        f += [f"cat:{w}" for w in _norm(t.category).split()]
        return f

    def suggest(self, txn, history, pots):
        import math
        model = self._model(history, txn.direction)
        if model is None:
            return None
        same_dir, hf, labels, feats, vocab = model
        x = self.features(txn)
        if not any(f in vocab for f in x if f.startswith("w:")):
            return None  # nothing known about this payee's words: don't guess from amount alone
        total, v = sum(labels.values()), len(vocab) + 1
        scores = {}
        for lab, n in labels.items():
            c, denom = feats[lab], sum(feats[lab].values()) + v
            scores[lab] = math.log(n / total) + sum(math.log((c[f] + 1) / denom) for f in x)
        m = max(scores.values())
        probs = {k: math.exp(s - m) for k, s in scores.items()}
        z = sum(probs.values())
        (intent, pot_id), p = max(((k, q / z) for k, q in probs.items()), key=lambda kv: kv[1])
        if p < self.MIN_PROB:
            return None
        xw = {f for f in x if f.startswith("w:")}
        support = sorted((h for h in same_dir if (h.intent, h.pot_id) == (intent, pot_id)),
                         key=lambda h: (len(xw & hf[h.id]), _when(h)), reverse=True)
        evidence = [h.id for h in support if xw & hf[h.id]][:MAX_EVIDENCE]
        if not evidence:
            return None
        examples = ", ".join(dict.fromkeys(h.counterparty for h in support[:3] if h.counterparty))
        where = pots[pot_id].name if pot_id in pots else intent.value.replace("_", " ")
        return Suggestion(txn.id, intent, pot_id, f"Similar to {examples}, which you put in {where}.",
                          evidence, round(p, 2), self.name)


class Combined:
    """Production default: the exact-payee baseline when it has an answer, else the classifier."""
    name = "baseline+nb"

    def __init__(self):
        self.parts = (PayeeBaseline(), NaiveBayes())

    def suggest(self, txn, history, pots):
        for p in self.parts:
            s = p.suggest(txn, history, pots)
            if s is not None:
                return s
        return None


def history_for(db: Session, user_id: int, limit: int = 2000) -> list[Transaction]:
    """The user's own confirmed transactions only (REQ-SUG-02); newest first."""
    return list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.assigned, Transaction.intent.is_not(None),
        Transaction.parent_id.is_(None),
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


_KIND_WORDS = {Intent.purchase: "spending", Intent.income: "money in", Intent.other: "something else",
               Intent.loan_given: "a loan", Intent.loan_repayment: "a loan paid back"}


def _without_pots(s: Suggestion, txn: Transaction, pots: dict[int, Pot]) -> Suggestion:
    """The same guess for a Tally with no pots: what kind of payment it was, with nothing to choose or
    explain about where it went. The money stays in the one place it all sits."""
    if s.pot_id is None:
        return s
    s.pot_id = next((p.id for p in pots.values() if p.kind == PotKind.unallocated), None)
    s.explanation = f"You marked {txn.counterparty or 'payments like this'} as {_KIND_WORDS.get(s.intent, 'this')} before."
    return s


def suggest_pending(db: Session, user_id: int, suggester: Suggester | None = None) -> list[Suggestion]:
    suggester = suggester or Combined()
    pending = list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending)))
    if not pending:
        return []
    on = features.of_id(db, user_id)
    history = history_for(db, user_id)
    if features.LOANS not in on:   # an old loan is no reason to suggest one to somebody who hid loans
        history = [h for h in history if h.intent not in LOAN_INTENTS]
    ids = {h.id for h in history}
    pots = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    out = []
    open_loans = _open_loans(db, user_id) if features.LOANS in on else []
    for t in pending:
        if (ls := loan_repayment_guess(t, open_loans)) is not None:
            out.append(ls)
            continue
        try:
            s = suggester.suggest(t, history, pots)
        except Exception:  # noqa: BLE001 - a broken model must never block review (REQ-SUG-03)
            s = None
        if s is not None and features.POTS not in on:
            s = _without_pots(s, t, pots)
        if s is not None and (s := validate(s, t, ids, pots)) is not None:
            out.append(s)
    return out



# ---------------------------------------------------------------- loan repayment guesses (REQ-LON-10)
def _words(name: str | None) -> set[str]:
    return {w for w in "".join(c if c.isalnum() else " " for c in (name or "").casefold()).split() if len(w) > 1}


def _open_loans(db: Session, user_id: int):
    from app.models import Loan
    loans = []
    for x in db.scalars(select(Loan).where(Loan.user_id == user_id).order_by(Loan.started_at)):
        owed = x.principal - sum(p.amount for p in x.payments)
        if owed > 0:
            loans.append((x, owed))
    return loans


# Words that mark a payee as a shop or company, not a person: "Ali Store" is not Ali.
_BUSINESS = {
    "store", "stores", "shop", "mart", "traders", "trader", "enterprises", "enterprise", "pvt", "ltd", "limited",
    "co", "company", "corp", "inc", "llc", "restaurant", "cafe", "hotel", "bakery", "bakers", "sweets", "pharmacy",
    "medical", "medicos", "general", "foods", "food", "centre", "center", "services", "electronics", "mobile",
    "mobiles", "communications", "supermarket", "superstore", "karyana", "kiryana", "dhaba", "tikka", "biryani",
    "fuel", "petroleum", "station", "motors", "printers", "photocopy", "books", "stationers", "stationery",
}


ROUND_UP = 100_00  # paisa: how far over what is owed still looks like a rounded-up repayment (or 10%)


def _same_person(loan, txn: Transaction) -> bool:
    if loan.counterparty_id and txn.counterparty_id:
        return loan.counterparty_id == txn.counterparty_id
    a, b = _words(loan.person), _words(txn.counterparty)
    if not (a and b):
        return False
    if a == b:
        return True
    # "Ali" matches "ALI KHAN" from a bank alert, but not a shop that happens to carry the name.
    return (a <= b or b <= a) and not ((a ^ b) & _BUSINESS)


def loan_repayment_guess(txn: Transaction, open_loans) -> Suggestion | None:
    """Money in from someone you lent to, or money out to someone you lent from, is probably a repayment.

    Only a suggestion: it is flagged as a loan, so the user always confirms it (REQ-LON-03, REQ-SUG-05).
    The loan with exactly the amount still owed wins; otherwise the oldest one the amount fits into.
    """
    from app.models import LoanDirection
    want = LoanDirection.lent if txn.direction == Direction.credit else LoanDirection.borrowed
    amount = txn.amount - (txn.fee or 0)
    rs = lambda p: f"Rs {p / 100:,.0f}" if p % 100 == 0 else f"Rs {p / 100:,.2f}"  # noqa: E731
    # First: does it match the overall difference with this person (REQ-LON-14)? Paying Rs 100 when you owe
    # Rs 170 and are owed Rs 70 settles everything, which is more likely than part of the Rs 170.
    people: dict[int, list] = {}
    for x, owed in open_loans:
        if x.person_id is not None and _same_person(x, txn):
            people.setdefault(x.person_id, []).append((x, owed))
    for pid, rows in people.items():
        if len(rows) < 2:
            continue
        mine = sum(o for x, o in rows if x.direction == want)
        theirs = sum(o for x, o in rows if x.direction != want)
        if mine - theirs == amount:
            name = rows[0][0].person
            what = (f"You owe {name} {rs(amount)} overall" if want == LoanDirection.borrowed
                    else f"{name} owes you {rs(amount)} overall")
            return Suggestion(
                transaction_id=txn.id, intent=Intent.loan_repayment if txn.direction == Direction.credit else Intent.loan_given,
                pot_id=next((x.pot_id for x, _ in rows if x.pot_id), None), explanation=what + ". Settles everything.",
                evidence_ids=[], confidence=0.9, provider="loans", flags=["loan"], loan_action="settle", person_id=pid)
    theirs = [(x, owed) for x, owed in open_loans if x.direction == want and _same_person(x, txn)]
    fits = [(x, owed) for x, owed in theirs if amount <= owed]
    # People round up: owing 685 and sending 700 is still that repayment; the 15 extra is then owed back.
    over = [(x, owed) for x, owed in theirs if owed < amount <= owed + max(owed // 10, ROUND_UP)]
    if not (fits or over):
        return None
    exact = [(x, owed) for x, owed in fits if owed == amount]
    loan, owed = (exact or fits or over)[0]
    who = "owes you" if want == LoanDirection.lent else "you owe"
    explanation = (f"{loan.person} {who} {rs(owed)}" if want == LoanDirection.lent else f"You owe {loan.person} {rs(owed)}")
    if amount > owed:
        explanation += (f"; this pays it off with {rs(amount - owed)} extra, which you then owe {loan.person}."
                        if want == LoanDirection.lent else f"; this pays it off with {rs(amount - owed)} extra, which {loan.person} then owes you.")
    else:
        explanation += "; this pays it off in full." if exact else f"; this would leave {rs(owed - amount)}."
    return Suggestion(
        transaction_id=txn.id, intent=Intent.loan_repayment if txn.direction == Direction.credit else Intent.loan_given,
        pot_id=loan.pot_id, explanation=explanation, evidence_ids=[loan.transaction_id] if loan.transaction_id else [],
        confidence=0.9 if exact else 0.7 if amount > owed else 0.6, provider="loans", flags=["loan"], loan_id=loan.id, loan_action="repay")
