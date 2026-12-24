"""Changes Ask Tally can make for the user, and how each one is put back (REQ-AI-15, -16).

The model only says what it wants done and to what ("unsort", {"payee": "Imtiaz", "last": true}). This
module finds the real rows, works out one Change with ids, carries it out through the same services (and
checks) as the buttons in the app, and writes down the steps that undo it.

The rule for doing something without asking first is one line: Tally must be able to put it back exactly.
What it can't put back, what another person would see, protected money and big batches wait for a yes
(`ask` on the draft says why).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (AccountMove, AssistantAction, Commitment, Counterparty, Direction, Intent, JournalEntry, Label,
                        LimitPeriod, Loan, LoanPayment, Person, Pot, PotKind, Posting, Rule, SpendingLimit, Transaction,
                        TxnStatus, User)
from app.money import to_paisa, to_pkr
from app.services import assistant as A
from app.services import bills, budget, describe, features, labels, ledger, loans, moves, peers, rules, splits
from app.services.ledger import InvalidOperation, NotFound, atomic

MANY = 5          # more payments than this in one go: ask first
MAX_TARGETS = 40
LOAN_INTENTS = {Intent.loan_given, Intent.loan_repayment}
PAGES = {"home": "/", "review": "/review", "pots": "/pots", "loans": "/loans", "accounts": "/accounts",
         "transactions": "/transactions", "plan": "/plan", "bills": "/plan", "limits": "/plan", "spending": "/summaries",
         "rules": "/rules", "settings": "/settings", "afford": "/afford", "notifications": "/notifications"}


@dataclass
class Change:
    """One change with everything already worked out to ids, so confirming it later does exactly this."""
    do: str
    ids: list[int] = field(default_factory=list)       # transactions
    items: list[dict] = field(default_factory=list)    # sort: [{"id": n, "parts": [PlanPart, ...]}]
    pot_id: int | None = None
    account_id: int | None = None
    label_id: int | None = None
    person_id: int | None = None
    loan_id: int | None = None
    bill_id: int | None = None
    limit_id: int | None = None
    rule_id: int | None = None
    move_id: int | None = None
    name: str | None = None
    note: str | None = None
    amount: str | None = None
    date: str | None = None
    day: int | None = None
    period: str | None = None
    repeat: str | None = None
    on: bool | None = None


@dataclass
class Planned:
    drafts: list = field(default_factory=list)     # A.Draft(kind="change"), to do or to confirm
    choices: list = field(default_factory=list)    # one of these, the user has to say which
    say: str | None = None                         # why nothing could be planned, or what is missing
    about: list[int] = field(default_factory=list) # the payments `say` is about, so "make it Mess" can follow


@dataclass
class Outcome:
    text: str
    rows: list[AssistantAction] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def undoable(self) -> bool:
        return bool(self.rows) and all(r.undo for r in self.rows)


def _draft(title: str, detail: str | None = None, ask: str | None = None, **change) -> "A.Draft":
    c = Change(**change)
    data = {k: v for k, v in asdict(c).items() if v not in (None, [], "")}
    return A.Draft("change", title=title[:200], detail=(detail or None) and detail[:600], ask=ask, change=data)


def _s(a: dict, k: str, n: int = 80) -> str:
    v = a.get(k)
    return " ".join(str(v).split())[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


# ------------------------------------------------------------------ saying what a payment is

def _day(t: Transaction) -> str:
    d = t.occurred_at if t.occurred_at.tzinfo else t.occurred_at.replace(tzinfo=timezone.utc)
    return d.astimezone(A.PKT).strftime("%d %b").lstrip("0")


def name_of(t: Transaction) -> str:
    """PKR 950 to Imtiaz / PKR 500 from Ali / PKR 950 out on 3 Dec."""
    who, out = (t.counterparty or "").strip()[:40], t.direction == Direction.debit
    if who:
        return f"{A._money(t.amount)} {'to' if out else 'from'} {who}"
    return f"{A._money(t.amount)} {'out' if out else 'in'} on {_day(t)}"


def where_of(ctx: "A._Ctx", t: Transaction) -> str:
    """How it is sorted now, for a row the user picks from: "3 Dec · Meezan · in Mess · Food"."""
    pots = {p.id: p.name for p in ctx.pots}
    bits = [_day(t), next((a.name for a in ctx.accounts if a.id == t.account_id), "")]
    if t.status == TxnStatus.pending:
        bits.append("in Review")
    elif t.status == TxnStatus.discarded:
        bits.append("removed")
    elif t.intent is None:
        bits.append("split")
    elif t.intent == Intent.own_transfer:
        bits.append("transfer")
    elif t.intent in LOAN_INTENTS:
        bits.append("loan")
    elif t.pot_id in pots:
        bits.append(f"in {pots[t.pot_id]}")
    bits.append(next((x.name for x in ctx.labels if x.id == t.label_id), ""))
    return " · ".join(b for b in bits if b)


def _count(n: int) -> str:
    return "1 payment" if n == 1 else f"{n} payments"


# ------------------------------------------------------------------ which payments the user means

@dataclass
class _Found:
    rows: list[Transaction]
    sure: bool                 # the user meant all of these; False: they have to say which one
    say: str | None = None     # a name that isn't in Tally


def _find(db: Session, user_id: int, ctx: "A._Ctx", w, want: str = "any") -> _Found:
    """`want`: sorted | any | discarded. Ids come from what Tally listed; anything else is a description."""
    if isinstance(w, (int, str)) and not isinstance(w, bool):
        raw = str(w).lstrip("#")
        w = {"id": int(raw)} if raw.isdigit() else {"payee": raw}
    if not isinstance(w, dict):
        w = {}
    ids = w.get("ids") if isinstance(w.get("ids"), list) else [w["id"]] if w.get("id") else []
    if ids:
        rows = []
        for i in ids[:MAX_TARGETS]:
            try:
                t = db.get(Transaction, int(str(i).lstrip("#")))
            except ValueError:
                continue
            if t is not None and t.parent_id is not None:
                t = db.get(Transaction, t.parent_id)
            if t is not None and t.user_id == user_id and t not in rows \
                    and (t.status == TxnStatus.discarded) == (want == "discarded"):
                rows.append(t)
        return _Found(rows, True)
    for key, look, have in (("pot", A._pot, [p.name for p in ctx.pots]), ("label", A._label, [x.name for x in ctx.labels]),
                            ("account", A._account, [a.name for a in ctx.accounts])):
        n = _s(w, key)
        # A name Tally doesn't know must never be dropped: "everything in Gym" would become everything.
        if n and look(ctx, n) is None and not (key == "label" and A._no_label(n)):
            return _Found([], False, f"There's no {key} called {n}." + (f" You have {', '.join(have[:6])}." if have else ""))
    crit = {k: w[k] for k in ("amount", "over", "under", "payee", "label", "pot", "account", "period", "direction") if w.get(k)}
    rows, _ = A._search(db, user_id, ctx, crit, discarded=want == "discarded")
    if want == "sorted":
        rows = [t for t in rows if t.status == TxnStatus.assigned]
    try:
        n = int(w.get("count") or 0)
    except (TypeError, ValueError):
        n = 0
    if w.get("last") and n < 1:
        n = 1
    if n:
        return _Found(rows[:min(n, MAX_TARGETS)], True)
    if w.get("all"):
        return _Found(rows[:MAX_TARGETS], True)
    return _Found(rows[:6], len(rows) == 1)


def _nothing(w) -> str:
    bits = []
    if isinstance(w, dict):
        amt = A._amount(w.get("amount"))
        bits = [A._money(to_paisa(amt)) if amt else "", f"to or from {_s(w, 'payee', 40)}" if _s(w, "payee") else ""]
    what = " ".join(b for b in bits if b)
    return f"I couldn't find a payment of {what}." if bits and bits[0] else \
        f"I couldn't find a payment {what}." if what else "I couldn't find that payment."


def _which(found: _Found, make) -> Planned:
    """Several payments fit: one choice for each, and the user says or taps which."""
    rows = []
    for t in found.rows:
        p = make(t)
        if p.drafts:
            rows.append((t, p.drafts[0]))
    if len(rows) == 1:
        return Planned(drafts=[rows[0][1]])
    if not rows:
        return make(found.rows[0])
    return Planned(choices=rows, say="Which one do you mean?")


# ------------------------------------------------------------------ planning

_PART = {"pot": features.POTS, "rule": features.POTS, "moved": features.POTS, "limit": features.PLAN, "bill": features.PLAN,
         "settle": features.LOANS, "loan_edit": features.LOANS, "voice": None}


def plan(db: Session, user: User, ctx: "A._Ctx", act: dict) -> Planned:
    kind = str(act.get("type"))
    fn = _PLANNERS.get(kind)
    if fn is None:
        return Planned()
    off = A.off_note(ctx, _PART.get(kind, features.MONEY))
    return Planned(say=off) if off else fn(db, user, ctx, act)


def _over_payments(db: Session, user: User, ctx: "A._Ctx", act: dict, want: str, one, many) -> Planned:
    """Shared by every action on payments: find them, then plan one, offer a choice, or plan the batch."""
    w = act.get("which", act)
    found = _find(db, user.id, ctx, w, want)
    if found.say:
        return Planned(say=found.say)
    if not found.rows:
        if want == "sorted":   # it exists but there's nothing to undo
            waiting = _find(db, user.id, ctx, w, "any")
            if waiting.rows and waiting.sure and not waiting.say:
                return Planned(say=f"{name_of(waiting.rows[0])} is already in Review.")
        return Planned(say=_nothing(w))
    if not found.sure:
        res = _which(found, lambda t: one(t))
        if res.choices:   # rows the user recognises, with the change behind each
            picks = []
            for t, d in res.choices:
                d.title, d.detail = name_of(t), where_of(ctx, t)
                picks.append(d)
            res.choices = picks
        return res
    if len(found.rows) == 1:
        return one(found.rows[0])
    return many(found.rows)


def _batch_ask(rows: list[Transaction], hard: list[Transaction]) -> str | None:
    if hard:
        return f"{_count(len(hard))} of these can't be put back the way they were."
    return f"That's {_count(len(rows))}." if len(rows) > MANY else None


CANT_RESTORE = "I couldn't put this one back exactly as it is now."


def _hard(db: Session, user_id: int, t: Transaction) -> str | None:
    """Why changing how this payment is sorted needs a yes first; None when it can be put back exactly."""
    shared = _shared_with(db, t)
    if shared:
        return f"It's a loan shared with {shared}, so it changes in their Tally too."
    return None if capture(db, user_id, t) is not None else CANT_RESTORE


def _shared_with(db: Session, t: Transaction) -> str | None:
    ids = [t.id] + [k.id for k in splits.parts_of(db, t)]
    loan = db.scalar(select(Loan).where(Loan.transaction_id.in_(ids), Loan.peer_loan_id.is_not(None)).limit(1))
    if loan is None:
        pay = db.scalar(select(LoanPayment).where(
            (LoanPayment.transaction_id.in_(ids)) | (LoanPayment.settlement_txn_id.in_(ids)),
            LoanPayment.peer_payment_id.is_not(None)).limit(1))
        loan = pay.loan if pay is not None else None
    return loan.person if loan is not None else None


def _titles(rows: list[Transaction]) -> str:
    return "\n".join(f"{name_of(t)} · {_day(t)}" for t in rows[:8]) + (f"\nand {len(rows) - 8} more" if len(rows) > 8 else "")


def _plan_unsort(db, user, ctx, act) -> Planned:
    def one(t):
        return Planned([_draft(f"Send {name_of(t)} back to Review", where_of(ctx, t), _hard(db, user.id, t), do="unsort", ids=[t.id])])

    def many(rows):
        return Planned([_draft(f"Send {_count(len(rows))} back to Review", _titles(rows),
                               _batch_ask(rows, [t for t in rows if _hard(db, user.id, t)]), do="unsort", ids=[t.id for t in rows])])
    return _over_payments(db, user, ctx, act, "sorted", one, many)


def _plan_remove(db, user, ctx, act) -> Planned:
    def one(t):
        return Planned([_draft(f"Remove {name_of(t)}", where_of(ctx, t), _hard(db, user.id, t), do="remove", ids=[t.id])])

    def many(rows):
        return Planned([_draft(f"Remove {_count(len(rows))}", _titles(rows),
                               _batch_ask(rows, [t for t in rows if _hard(db, user.id, t)]), do="remove", ids=[t.id for t in rows])])
    return _over_payments(db, user, ctx, act, "any", one, many)


def _plan_restore(db, user, ctx, act) -> Planned:
    def one(t):
        return Planned([_draft(f"Bring back {name_of(t)}", _day(t), None, do="restore", ids=[t.id])])

    def many(rows):
        return Planned([_draft(f"Bring back {_count(len(rows))}", _titles(rows), _batch_ask(rows, []), do="restore", ids=[t.id for t in rows])])
    return _over_payments(db, user, ctx, act, "discarded", one, many)


def _plan_label(db, user, ctx, act) -> Planned:
    n = _s(act, "label", 40)
    if not n:
        return Planned(say="Which label should I use?")
    clear = A._no_label(n)
    lid = None if clear else A._label(ctx, n)
    new = None if clear or lid is not None else n   # a label that isn't there yet is made on the way
    shown = "" if clear else next((x.name for x in ctx.labels if x.id == lid), n)
    if not new and not clear and not shown:
        return Planned(say="Which label should I use?")

    def title(what):
        return f"Take the label off {what}" if clear else f"Label {what} as {shown}" + (" (a new label)" if new else "")

    def one(t):
        if t.label_id == lid and not new:
            return Planned(say=f"{name_of(t)} " + ("has no label." if clear else f"is already labelled {shown}."))
        return Planned([_draft(title(name_of(t)), where_of(ctx, t), None, do="label", ids=[t.id], label_id=lid, name=new)])

    def many(rows):
        rows = [t for t in rows if t.label_id != lid or new]
        if not rows:
            return Planned(say=f"Those are already labelled {shown}." if shown else "Those have no label already.")
        return Planned([_draft(title(_count(len(rows))), _titles(rows), _batch_ask(rows, []), do="label",
                               ids=[t.id for t in rows], label_id=lid, name=new)])
    return _over_payments(db, user, ctx, act, "any", one, many)


def _sort_spec(db: Session, t: Transaction, act: dict) -> list[dict] | str:
    """The parts to sort this payment into, as describe.build wants them. What the user didn't mention
    stays as it is: "move the 950 to Everyday" keeps it spending, and a loan stays a loan."""
    if isinstance(act.get("parts"), list) and act["parts"]:
        return [p for p in act["parts"] if isinstance(p, dict)]
    out = t.direction == Direction.debit
    kind = _s(act, "as", 20)
    part = {k: act.get(k) for k in ("pot", "label", "person", "account", "claim") if act.get(k)}
    if not kind:
        if t.status == TxnStatus.assigned and t.intent is None:
            return f"{name_of(t)} is split. Say how to sort it as a whole, or ask me to send it back to Review."
        if t.status == TxnStatus.assigned and t.intent == Intent.own_transfer:
            return f"{name_of(t)} is a transfer between your accounts, so it has no pot. Say what it really was."
        if t.status == TxnStatus.assigned and t.intent in LOAN_INTENTS and not part.get("person"):
            loan = db.scalar(select(Loan).where(Loan.transaction_id == t.id))
            pay = db.scalar(select(LoanPayment).where(LoanPayment.transaction_id == t.id))
            if pay is None and loan is None:
                return f"{name_of(t)} is sorted as a loan. Say what it was instead."
            kind, part["person"] = ("repayment", pay.loan.person) if pay else ("lent" if out else "borrowed", loan.person)
        elif part.get("person"):
            kind = "lent" if out else "borrowed"
        elif t.status == TxnStatus.assigned and t.intent == Intent.other:
            kind = "other"
        else:
            kind = "spend" if out else "income"
    return [{"type": kind, **part}]


def _plan_sort(db, user, ctx, act) -> Planned:
    told = [k for k in ("pot", "as", "parts", "person", "account", "label") if act.get(k)]
    only_label = act.get("label") and not any(act.get(k) for k in ("pot", "as", "parts", "person", "account"))
    def build(t):
        spec = _sort_spec(db, t, act)
        if isinstance(spec, str):
            return spec
        allowed = describe.OUT_KINDS if t.direction == Direction.debit else describe.IN_KINDS
        if not any(p.get("type") in allowed for p in spec):
            return f"{name_of(t)} is money {'out' if t.direction == Direction.debit else 'in'}, so it can't be sorted like that."
        if any(p.get("type") in ("lent", "borrowed", "repayment") for p in spec) and (off := A.off_note(ctx, features.LOANS)):
            return off
        for p in spec:   # a pot the user named that isn't there: say so, don't quietly use another
            n = p.get("pot") if ctx.has(features.POTS) else None
            if n and A._pot(ctx, str(n)) is None:
                return f"There's no pot called {str(n)[:40]}. You have {', '.join(x.name for x in ctx.pots[:6]) or 'no pots yet'}."
        keep = t.pot_id if t.status == TxnStatus.assigned else None
        if not ctx.has(features.POTS):
            keep = ctx.unallocated_id
        pl = describe.build(db, user.id, ctx, t, {"parts": spec}, keep)
        return pl

    def ask_for(pl, t):
        if "parts" in pl.missing or "amounts" in pl.missing:
            return pl.reply or "Tell me how to split it and I'll do it."
        if "person" in pl.missing:
            return f"Who was {name_of(t)} with?"
        if "loan" in pl.missing:
            return pl.reply
        if "account" in pl.missing:
            others = [a.name for a in ctx.accounts if a.id != t.account_id]
            return f"Which account was it: {A._or(others)}?" if others else "You only have one account in Tally, so it can't be a transfer."
        return None

    def one(t):
        if not told:   # "redo the Imtiaz one": nothing to go on yet, so keep the conversation on this payment
            return Planned(say=f"{name_of(t)}: {where_of(ctx, t)}. What should it be{' instead' if t.status == TxnStatus.assigned else ''}?",
                           about=[t.id])
        if only_label and t.status == TxnStatus.assigned:
            return _plan_label(db, user, ctx, {"type": "label", "which": {"id": t.id}, "label": act["label"]})
        pl = build(t)
        if isinstance(pl, str):
            return Planned(say=pl)
        q = ask_for(pl, t)
        if q:
            return Planned(say=q, about=[t.id])
        if "pot" in pl.missing:
            if t.status == TxnStatus.pending and len(pl.parts) == 1 and pl.parts[0].kind in ("spend", "income"):
                d = A._draft(ctx, "sort_pending", {"transaction_id": t.id, "pot": None, "label": act.get("label")}) \
                    if any(x.id == t.id for x in ctx.pending) else None
                if d is not None:
                    return Planned([d])
            return Planned(say=f"Which pot should {name_of(t)} {'come from' if t.direction == Direction.debit else 'go into'}: "
                               f"{A._or([p.name for p in ctx.pots])}?" if ctx.pots else "You have no pots yet. Ask me to make one first.",
                           about=[t.id])
        same = t.status == TxnStatus.assigned and _same(t, pl.parts)
        if same:
            return Planned(say=f"{name_of(t)} is already sorted that way.")
        ask = (_hard(db, user.id, t) if t.status == TxnStatus.assigned else None) or _parts_ask(db, user.id, ctx, t, pl.parts)
        return Planned([_draft(f"Sort {name_of(t)}", "\n".join(p.text for p in pl.parts), ask, do="sort",
                               ids=[t.id], items=[{"id": t.id, "parts": [asdict(p) for p in pl.parts]}])])

    def many(rows):
        items, notes, lines, asks = [], [], [], []
        for t in rows:
            r = one(t)
            d = r.drafts[0] if r.drafts else None
            if d is None or d.kind != "change":
                notes.append(r.say or f"{name_of(t)} needs a pot.")
                continue
            if d.change["do"] == "sort":
                items += d.change["items"]
            lines.append(f"{name_of(t)}: {(d.detail or '').splitlines()[0] if d.detail else ''}")
            if d.ask:
                asks.append(d.ask)
        if only_label or not items:
            return _plan_label(db, user, ctx, {"type": "label", "which": {"ids": [t.id for t in rows]}, "label": act.get("label")}) \
                if act.get("label") and not items and only_label else Planned(say=" ".join(dict.fromkeys(notes))[:300] or "Nothing to change there.")
        ask = asks[0] if asks else f"That's {_count(len(items))}." if len(items) > MANY else None
        return Planned([_draft(f"Sort {_count(len(items))}", "\n".join(lines[:8]) + (f"\nand {len(lines) - 8} more" if len(lines) > 8 else ""),
                               ask, do="sort", ids=[i["id"] for i in items], items=items)],
                       say=" ".join(dict.fromkeys(notes))[:300] or None)

    # Several match and only one is still waiting in Review: "put the 950 in Mess" means that one.
    w = act.get("which", {k: v for k, v in (("id", act.get("transaction_id")),) if v})
    found = _find(db, user.id, ctx, w)
    if not found.say and not found.sure and len(waiting := [t for t in found.rows if t.status == TxnStatus.pending]) == 1:
        return one(waiting[0])
    return _over_payments(db, user, ctx, {**act, "which": w}, "any", one, many)


def _same(t: Transaction, parts: list) -> bool:
    if len(parts) != 1 or parts[0].kind not in ("spend", "income", "other"):
        return False
    p = parts[0]
    want = describe.INTENT[(p.kind, t.direction == Direction.debit)]
    return t.intent == want and t.pot_id == p.pot_id and (p.label_id is None or p.label_id == t.label_id)


def _parts_ask(db: Session, user_id: int, ctx: "A._Ctx", t: Transaction, parts: list) -> str | None:
    """Protected money and other people wait for a yes (REQ-SUG-05, REQ-P2P)."""
    if t.direction == Direction.debit:
        safe = next((p for p in ctx.pots if p.protected and p.id != t.pot_id and any(x.pot_id == p.id for x in parts)), None)
        if safe is not None:
            return f"{safe.name} is protected."
    for p in parts:
        if p.person and (who := linked(db, user_id, p.person)):
            return f"{who} will see this in their Tally too."
    return None


def linked(db: Session, user_id: int, name: str | None) -> str | None:
    """This person's name when they are paired with their own Tally."""
    if not name:
        return None
    p = db.scalar(select(Person).where(Person.user_id == user_id, Person.name_key == loans.person_key(name)))
    return p.name if p is not None and p.peer_person_id is not None else None


def _plan_sort_all(db, user, ctx, act) -> Planned:
    """"Sort my Review": every payment Tally is confident about, the way the user usually sorts it. Loans,
    protected pots and thin guesses stay in Review (REQ-SUG-05)."""
    from app.services import suggest
    pending = {t.id: t for t in db.scalars(select(Transaction).where(
        Transaction.user_id == user.id, Transaction.status == TxnStatus.pending, Transaction.parent_id.is_(None)))}
    if not pending:
        return Planned(say="Nothing is waiting in Review. You're all caught up.")
    names = {p.id: p.name for p in ctx.pots}
    kinds = {Intent.purchase: "spend", Intent.other: "other", Intent.income: "income"}
    items, lines = [], []
    for s in suggest.suggest_pending(db, user.id):
        t = pending.get(s.transaction_id)
        if t is None or s.flags or s.intent not in kinds or s.pot_id not in names:
            continue
        part = describe.PlanPart(kinds[s.intent], to_pkr(t.amount), pot_id=s.pot_id, label_id=t.label_id)
        items.append({"id": t.id, "parts": [asdict(part)]})
        lines.append(f"{name_of(t)}: {names[s.pot_id]}")
    left = len(pending) - len(items)
    if not items:
        return Planned(say=f"{_count(left)} {'is' if left == 1 else 'are'} waiting in Review, but I haven't seen enough like "
                           f"{'it' if left == 1 else 'them'} to sort {'it' if left == 1 else 'them'} for you. Tell me what "
                           f"{'it was' if left == 1 else 'they were'} and I'll do it.")
    items, lines = items[:MAX_TARGETS], lines[:MAX_TARGETS]
    return Planned([_draft(f"Sort {_count(len(items))} the way you usually do",
                           "\n".join(lines[:8]) + (f"\nand {len(lines) - 8} more" if len(lines) > 8 else ""),
                           f"That's {_count(len(items))}." if len(items) > MANY else None, do="sort", ids=[i["id"] for i in items], items=items)],
                   say=f"{_count(left)} I'm not sure about {'stays' if left == 1 else 'stay'} in Review." if left else None)


def _plan_pot(db, user, ctx, act) -> Planned:
    do, name, new = _s(act, "do", 12) or "new", _s(act, "pot"), _s(act, "name")
    if do == "new":
        n = name or new
        if not n:
            return Planned(say="What should I call the pot?")
        if (pid := next((p.id for p in ctx.pots if A._norm(p.name) == A._norm(n)), None)) is not None:
            return Planned(say=f"You already have a {next(p.name for p in ctx.pots if p.id == pid)} pot.")
        home = A._account(ctx, _s(act, "account")) if act.get("account") or len(ctx.accounts) == 1 else None
        if home is None and len(ctx.accounts) > 1:
            return Planned(say=f"Which account should the {n} pot be kept in: {A._or([a.name for a in ctx.accounts])}?")
        where = next((f"kept in {a.name}" for a in ctx.accounts if a.id == home), None)
        prot = bool(act.get("protected"))
        return Planned([_draft(f"Make a {n} pot", " · ".join(x for x in (where, "protected" if prot else None) if x) or None,
                               do="pot_new", name=n, account_id=home, on=prot)])
    pid = A._pot(ctx, name)
    if pid is None:
        return Planned(say=(f"There's no pot called {name}." if name else "Which pot?") +
                           (f" You have {', '.join(p.name for p in ctx.pots[:6])}." if ctx.pots else ""))
    pot = next(p for p in ctx.pots if p.id == pid)
    if do == "rename":
        if not new:
            return Planned(say=f"What should {pot.name} be called?")
        return Planned([_draft(f"Rename {pot.name} to {new}", do="pot_rename", pot_id=pid, name=new)])
    if do in ("protect", "unprotect"):
        on = do == "protect"
        if pot.protected == on:
            return Planned(say=f"{pot.name} is {'already protected' if on else 'not protected'}.")
        return Planned([_draft(f"{'Protect' if on else 'Stop protecting'} {pot.name}", do="pot_protect", pot_id=pid, on=on,
                               ask=None if on else f"Money in {pot.name} would count as free to spend.")])
    if do in ("archive", "delete", "remove", "close"):
        bal = ledger.balances(db, user.id).pots.get(pid, 0)
        if bal:
            return Planned(say=f"{pot.name} still has {A._money(bal)}. Tell me which pot to move it to first, then I'll close it.")
        return Planned([_draft(f"Close the {pot.name} pot", do="pot_archive", pot_id=pid)])
    return Planned()


def _plan_label_edit(db, user, ctx, act) -> Planned:
    do, name, new = _s(act, "do", 12) or "new", _s(act, "label", 40), _s(act, "name", 40)
    if do == "new":
        n = name or new
        if not n:
            return Planned(say="What should I call the label?")
        if any(A._norm(x.name) == A._norm(n) for x in ctx.labels):
            return Planned(say=f"You already have a {n} label.")
        return Planned([_draft(f"Make a {n} label", do="label_new", name=n)])
    lid = A._label(ctx, name)
    if lid is None:
        return Planned(say=f"There's no label called {name}." if name else "Which label?")
    lab = next(x for x in ctx.labels if x.id == lid)
    if do == "rename":
        return Planned([_draft(f"Rename the label {lab.name} to {new}", do="label_rename", label_id=lid, name=new)]) if new else \
            Planned(say=f"What should {lab.name} be called?")
    if do in ("archive", "delete", "remove"):
        return Planned([_draft(f"Archive the label {lab.name}", "Payments that have it keep it", do="label_archive", label_id=lid)])
    return Planned()


PERIOD_WORDS = {"day": "a day", "week": "a week", "month": "a month"}


def _plan_limit(db, user, ctx, act) -> Planned:
    period = _s(act, "period", 8) if _s(act, "period", 8) in PERIOD_WORDS else "month"
    pid = lid = None
    for key, look in (("pot", A._pot), ("label", A._label)):
        n = _s(act, key)
        if n:
            got = look(ctx, n)
            if got is None:
                other = (A._label if key == "pot" else A._pot)(ctx, n)   # "limit on Food": the user doesn't say which it is
                if other is None:
                    return Planned(say=f"There's no pot or label called {n}.")
                pid, lid = (None, other) if key == "pot" else (other, None)
            elif key == "pot":
                pid = got
            else:
                lid = got
    if pid is not None and lid is not None:
        pid = None    # a limit is for one of them; the label is what the spending was for
    on = next((p.name for p in ctx.pots if p.id == pid), None) or next((x.name for x in ctx.labels if x.id == lid), None) or "all spending"
    cur = _limit(db, user.id, period, pid, lid)
    amt = A._amount(act.get("amount"))
    if act.get("do") == "remove" or act.get("amount") in (0, "0"):
        if cur is None:
            return Planned(say=f"There's no limit on {on} for {PERIOD_WORDS[period][2:]}.")
        return Planned([_draft(f"Remove the limit on {on}", f"was {A._money(cur.amount)} {PERIOD_WORDS[period]}", do="limit_off", limit_id=cur.id)])
    if amt is None:
        return Planned(say=f"What should the limit on {on} be?")
    return Planned([_draft(f"Limit {on} to {A._money(to_paisa(amt))} {PERIOD_WORDS[period]}",
                           f"was {A._money(cur.amount)}" if cur else None, do="limit", pot_id=pid, label_id=lid, period=period, amount=amt)])


def _limit(db: Session, user_id: int, period: str, pot_id: int | None, label_id: int | None) -> SpendingLimit | None:
    return next((x for x in db.scalars(select(SpendingLimit).where(SpendingLimit.user_id == user_id))
                 if x.period.value == period and x.pot_id == pot_id and x.label_id == label_id), None)


def _iso(v) -> date | None:
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _nice(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != budget.today().year else "")


def _plan_bill(db, user, ctx, act) -> Planned:
    do, name = _s(act, "do", 12) or "new", _s(act, "name")
    amt, due = A._amount(act.get("amount")), _iso(act.get("date"))
    if do == "new":
        gap = [w for w, ok in (("what it's for", name), ("how much it is", amt), ("when it's due", due)) if not ok]
        if gap:
            return Planned(say=f"Tell me {A._or(gap, 'and')} and I'll add the bill.")
        if due < budget.today():
            return Planned(say=f"{_nice(due)} has passed. When is {name} due next?")
        rep = _s(act, "repeat", 8) if _s(act, "repeat", 8) in bills.REPEATS else None
        pid = A._pot(ctx, _s(act, "pot")) if act.get("pot") else None
        pot = next((f"from {p.name}" for p in ctx.pots if p.id == pid), None)
        return Planned([_draft(f"Add a bill: {name}, {A._money(to_paisa(amt))}",
                               " · ".join(x for x in (f"due {_nice(due)}", f"every {rep}" if rep else None, pot) if x),
                               do="bill_new", name=name, amount=amt, date=due.isoformat(), repeat=rep, pot_id=pid)])
    rows = list(db.scalars(select(Commitment).where(Commitment.user_id == user.id, Commitment.done.is_(False)).order_by(Commitment.due_date)))
    names = {A._norm(c.name) for c in rows}
    bid = None
    if name:
        bid = A._match(name, [(c.id, c.name) for c in rows])
        if bid is None:   # the same bill twice (this month's and an overdue one): the earlier comes first
            bid = next((c.id for c in rows if A._norm(name) in A._norm(c.name)), None)
    elif len(names) == 1:
        bid = rows[0].id
    if bid is None:
        return Planned(say=(f"There's no open bill called {name}." if name else "Which bill?") +
                           (f" You have {', '.join(dict.fromkeys(c.name for c in rows[:6]))}." if rows else " No bills are open."))
    c = next(x for x in rows if x.id == bid)
    detail = f"{A._money(c.amount)} · due {_nice(c.due_date)}"
    if do == "paid":
        return Planned([_draft(f"Mark {c.name} as paid", detail, do="bill_paid", bill_id=c.id)])
    if do in ("remove", "delete"):
        return Planned([_draft(f"Remove the bill {c.name}", detail, do="bill_off", bill_id=c.id)])
    if do == "change":
        if amt is None and due is None:
            return Planned(say=f"What should change about {c.name}: the amount or the date?")
        new = " · ".join(x for x in (A._money(to_paisa(amt)) if amt else None, f"due {_nice(due)}" if due else None) if x)
        return Planned([_draft(f"Change {c.name} to {new}", f"was {detail}", do="bill_edit", bill_id=c.id, amount=amt,
                               date=due.isoformat() if due else None)])
    return Planned()


def _plan_rule(db, user, ctx, act) -> Planned:
    payee = _s(act, "payee", 100)
    if not payee:
        return Planned(say="Which payee is the rule for?")
    if act.get("do") in ("remove", "delete"):
        r = next((r for r in rules.ordered(db, user.id) if r.counterparty_text and A._norm(payee) in A._norm(r.counterparty_text)), None)
        if r is None:
            return Planned(say=f"There's no rule for {payee}.")
        return Planned([_draft(f"Remove the rule for {r.counterparty_text}", do="rule_off", rule_id=r.id)])
    pid = A._pot(ctx, _s(act, "pot"))
    if pid is None:
        return Planned(say=f"Which pot should {payee} go to: {A._or([p.name for p in ctx.pots])}?" if ctx.pots else "You have no pots yet.")
    pot = next(p for p in ctx.pots if p.id == pid)
    if pot.protected:
        return Planned(say=f"{pot.name} is protected, so spending from it always needs your yes. Pick another pot for a rule.")
    return Planned([_draft(f"Always sort {payee} into {pot.name}", "For new payments from now on", do="rule_new", name=payee, pot_id=pid)])


def _plan_payday(db, user, ctx, act) -> Planned:
    due = _iso(act.get("date"))
    if due is not None:
        if not budget.today() < due <= budget.today() + timedelta(days=400):
            return Planned(say="Give me a date after today, within about a year.")
        return Planned([_draft(f"Set your next money to arrive on {_nice(due)}", do="payday", date=due.isoformat())])
    try:
        day = int(act.get("day"))
    except (TypeError, ValueError):
        return Planned(say="Which day of the month does your money arrive?")
    if not 1 <= day <= 31:
        return Planned(say="Give me a day from 1 to 31.")
    return Planned([_draft(f"Set payday to day {day} of every month", do="payday", day=day)])


def _person(db: Session, user_id: int, ctx: "A._Ctx", name: str) -> Person | str:
    pid = A._match(name, [(p.id, p.name) for p in ctx.people])
    if pid is None:
        have = [p.name for p in ctx.people[:6]]
        return (f"There's nobody called {name} in your loans." if name else "Who with?") + (f" You have {', '.join(have)}." if have else "")
    return next(p for p in ctx.people if p.id == pid)


def _open_loans(db: Session, user_id: int, person_id: int) -> list["loans.LoanView"]:
    return [v for v in loans.list_registered(db, user_id) if v.loan.person_id == person_id and v.outstanding > 0]


def _loan_line(v: "loans.LoanView") -> str:
    d = v.loan.started_at if v.loan.started_at.tzinfo else v.loan.started_at.replace(tzinfo=timezone.utc)
    return " · ".join(x for x in (f"{A._money(v.outstanding)} {'they owe you' if v.loan.direction.value == 'lent' else 'you owe them'}",
                                  _nice(d.astimezone(A.PKT).date()), v.loan.note) if x)


def _plan_settle(db, user, ctx, act) -> Planned:
    who = _person(db, user.id, ctx, _s(act, "person"))
    if isinstance(who, str):
        return Planned(say=who)
    views = _open_loans(db, user.id, who.id)
    if not views:
        return Planned(say=f"Nothing is open with {who.name}.")
    return Planned([_draft(f"Mark everything with {who.name} as settled", "\n".join(_loan_line(v) for v in views[:6]),
                           f"{who.name} will see this in their Tally too." if who.peer_person_id else None, do="settle", person_id=who.id)])


def _plan_loan(db, user, ctx, act) -> Planned:
    who = _person(db, user.id, ctx, _s(act, "person"))
    if isinstance(who, str):
        return Planned(say=who)
    views = _open_loans(db, user.id, who.id)
    was = A._amount(act.get("was"))
    if was and len(views) > 1:
        views = [v for v in views if v.loan.principal == to_paisa(was) or v.outstanding == to_paisa(was)] or views
    if not views:
        return Planned(say=f"Nothing is open with {who.name}.")
    amt, due, note = A._amount(act.get("amount")), _iso(act.get("due")), _s(act, "note", 300)
    drop = act.get("do") in ("remove", "delete")
    if not drop and not (amt or due or note):
        return Planned(say=f"What should change about the loan with {who.name}?")

    def one(v):
        seen = f"{who.name} will see this in their Tally too." if v.loan.peer_loan_id else None
        if drop:
            back = len(loans._loan_txns(v.loan))
            return _draft(f"Delete the loan with {who.name}", _loan_line(v),
                          seen or (f"Its {_count(back)} would go back to Review, and I can't put the loan back." if back
                                   else "I can't put a deleted loan back."), do="loan_off", loan_id=v.loan.id)
        new = " · ".join(x for x in (A._money(to_paisa(amt)) if amt else None, f"due {_nice(due)}" if due else None, note or None) if x)
        # The amount of a loan that came from a real payment is what that payment says it is.
        tied = "This loan came from a real payment, so its amount would no longer match the bank." if amt and v.loan.transaction_id else None
        return _draft(f"Change the loan with {who.name} to {new}", f"was {_loan_line(v)}", seen or tied, do="loan_edit",
                      loan_id=v.loan.id, amount=amt, date=due.isoformat() if due else None, note=note or None)
    if len(views) > 1:
        picks = []
        for v in views[:6]:
            d = one(v)
            d.title, d.detail = _loan_line(v).split(" · ")[0], " · ".join(_loan_line(v).split(" · ")[1:]) or None
            picks.append(d)
        return Planned(choices=picks, say=f"You have {len(views)} open loans with {who.name}. Which one?")
    return Planned([one(views[0])])


def _plan_balance(db, user, ctx, act) -> Planned:
    n = _s(act, "account")
    aid = A._account(ctx, n)
    if aid is None:
        return Planned(say=(f"There's no account called {n}." if n else f"Which account: {A._or([a.name for a in ctx.accounts])}?"))
    try:
        paisa = to_paisa(f"{float(act.get('amount')):.2f}")
    except (TypeError, ValueError):
        return Planned(say="What does the bank say the balance is?")
    acct = next(a for a in ctx.accounts if a.id == aid)
    diff = paisa - ledger.balances(db, user.id).accounts.get(aid, 0)
    if diff == 0:
        return Planned(say=f"{acct.name} already matches: {A._money(paisa)}.")
    return Planned([_draft(f"Set {acct.name} to {A._money(paisa)}",
                           f"{A._money(abs(diff))} {'more' if diff > 0 else 'less'} than Tally has now, {'added to' if diff > 0 else 'taken from'} "
                           "what's not in a pot", do="balance", account_id=aid, amount=to_pkr(paisa))])


def _plan_moved(db, user, ctx, act) -> Planned:
    """"I've moved it": the money the user had to move between their own accounts (REQ-LED-15)."""
    rows = moves.open_moves(db, user.id)
    if not rows:
        return Planned(say="There's no money waiting to be moved between your accounts.")
    names = {a.id: a.name for a in ctx.accounts}
    amt = A._amount(act.get("amount"))
    if amt and any(m.amount == to_paisa(amt) for m in rows):
        rows = [m for m in rows if m.amount == to_paisa(amt)]
    out = [_draft(f"Mark {A._money(m.amount)} as moved", f"{names.get(m.from_account_id, 'an account')} to {names.get(m.to_account_id, 'an account')}",
                  "It's recorded as a transfer on both accounts.", do="moved", move_id=m.id) for m in rows[:6]]
    return Planned(out) if len(out) == 1 else Planned(choices=out, say="Which one did you move?")


def _plan_voice(db, user, ctx, act) -> Planned:
    on = act.get("on") is not False
    return Planned([_draft("Reply out loud" if on else "Stop replying out loud", do="voice", on=on)])


_PLANNERS = {"unsort": _plan_unsort, "remove": _plan_remove, "restore": _plan_restore, "label": _plan_label, "sort": _plan_sort,
             "sort_all": _plan_sort_all, "pot": _plan_pot, "label_edit": _plan_label_edit, "limit": _plan_limit, "bill": _plan_bill,
             "rule": _plan_rule, "payday": _plan_payday, "settle": _plan_settle, "loan_edit": _plan_loan, "balance": _plan_balance,
             "moved": _plan_moved, "voice": _plan_voice}
TYPES = frozenset(_PLANNERS)


# ------------------------------------------------------------------ how a payment is sorted, to put it back later

def _sig(t: Transaction) -> list:
    """Changes whenever the payment is sorted again, so an undo never overwrites something done since."""
    return [t.status.value, t.assignment_entry_id, t.intent.value if t.intent else None, t.related_txn_id]


def capture(db: Session, user_id: int, t: Transaction) -> dict | None:
    """Everything needed to sort this payment exactly as it is now. None when that isn't possible."""
    s: dict = {"status": t.status.value, "label": t.label_id, "auto": bool(t.auto_sorted), "rule": t.rule_id}
    if t.status != TxnStatus.assigned:
        return s
    todo = db.scalar(select(AccountMove).where(AccountMove.txn_id == t.id, AccountMove.done_at.is_(None)).limit(1))
    s["todo"] = todo is not None
    kids = splits.parts_of(db, t)
    if kids:
        s["split"] = []
        for k in kids:
            p = {"amount": k.amount, "intent": k.intent.value, "pot": k.pot_id, "account": k.account_id, "label": k.label_id}
            if k.intent in LOAN_INTENTS:
                pay = db.scalar(select(LoanPayment).where(LoanPayment.transaction_id == k.id))
                loan = db.scalar(select(Loan).where(Loan.transaction_id == k.id))
                if pay is not None and pay.peer_payment_id is None:
                    p["loan"] = pay.loan_id
                elif pay is None and loan is not None and not (loan.peer_loan_id or loan.payments or loan.due_at or loan.kind != "loan"):
                    p["person"] = loan.person
                else:
                    return None
            s["split"].append(p)
        return s
    if t.intent == Intent.own_transfer:
        legs = ledger._transfer_legs(db, t)
        if legs is None or ledger._transfer_entries(db, user_id, legs[0].id) or any(x.status != TxnStatus.assigned for x in legs):
            return None
        return {**s, "transfer": t.related_txn_id, "pots_pending": bool(legs[0].pot_move_pending)}
    s["pot"] = t.pot_id
    if t.intent in LOAN_INTENTS:
        pay = db.scalar(select(LoanPayment).where(LoanPayment.transaction_id == t.id))
        settled = list(db.scalars(select(LoanPayment).where(LoanPayment.settlement_txn_id == t.id)))
        loan = db.scalar(select(Loan).where(Loan.transaction_id == t.id))
        if any(p.peer_payment_id for p in settled + ([pay] if pay else [])) or (loan is not None and loan.peer_loan_id):
            return None
        if settled:
            return {**s, "loan": {"action": "settle", "person_id": settled[0].loan.person_id}}
        if pay is not None:
            return {**s, "loan": {"action": "repay", "loan_id": pay.loan_id}}
        if loan is None or loan.payments:
            return None
        return {**s, "loan": {"action": "lend" if t.direction == Direction.debit else "borrow", "person_id": loan.person_id,
                              "note": loan.note, "due": loan.due_at.isoformat() if loan.due_at else None, "kind": loan.kind}}
    if t.intent not in (Intent.purchase, Intent.income, Intent.other):
        return None
    s["intent"] = t.intent.value
    if todo is not None:   # the account the money belongs in, when the pot has no home of its own
        s["belongs"] = todo.to_account_id if todo.from_account_id == t.account_id else todo.from_account_id
    return s


def _put_back(db: Session, user_id: int, tid: int, s: dict, expect: list | None) -> None:
    t = ledger._owned(db, Transaction, tid, user_id)
    if expect is not None and _sig(t) != expect:
        raise InvalidOperation(f"{name_of(t)} has changed since, so I left it as it is.")
    if s["status"] == "discarded":
        if t.status == TxnStatus.assigned:
            ledger.unassign_transaction(db, user_id, tid)
        if t.status == TxnStatus.pending:
            ledger.discard_transaction(db, user_id, tid)
        return
    if t.status == TxnStatus.discarded:
        ledger.restore_transaction(db, user_id, tid)
    if t.status == TxnStatus.assigned:
        ledger.unassign_transaction(db, user_id, tid)
    if s["status"] == "assigned":
        if "split" in s:
            splits.split_transaction(db, user_id, tid, [splits.Part(
                amount=p["amount"], intent=Intent(p["intent"]), pot_id=p["pot"], loan_id=p.get("loan"), account_id=p["account"],
                person=p.get("person")) for p in s["split"]])
            for p, kid in zip(s["split"], splits.parts_of(db, t)):
                kid.label_id = p["label"]
        elif "transfer" in s:
            other = ledger._owned(db, Transaction, s["transfer"], user_id)
            if other.status != TxnStatus.pending:
                raise InvalidOperation(f"The other side of {name_of(t)} has been sorted since, so I left both as they are.")
            out, inc = (t, other) if t.direction == Direction.debit else (other, t)
            ledger.link_as_transfer(db, user_id, out.id, inc.id)
            out.pot_move_pending = s["pots_pending"]
        elif "loan" in s:
            x = s["loan"]
            loans.sort_as_loan(db, user_id, tid, action=loans.LoanAction(x["action"]), pot_id=s["pot"], loan_id=x.get("loan_id"),
                               person_id=x.get("person_id"), note=x.get("note"), kind=x.get("kind") or "loan",
                               due_at=datetime.fromisoformat(x["due"]) if x.get("due") else None)
        else:
            ledger.assign_transaction(db, user_id, tid, Intent(s["intent"]), s["pot"], to_account_id=s.get("belongs"))
        if not s["todo"]:
            moves.cancel_for(db, tid)
        t.auto_sorted = s["auto"]
        t.rule_id = s["rule"] if s["rule"] and db.get(Rule, s["rule"]) is not None else None
    t.label_id = s["label"]
    db.flush()


# ------------------------------------------------------------------ carrying it out

def state_step(t: Transaction, before: dict | None) -> list[dict] | None:
    return None if before is None else [{"s": "state", "id": t.id, "to": before, "expect": _sig(t)}]


def _do_unsort(db, user, c: Change, op) -> tuple[str, list | None]:
    t = ledger._owned(db, Transaction, c.ids[0], user.id)
    if t.status != TxnStatus.assigned:
        raise InvalidOperation(f"{name_of(t)} is already in Review.")
    before = capture(db, user.id, t)
    ledger.check_unsort_cover(db, user.id, t)
    ledger.unassign_transaction(db, user.id, t.id)
    return f"Sent {name_of(t)} back to Review", state_step(t, before)


def _do_remove(db, user, c, op):
    t = ledger._owned(db, Transaction, c.ids[0], user.id)
    before = capture(db, user.id, t)
    if t.status == TxnStatus.assigned:
        ledger.check_unsort_cover(db, user.id, t)
        ledger.unassign_transaction(db, user.id, t.id)
    ledger.discard_transaction(db, user.id, t.id)
    return f"Removed {name_of(t)}", state_step(t, before)


def _do_restore(db, user, c, op):
    t = ledger.restore_transaction(db, user.id, c.ids[0])
    return f"Brought back {name_of(t)}. It's in Review", [{"s": "state", "id": t.id, "to": {"status": "discarded"}, "expect": _sig(t)}]


def _do_label(db, user, c, op):
    t = ledger._owned(db, Transaction, c.ids[0], user.id)
    lid, steps = c.label_id, []
    if lid is None and c.name:
        have = next((x for x in labels.listing(db, user.id) if x.name.lower() == c.name.lower()), None)
        if have is None:
            have = labels.create(db, user.id, c.name)
            steps.append({"s": "label_edit", "id": have.id, "archived": True})
        lid = have.id
    cp = db.get(Counterparty, t.counterparty_id) if t.counterparty_id else None
    old = [[t.id, t.label_id]]
    if cp is not None and lid is not None:   # set_label also labels this payee's unlabelled payments: put those back too
        old += [[i, None] for i in db.scalars(select(Transaction.id).where(
            Transaction.user_id == user.id, Transaction.counterparty_id == cp.id, Transaction.label_id.is_(None),
            Transaction.direction == t.direction, Transaction.id != t.id))]
    steps.append({"s": "labels", "set": old, "now": lid, "payee": [cp.id, cp.label_id] if cp else None})
    labels.set_label(db, user.id, t.id, lid)
    if lid is None:
        return f"Took the label off {name_of(t)}", steps
    return f"Labelled {name_of(t)} as {db.get(Label, lid).name}", steps


def _do_sort(db, user, c, op):
    item = c.items[0]
    t = ledger._owned(db, Transaction, int(item["id"]), user.id)
    if t.status == TxnStatus.discarded:
        raise InvalidOperation(f"{name_of(t)} was removed. Bring it back first.")
    parts = [describe.PlanPart(**{f.name: p[f.name] for f in fields(describe.PlanPart) if f.name in p}) for p in item["parts"]]
    before = capture(db, user.id, t)
    p = parts[0]
    simple = len(parts) == 1 and p.kind in ("spend", "income", "other")
    if simple and t.status == TxnStatus.assigned:
        if p.kind not in (describe.OUT_KINDS if t.direction == Direction.debit else describe.IN_KINDS) or p.pot_id is None:
            raise InvalidOperation("That doesn't fit this payment.")
        ledger.reassign_transaction(db, user.id, t.id, describe.INTENT[(p.kind, t.direction == Direction.debit)], p.pot_id)
        if p.label_id is not None:
            labels.set_label(db, user.id, t.id, p.label_id)
    else:
        if t.status == TxnStatus.assigned and len(parts) > 1 and t.intent == Intent.own_transfer:
            ledger.check_unsort_cover(db, user.id, t)
            ledger.unassign_transaction(db, user.id, t.id)
        describe.apply(db, user.id, t.id, parts, None)
    pots = {x.id: x.name for x in db.scalars(select(Pot).where(Pot.user_id == user.id, Pot.kind == PotKind.user))}
    if simple:
        lab = db.get(Label, t.label_id) if t.label_id else None
        if features.has(user, features.POTS):
            text = (f"{name_of(t)} is now {'from' if t.direction == Direction.debit else 'in'} {pots.get(p.pot_id, 'Not in a pot yet')}"
                    + (f", as {lab.name}" if lab else ""))
        else:
            text = f"Sorted {name_of(t)}" + (f" as {lab.name}" if lab else " as income" if p.kind == "income" else "")
    elif len(parts) > 1:
        text = f"Split {name_of(t)}: " + "; ".join(x.text for x in parts if x.text)
    else:
        text = f"Sorted {name_of(t)}: {p.text}"
    return text, state_step(t, before)


def _taken(db: Session, user_id: int, name: str) -> Pot | None:
    return next((p for p in db.scalars(select(Pot).where(Pot.user_id == user_id)) if p.name.strip().lower() == name.strip().lower()), None)


def _do_pot_new(db, user, c, op):
    old = _taken(db, user.id, c.name or "")
    if old is not None and old.archived and old.kind == PotKind.user:   # they closed it before: open it again
        ledger.update_pot(db, user.id, old.id, archived=False)
        return f"Opened your {old.name} pot again", [{"s": "pot", "id": old.id, "archived": True}]
    if old is not None or not (c.name or "").strip():
        raise InvalidOperation(f"You already have a {old.name} pot." if old else "Give the pot a name.")
    p = ledger.create_pot(db, user.id, c.name or "", bool(c.on), c.account_id)
    return f"Made a {p.name} pot", [{"s": "pot_drop", "id": p.id}]


def _do_pot_edit(db, user, c, op):
    p = ledger._owned(db, Pot, c.pot_id, user.id)
    old = {"name": p.name, "protected": p.protected, "archived": p.archived}
    if c.do == "pot_rename":
        clash = _taken(db, user.id, c.name or "")
        if not (c.name or "").strip() or (clash is not None and clash.id != p.id):
            raise InvalidOperation(f"There's already a pot called {clash.name}." if clash else "Give the pot a name.")
        ledger.update_pot(db, user.id, p.id, name=c.name)
        return f"Renamed {old['name']} to {p.name}", [{"s": "pot", "id": p.id, "name": old["name"]}]
    if c.do == "pot_protect":
        ledger.update_pot(db, user.id, p.id, protected=bool(c.on))
        return f"{p.name} is {'now protected' if c.on else 'no longer protected'}", [{"s": "pot", "id": p.id, "protected": old["protected"]}]
    ledger.update_pot(db, user.id, p.id, archived=True)
    return f"Closed the {p.name} pot", [{"s": "pot", "id": p.id, "archived": False}]


def _do_label_new(db, user, c, op):
    lab = labels.create(db, user.id, c.name or "")
    return f"Made a {lab.name} label", [{"s": "label_edit", "id": lab.id, "archived": True}]


def _do_label_edit(db, user, c, op):
    lab = db.get(Label, c.label_id)
    if lab is None or lab.user_id != user.id:
        raise NotFound("Label not found")
    old = lab.name
    if c.do == "label_rename":
        labels.change(db, user.id, lab.id, name=c.name)
        return f"Renamed the label {old} to {lab.name}", [{"s": "label_edit", "id": lab.id, "name": old}]
    labels.change(db, user.id, lab.id, archived=True)
    return f"Archived the label {old}", [{"s": "label_edit", "id": lab.id, "archived": False}]


def _do_limit(db, user, c, op):
    period = c.period if c.period in PERIOD_WORDS else "month"
    cur = _limit(db, user.id, period, c.pot_id, c.label_id)
    old = cur.amount if cur else None
    lim = budget.set_limit(db, user.id, LimitPeriod(period), to_paisa(c.amount), c.pot_id, c.label_id)
    on = db.get(Pot, c.pot_id).name if c.pot_id else db.get(Label, c.label_id).name if c.label_id else "All spending"
    return (f"{on} is limited to {A._money(lim.amount)} {PERIOD_WORDS[period]}",
            [{"s": "limit", "period": period, "pot": c.pot_id, "label": c.label_id, "amount": old}])


def _do_limit_off(db, user, c, op):
    lim = db.get(SpendingLimit, c.limit_id)
    if lim is None or lim.user_id != user.id:
        raise NotFound("Limit not found")
    step = {"s": "limit", "period": lim.period.value, "pot": lim.pot_id, "label": lim.label_id, "amount": lim.amount}
    budget.delete_limit(db, user.id, lim.id)
    return "Removed that limit", [step]


def _do_bill_new(db, user, c, op):
    b = budget.add_commitment(db, user.id, c.name or "", to_paisa(c.amount), _iso(c.date) or budget.today(), c.pot_id)
    b.repeat = c.repeat if c.repeat in bills.REPEATS else None
    db.flush()
    return (f"Added the bill {b.name}: {A._money(b.amount)} due {_nice(b.due_date)}" + (f", every {b.repeat}" if b.repeat else ""),
            [{"s": "bill_drop", "ids": [b.id]}])


def _bill_fields(b: Commitment) -> dict:
    return {"name": b.name, "amount": b.amount, "due": b.due_date.isoformat(), "pot": b.pot_id, "done": b.done, "repeat": b.repeat}


def _do_bill(db, user, c, op):
    b = budget.owned_commitment(db, user.id, c.bill_id)
    old = _bill_fields(b)
    if c.do == "bill_off":
        db.delete(b)
        db.flush()
        return f"Removed the bill {old['name']}", [{"s": "bill_add", "bill": old}]
    if c.do == "bill_paid":
        if b.done:
            raise InvalidOperation(f"{b.name} is already marked as paid.")
        known = set(db.scalars(select(Commitment.id).where(Commitment.user_id == user.id)))
        b.done = True
        nxt = bills.paid(db, b)
        db.flush()
        steps = [{"s": "bill", "id": b.id, "to": old}]
        if nxt is not None and nxt.id not in known:
            steps.append({"s": "bill_drop", "ids": [nxt.id]})
        return f"Marked {b.name} as paid" + (f". The next one is due {_nice(nxt.due_date)}" if nxt else ""), steps
    if c.amount:
        b.amount = to_paisa(c.amount)
    if (d := _iso(c.date)) is not None:
        b.due_date = d
    db.flush()
    return f"{b.name} is now {A._money(b.amount)}, due {_nice(b.due_date)}", [{"s": "bill", "id": b.id, "to": old}]


def _do_rule_new(db, user, c, op):
    r = Rule(user_id=user.id, priority=rules.next_priority(db, user.id), enabled=True, counterparty_text=(c.name or "").strip() or None,
             direction=Direction.debit, intent=Intent.purchase, pot_id=c.pot_id)
    rules.validate(db, user.id, r)
    db.add(r)
    db.flush()
    return f"New payments to {r.counterparty_text} will go to {db.get(Pot, r.pot_id).name}", [{"s": "rule_drop", "id": r.id}]


RULE_FIELDS = ("priority", "enabled", "counterparty_text", "counterparty_id", "account_id", "source", "min_amount", "max_amount",
               "pot_id", "times_applied")


def _do_rule_off(db, user, c, op):
    r = db.get(Rule, c.rule_id)
    if r is None or r.user_id != user.id:
        raise NotFound("Rule not found")
    old = {k: getattr(r, k) for k in RULE_FIELDS} | {"intent": r.intent.value, "direction": r.direction.value if r.direction else None}
    rules.delete(db, user.id, r.id)
    return f"Removed the rule for {old['counterparty_text'] or 'that payee'}", [{"s": "rule_add", "rule": old}]


def _do_payday(db, user, c, op):
    step = {"s": "payday", "day": user.income_day, "on": user.next_income_on.isoformat() if user.next_income_on else None}
    if c.date:
        user.next_income_on = _iso(c.date)
        text = f"Your next money arrives on {_nice(user.next_income_on)}"
    else:
        if not c.day or not 1 <= c.day <= 31:
            raise InvalidOperation("Give me a day from 1 to 31.")
        user.income_day, user.next_income_on = c.day, None
        text = f"Payday is day {c.day} of every month"
    db.flush()
    return text, [step]


def _do_settle(db, user, c, op):
    who = ledger._owned(db, Person, c.person_id, user.id)
    mine = select(LoanPayment.id).join(Loan, Loan.id == LoanPayment.loan_id).where(Loan.user_id == user.id)
    known = set(db.scalars(mine))
    n = loans.settle_offline(db, user.id, who.id)
    if not n:
        raise InvalidOperation(f"Nothing is open with {who.name}.")
    new = [i for i in db.scalars(mine) if i not in known]
    peers.push(db, user.id)
    return f"Everything with {who.name} is marked as settled", None if who.peer_person_id else [{"s": "payments_drop", "ids": new}]


def _do_loan_edit(db, user, c, op):
    loan = ledger._owned(db, Loan, c.loan_id, user.id)
    step = {"s": "loan", "id": loan.id, "amount": loan.principal, "due": loan.due_at.isoformat() if loan.due_at else None, "note": loan.note}
    extra = {}
    if (d := _iso(c.date)) is not None:
        extra["due_at"] = datetime.combine(d, time(12), A.PKT).astimezone(timezone.utc)
    if c.note:
        extra["note"] = c.note
    shared = loan.peer_loan_id is not None
    loans.update_loan(db, user.id, loan.id, principal=to_paisa(c.amount) if c.amount else None, **extra)
    bits = [A._money(loan.principal)] + ([f"due {_nice(d)}"] if d else [])
    return f"The loan with {loan.person} is now {', '.join(bits)}", None if shared else [step]


def _do_loan_off(db, user, c, op):
    who = ledger._owned(db, Loan, c.loan_id, user.id).person
    n = loans.delete_loan(db, user.id, c.loan_id)
    return f"Deleted the loan with {who}" + (f". {_count(n)} went back to Review" if n else ""), None


def _do_balance(db, user, c, op):
    r = ledger.reconcile(db, user.id, c.account_id, to_paisa(c.amount), adjust=True, operation_id=f"{op}:bal")
    if r.adjustment_entry_id is None:
        raise InvalidOperation("That already matches.")
    a = next(x for x in A._context(db, user.id).accounts if x.id == c.account_id)
    return f"{a.name} is now {A._money(r.confirmed_balance)}", [{"s": "reverse", "entry": r.adjustment_entry_id}]


def _do_moved(db, user, c, op):
    m = moves.mark_done(db, user.id, c.move_id)
    return f"Marked {A._money(m.amount)} as moved", None


def _do_voice(db, user, c, op):
    old, user.ask_voice = user.ask_voice, bool(c.on)
    db.flush()
    return "I'll reply out loud when you talk to me" if c.on else "I'll stick to text", [{"s": "voice", "on": bool(old)}]


_DO = {"unsort": _do_unsort, "remove": _do_remove, "restore": _do_restore, "label": _do_label, "sort": _do_sort,
       "pot_new": _do_pot_new, "pot_rename": _do_pot_edit, "pot_protect": _do_pot_edit, "pot_archive": _do_pot_edit,
       "label_new": _do_label_new, "label_rename": _do_label_edit, "label_archive": _do_label_edit,
       "limit": _do_limit, "limit_off": _do_limit_off, "bill_new": _do_bill_new, "bill_paid": _do_bill, "bill_off": _do_bill,
       "bill_edit": _do_bill, "rule_new": _do_rule_new, "rule_off": _do_rule_off, "payday": _do_payday, "settle": _do_settle,
       "loan_edit": _do_loan_edit, "loan_off": _do_loan_off, "balance": _do_balance, "moved": _do_moved, "voice": _do_voice}
DOES = tuple(_DO)
_PAST = {"unsort": "Sent {n} back to Review", "remove": "Removed {n}", "restore": "Brought back {n}", "label": "Labelled {n}",
         "sort": "Sorted {n}"}


def _did(db: Session, user_id: int, d: "A.Draft", text: str) -> str:
    """What was recorded, with the names the user knows: "Spent PKR 120 on Chai from Mess"."""
    amt = A._money(to_paisa(d.amount)) if d.amount else ""
    pots = {p.id: p.name for p in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.kind == PotKind.user))}
    accts = {a.id: a.name for a in A._context(db, user_id).accounts}
    if d.kind == "spend":
        return f"Spent {amt}" + (f" on {d.payee}" if d.payee else "") + (f" from {pots[d.pot_id]}" if d.pot_id in pots else "")
    if d.kind == "income":
        return f"Received {amt}" + (f" from {d.payee}" if d.payee else "") + (f" into {pots[d.pot_id]}" if d.pot_id in pots else "")
    if d.kind == "loan":
        return f"{'Lent' if d.direction == 'lent' else 'Borrowed'} {amt} {'to' if d.direction == 'lent' else 'from'} {d.person}"
    if d.kind == "repayment":
        return f"{d.person} paid you back {amt}" if d.direction == "they_paid_me" else f"Paid {d.person} back {amt}"
    if d.kind == "move":
        return f"Moved {amt} from {pots.get(d.pot_id, 'Not in a pot')} to {pots.get(d.to_pot_id, 'Not in a pot')}"
    if d.kind == "transfer":
        return f"Transferred {amt} from {accts.get(d.account_id, 'one account')} to {accts.get(d.to_account_id, 'the other')}"
    if d.kind == "sort":
        t = db.get(Transaction, d.transaction_id)
        return f"{name_of(t)} is now {'from' if t.direction == Direction.debit else 'in'} {pots.get(t.pot_id, 'Not in a pot yet')}" \
            if pots else f"Sorted {name_of(t)}"
    return text


def do(db: Session, user_id: int, d: "A.Draft", op: str) -> Outcome:
    """Carry out one draft, whatever kind it is, and log it with its undo. Doing `op` again changes nothing."""
    if d.kind == "change":
        known = {f.name for f in fields(Change)}
        return carry_out(db, user_id, Change(**{k: v for k, v in (d.change or {"do": ""}).items() if k in known}), op)
    row = done_before(db, user_id, op)
    if row is None:
        with atomic(db):
            text, steps = A.carry(db, user_id, d, op)
            row = log(db, user_id, op, _did(db, user_id, d, text), steps)
    return Outcome(row.text, [row])


def done_before(db: Session, user_id: int, op: str) -> AssistantAction | None:
    return db.scalar(select(AssistantAction).where(AssistantAction.user_id == user_id, AssistantAction.operation_id == op))


def log(db: Session, user_id: int, op: str, text: str, undo: list | None) -> AssistantAction:
    row = AssistantAction(user_id=user_id, operation_id=op, text=text[:300], undo=json.dumps(undo) if undo else None)
    db.add(row)
    db.flush()
    return row


def carry_out(db: Session, user_id: int, c: Change, op: str) -> Outcome:
    """Do one change and write down how to undo it, together. A batch is one unit per payment, so one that
    can't be done doesn't hold back the rest. Doing the same `op` again returns what was done the first time."""
    if c.do not in _DO:
        raise InvalidOperation("Unknown kind of change")
    if c.do in _PAST and not (c.ids if c.do != "sort" else c.items):
        raise InvalidOperation("Which payment?")
    jobs = [c]
    if c.do == "sort":
        jobs = [Change(do="sort", ids=[i["id"]], items=[i]) for i in c.items[:MAX_TARGETS]]
    elif c.do in _PAST:
        jobs = [Change(do=c.do, ids=[i], label_id=c.label_id, name=c.name) for i in dict.fromkeys(c.ids[:MAX_TARGETS])]
    out = Outcome("")
    for i, job in enumerate(jobs):
        sub = f"{op}.{i}" if len(jobs) > 1 else op
        row = done_before(db, user_id, sub)
        if row is None:
            try:
                with atomic(db):
                    user = db.get(User, user_id)
                    text, undo = _DO[job.do](db, user, job, sub)
                    row = log(db, user_id, sub, text, undo)
            except (InvalidOperation, NotFound, ledger.ProtectedPotError, ValueError) as exc:
                if len(jobs) == 1:
                    raise
                out.problems.append(str(exc))
                continue
        out.rows.append(row)
    out.text = out.rows[0].text if len(out.rows) == 1 else _PAST[c.do].format(n=_count(len(out.rows))) if out.rows else ""
    return out


# ------------------------------------------------------------------ undoing it

def _u_state(db, uid, s):
    _put_back(db, uid, s["id"], s["to"], s["expect"])


def _u_drop(db, uid, s):
    """A payment Ask Tally recorded: unsort it (which takes back its loan or repayment) and remove it."""
    t = ledger._owned(db, Transaction, s["id"], uid)
    if t.status == TxnStatus.assigned:
        ledger.check_unsort_cover(db, uid, t)
        ledger.unassign_transaction(db, uid, t.id)
    if t.status == TxnStatus.pending:
        ledger.discard_transaction(db, uid, t.id)


def _u_labels(db, uid, s):
    for tid, lid in s["set"]:
        t = ledger._owned(db, Transaction, tid, uid)
        if t.label_id == s["now"]:   # relabelled since: leave the newer choice
            t.label_id = lid
    if s.get("payee"):
        cp = db.get(Counterparty, s["payee"][0])
        if cp is not None and cp.user_id == uid and cp.label_id == s["now"]:
            cp.label_id = s["payee"][1]


def _u_pot_drop(db, uid, s):
    p = ledger._owned(db, Pot, s["id"], uid)
    if db.scalar(select(Posting.id).where(Posting.pot_id == p.id).limit(1)) is None \
            and db.scalar(select(Rule.id).where(Rule.pot_id == p.id).limit(1)) is None \
            and db.scalar(select(Commitment.id).where(Commitment.pot_id == p.id).limit(1)) is None \
            and db.scalar(select(Loan.id).where(Loan.pot_id == p.id).limit(1)) is None:
        db.delete(p)
    else:
        ledger.update_pot(db, uid, p.id, archived=True)


def _u_pot(db, uid, s):
    ledger.update_pot(db, uid, s["id"], name=s.get("name"), protected=s.get("protected"), archived=s.get("archived"))


def _u_label_edit(db, uid, s):
    labels.change(db, uid, s["id"], name=s.get("name"), archived=s.get("archived"))


def _u_limit(db, uid, s):
    if s["amount"] is not None:
        budget.set_limit(db, uid, LimitPeriod(s["period"]), s["amount"], s["pot"], s["label"])
    elif (cur := _limit(db, uid, s["period"], s["pot"], s["label"])) is not None:
        budget.delete_limit(db, uid, cur.id)


def _u_bill_drop(db, uid, s):
    for i in s["ids"]:
        b = db.get(Commitment, i)
        if b is not None and b.user_id == uid:
            db.delete(b)


def _set_bill(b: Commitment, f: dict) -> None:
    b.name, b.amount, b.due_date, b.pot_id, b.done, b.repeat = f["name"], f["amount"], _iso(f["due"]), f["pot"], f["done"], f["repeat"]


def _u_bill(db, uid, s):
    _set_bill(budget.owned_commitment(db, uid, s["id"]), s["to"])


def _u_bill_add(db, uid, s):
    b = Commitment(user_id=uid)
    _set_bill(b, s["bill"])
    db.add(b)


def _u_rule_drop(db, uid, s):
    rules.delete(db, uid, s["id"])


def _u_rule_add(db, uid, s):
    f = dict(s["rule"])
    r = Rule(user_id=uid, intent=Intent(f.pop("intent")), direction=Direction(d) if (d := f.pop("direction")) else None, **f)
    rules.validate(db, uid, r)
    db.add(r)


def _u_payday(db, uid, s):
    u = db.get(User, uid)
    u.income_day, u.next_income_on = s["day"], _iso(s["on"]) if s["on"] else None


def _u_payments_drop(db, uid, s):
    for i in s["ids"]:
        p = db.get(LoanPayment, i)
        if p is not None and p.loan.user_id == uid:
            peers.payment_removed(db, p)
            p.loan.payments.remove(p)


def _u_loan(db, uid, s):
    loans.update_loan(db, uid, s["id"], principal=s["amount"], note=s["note"],
                      due_at=datetime.fromisoformat(s["due"]) if s["due"] else None)


def _u_loan_drop(db, uid, s):
    loan = ledger._owned(db, Loan, s["id"], uid)
    if loan.payments:
        raise InvalidOperation(f"The loan with {loan.person} has repayments now, so I left it.")
    loans.delete_loan(db, uid, loan.id)


def _u_reverse(db, uid, s):
    ledger.reverse_entry(db, uid, s["entry"])


def _u_move(db, uid, s):
    ledger.reallocate(db, uid, s["from"], s["to"], s["amount"], confirm_protected=True)


def _u_voice(db, uid, s):
    db.get(User, uid).ask_voice = s["on"]


_UNDO = {"state": _u_state, "drop": _u_drop, "labels": _u_labels, "pot_drop": _u_pot_drop, "pot": _u_pot, "label_edit": _u_label_edit,
         "limit": _u_limit, "bill_drop": _u_bill_drop, "bill": _u_bill, "bill_add": _u_bill_add, "rule_drop": _u_rule_drop,
         "rule_add": _u_rule_add, "payday": _u_payday, "payments_drop": _u_payments_drop, "loan": _u_loan, "loan_drop": _u_loan_drop,
         "reverse": _u_reverse, "move": _u_move, "voice": _u_voice}


def undo(db: Session, user_id: int, rows: list[AssistantAction]) -> Outcome:
    """Put back these changes, newest first, each as one unit: all of a change is undone or none of it."""
    out = Outcome("")
    for row in sorted(rows, key=lambda r: -r.id):
        if row.undone_at is not None:
            out.rows.append(row)   # tapped twice: it is undone, which is what they asked for
            continue
        if not row.undo:
            out.problems.append(f"I can't undo this one: {_lower(row.text)}.")
            continue
        try:
            with atomic(db):
                had = {k: v for k, v in ledger.balances(db, user_id).pots.items()}
                for step in reversed(json.loads(row.undo)):
                    _UNDO[step["s"]](db, user_id, step)
                    db.flush()
                _solvent(db, user_id, had)
                row.undone_at = datetime.now(timezone.utc)
            out.rows.append(row)
        except (InvalidOperation, NotFound, ledger.ProtectedPotError, ValueError) as exc:
            out.problems.append(str(exc))
    if out.rows:
        out.text = f"Undone: {_lower(out.rows[0].text)}" if len(out.rows) == 1 else f"Undone: {len(out.rows)} changes"
    return out


def _lower(text: str) -> str:
    """"Sent PKR 950..." → "sent PKR 950...", leaving names and PKR as they are."""
    first = text.split(" ", 1)[0]
    return text[:1].lower() + text[1:] if first in _VERBS else text


_VERBS = {"Sent", "Removed", "Brought", "Labelled", "Took", "Split", "Sorted", "Made", "Renamed", "Closed", "Archived", "Added", "Marked",
          "Deleted", "Everything", "New", "Payday", "Your", "The", "Spent", "Received", "Lent", "Borrowed", "Paid", "Moved", "Transferred", "Opened"}


def _solvent(db: Session, user_id: int, had: dict[int, int]) -> None:
    """Undoing must not take money out of a pot that has been spent or moved since (counted twice)."""
    now = ledger.balances(db, user_id).pots
    for pot in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.kind != PotKind.pending)):
        if now.get(pot.id, 0) < 0 and now.get(pot.id, 0) < had.get(pot.id, 0):
            name = "Not in a pot" if pot.kind == PotKind.unallocated else pot.name
            raise InvalidOperation(f"I can't undo that now: the money has been used since, and {name} would go below zero.")


def last_group(db: Session, user_id: int) -> list[AssistantAction]:
    """Everything the last message (or tap) that changed something did, for "undo that"."""
    since = datetime.now(timezone.utc) - timedelta(days=2)
    last = db.scalar(select(AssistantAction).where(AssistantAction.user_id == user_id, AssistantAction.undone_at.is_(None),
                                                   AssistantAction.created_at >= since).order_by(AssistantAction.id.desc()).limit(1))
    if last is None:
        return []
    group = last.operation_id.rsplit(":", 1)[0]
    return list(db.scalars(select(AssistantAction).where(
        AssistantAction.user_id == user_id, AssistantAction.undone_at.is_(None),
        AssistantAction.operation_id.startswith(group + ":", autoescape=True))))
