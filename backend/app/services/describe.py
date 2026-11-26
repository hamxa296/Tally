"""Describe one payment in Review in your own words (typed or spoken) and Tally sorts it.

"lunch with Ali, split 50/50, he owes me, food" becomes a plan for that one transaction: which parts it
splits into, which pot pays, the label, and who owes what. The model only proposes; the server matches
every name to the user's real pots, labels, people and loans, makes the parts add up exactly, and
returns the plan for one-tap confirmation. Confirming goes through the same services as the Review card
(assign, loans, split, transfer), so every normal check still applies.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Direction, Intent, Loan, LoanDirection, Pot, Transaction, TxnStatus
from app.money import to_paisa
from app.services import assistant as A
from app.services import ledger, loans
from app.services.ledger import InvalidOperation

OUT_KINDS = {"spend", "lent", "repayment", "transfer", "other"}
IN_KINDS = {"income", "borrowed", "repayment", "transfer", "other"}


@dataclass
class PlanPart:
    kind: str                     # spend | income | lent | borrowed | repayment | transfer | other
    amount: str                   # PKR, two decimals
    pot_id: int | None = None
    label_id: int | None = None
    person: str | None = None
    loan_id: int | None = None    # repayment: the open loan it pays off
    claim: bool = False           # lent on behalf of a society/group, to claim back
    to_account_id: int | None = None  # transfer: the user's other account
    text: str = ""                # one plain line, shown on the confirm card


@dataclass
class Plan:
    transaction_id: int
    parts: list[PlanPart]
    reply: str | None = None
    missing: list[str] = field(default_factory=list)   # what the user still has to choose: "pot", "account", "amounts"


_RULES = """You are Tally, sorting ONE bank payment for a Pakistani university student. They describe it in their own
words (English or Roman Urdu, often voice-typed, so expect sloppy grammar). Turn it into a plan.

Answer with ONE JSON object and nothing else:
{"reply": "<at most one short sentence about anything you assumed, or empty>",
 "parts": [{"type": "...", "amount": N or null, "share": 0..1 or null, "pot": "", "label": "", "person": "",
            "claim": false, "account": ""}]}

Part types. For money OUT: spend (the user's own spending), lent (paid for someone who will pay the user
back; one part per person), repayment (the user paying back money they owed), transfer (to their own other
account, name it in "account"), other. For money IN: income (allowance, salary, gift), borrowed (someone
lent the user money), repayment (someone paying the user back), transfer, other.

Rules:
- Usually one part. Use several only when the money is shared or mixed ("split with Ali", "half was for
  Saad", "1500 food and 500 laundry"). The parts must cover the whole payment.
- Give "amount" when the user says a number for that part; otherwise "share" (0.5 for half, 1/3 for three
  ways). Leave both null to share the rest equally.
- "split 50/50 with Ali, he owes me" on money out → spend share 0.5 + lent share 0.5 person Ali.
- "I paid for everyone, X, Y owe me" → one spend part for the user plus one lent part per friend, equal
  shares, unless the user says they didn't eat/use it themselves. With a head-count ("4 of us"), each
  person is 1/N; a share nobody pays back (a treat) belongs to the user's spend.
- "pot" is where the money comes from (money out) or goes into (money in). "label" is what spending was
  for. "put it in Food" could mean either; if Food is a pot use it as the pot, if it's a label use it as
  the label, if both, use both. Pick a pot or label only from the user's lists; leave it empty otherwise.
- "claim": true only for money spent on behalf of a society, club or group that will reimburse.
- Use people's saved spelling when it matches. Never invent amounts.

Examples (money out PKR 2,000 at "Cheezious"):
"lunch with ali split 50/50 he owes me, food" → {"reply":"","parts":[{"type":"spend","share":0.5,"label":"Food","pot":"Food"},{"type":"lent","share":0.5,"person":"Ali","pot":"Food"}]}
"sab ka khana tha, hamza aur saad mujhe denge" → {"reply":"Split three ways.","parts":[{"type":"spend","share":0.3333},{"type":"lent","share":0.3333,"person":"Hamza"},{"type":"lent","share":0.3334,"person":"Saad"}]}
"four of us ate, usman and bilal owe me, zain was my treat" → {"reply":"Your share and Zain's are yours; Usman and Bilal owe you a quarter each.","parts":[{"type":"spend","share":0.5},{"type":"lent","share":0.25,"person":"Usman"},{"type":"lent","share":0.25,"person":"Bilal"}]}
"1500 mess, 500 was for saad" → {"reply":"","parts":[{"type":"spend","amount":1500,"pot":"Mess","label":"Food"},{"type":"lent","amount":500,"person":"Saad","pot":"Mess"}]}
"paying back usman" → {"reply":"","parts":[{"type":"repayment","person":"Usman"}]}
"""


def _prompt(db: Session, user_id: int, ctx: A._Ctx, t: Transaction) -> str:
    b = ledger.balances(db, user_id)
    out = t.direction == Direction.debit
    acct = next((a.name for a in ctx.accounts if a.id == t.account_id), "an account")
    open_loans = [v for v in loans.list_registered(db, user_id) if v.outstanding > 0]
    owed = "; ".join(f"{v.loan.person} {'owes the user' if v.loan.direction == LoanDirection.lent else 'is owed by the user'} "
                     f"{A._money(v.outstanding)}" for v in open_loans[:15]) or "none"
    pots = "; ".join(f"{p.name} ({A._money(b.pots.get(p.id, 0))}{', protected' if p.protected else ''})" for p in ctx.pots) or "none"
    when = t.occurred_at.astimezone(A.PKT)
    return (_RULES +
            f"\nThe payment: money {'OUT' if out else 'IN'}, {A._money(t.amount)}, "
            f"{'to' if out else 'from'} \"{(t.counterparty or 'unknown')[:60]}\", {when.strftime('%a %d %b %Y, %H:%M')}, "
            f"{acct}{f', bank category {t.category}' if t.category else ''}.\n"
            f"Pots (balance): {pots}.\n"
            f"Labels: {', '.join(x.name for x in ctx.labels) or 'none'}.\n"
            f"People: {', '.join(p.name for p in ctx.people) or 'none'}.\n"
            f"Accounts: {', '.join(a.name for a in ctx.accounts)}.\n"
            f"Open loans: {owed}.\n")


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def _split_amounts(total: int, raw: list[dict]) -> list[int] | None:
    """Paisa for each part, adding up to the total exactly; None if the user's numbers don't fit.
    A part has an amount, a share of the whole payment, or neither (it shares what is left equally)."""
    if len(raw) == 1:
        return [total]
    out: list[int | None] = []
    shares: list[int] = []
    for i, a in enumerate(raw):
        amt, share = _num(a.get("amount")), _num(a.get("share"))
        if amt is not None:
            out.append(round(amt * 100))
        elif share is not None and share <= 1:
            out.append(round(total * share))
            shares.append(i)
        else:
            out.append(None)
    free = [i for i, x in enumerate(out) if x is None]
    rest = total - sum(x for x in out if x is not None)
    if free:
        each = rest // len(free)
        for i in free:
            out[i] = each
        out[free[-1]] += rest - each * len(free)
    elif shares and abs(rest) <= total // 100:   # "0.33 + 0.33 + 0.33": rounding lands on the last share
        out[shares[-1]] += rest
    vals = [x or 0 for x in out]
    spend = [i for i, a in enumerate(raw) if a.get("type") == "spend"]
    if sum(vals) != total and len(spend) == 1:
        # Shares for friends that don't cover the bill ("4 of us, two pay me back, one was my treat"), or a
        # spend given as the whole bill: the user's own spending is whatever the others don't owe.
        others = sum(v for i, v in enumerate(vals) if i != spend[0])
        if 0 < others < total and all(v > 0 for i, v in enumerate(vals) if i != spend[0]):
            vals[spend[0]] = total - others
    return vals if sum(vals) == total and all(x > 0 for x in vals) else None


def _loan_for(db: Session, user_id: int, person: str | None, want: LoanDirection, amount: int) -> int | None:
    key = A._norm(person or "")
    if not key:
        return None
    rows = [l for l in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.direction == want)
                                  .order_by(Loan.started_at, Loan.id))
            if l.principal - sum(p.amount for p in l.payments) > 0]
    mine = [l for l in rows if A._norm(l.person) == key] or [l for l in rows if key in A._norm(l.person)]
    fit = next((l for l in mine if l.principal - sum(p.amount for p in l.payments) >= amount), None)
    return fit.id if fit else None


def _line(p: PlanPart, out: bool, pots: dict[int, str], labels: dict[int, str], accounts: dict[int, str]) -> str:
    amt = A._money(to_paisa(p.amount))
    where = f" from {pots[p.pot_id]}" if out and p.pot_id in pots else f" into {pots[p.pot_id]}" if p.pot_id in pots else ""
    tag = f" · {labels[p.label_id]}" if p.label_id in labels else ""
    if p.kind == "spend":
        return f"{amt} spending{where}{tag}"
    if p.kind == "income":
        return f"{amt} income{where}"
    if p.kind == "lent":
        return f"{amt} {'to claim back from' if p.claim else 'lent to'} {p.person}{where} ({p.person} owes you)"
    if p.kind == "borrowed":
        return f"{amt} borrowed from {p.person}{where} (you owe {p.person})"
    if p.kind == "repayment":
        return (f"{amt} paying back {p.person}{where}" if out else f"{amt} {p.person} paid you back{where}")
    if p.kind == "transfer":
        return f"{amt} transfer {'to' if out else 'from'} {accounts.get(p.to_account_id, 'your other account')}"
    return f"{amt} other{where}"


def plan(db: Session, settings: Settings, user_id: int, txn_id: int, text: str, default_pot_id: int | None = None,
         history: list[dict] | None = None, call=None) -> Plan:
    t = ledger._owned(db, Transaction, txn_id, user_id)
    if t.status != TxnStatus.pending or t.parent_id is not None:
        raise InvalidOperation("This payment is already sorted")
    ctx = A._context(db, user_id)
    messages = [{"role": "system", "content": _prompt(db, user_id, ctx, t)}, *A._history(history),
                {"role": "user", "content": text.strip()[:500]}]
    resp = call(messages) if call else A._complete(settings, messages)[0]
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    body = (msg.get("content") or "").strip()
    if body.startswith("```"):
        body = body.strip("`").removeprefix("json").strip()
    try:
        import json
        data = json.loads(body) if body.startswith("{") else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return build(db, user_id, ctx, t, data, default_pot_id)


def build(db: Session, user_id: int, ctx: A._Ctx, t: Transaction, data: dict, default_pot_id: int | None) -> Plan:
    out = t.direction == Direction.debit
    allowed = OUT_KINDS if out else IN_KINDS
    raw = [a for a in (data.get("parts") or []) if isinstance(a, dict) and a.get("type") in allowed][:12]
    reply = data.get("reply") if isinstance(data.get("reply"), str) else None
    if not raw:
        return Plan(t.id, [], reply or "I couldn't work that out. Try “lunch with Ali, split 50/50, Food”.", ["parts"])
    if len(raw) > 1 and any(a.get("type") == "transfer" for a in raw):
        raw = [a for a in raw if a.get("type") == "transfer"][:1]   # a transfer is never split
    amounts = _split_amounts(t.amount, raw)
    missing: list[str] = []
    if amounts is None:
        amounts = [t.amount // len(raw)] * len(raw)
        amounts[-1] += t.amount - sum(amounts)
        missing.append("amounts")
        reply = (reply + " " if reply else "") + f"Those amounts didn't add up to {A._money(t.amount)}, so I split it evenly. Check the amounts."
    choices = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.archived.is_(False)))}
    default = default_pot_id if default_pot_id in choices else None
    first_pot = next((A._pot(ctx, a.get("pot")) for a in raw if A._pot(ctx, a.get("pot"))), None)
    parts: list[PlanPart] = []
    for a, paisa in zip(raw, amounts):
        kind = a["type"]
        pot = A._pot(ctx, a.get("pot"))
        label = A._label(ctx, a.get("label"))
        if label is None and pot is not None:   # "put it in Food": a pot that shares a label's name
            label = A._label(ctx, next(p.name for p in ctx.pots if p.id == pot)) if kind == "spend" else None
        if pot is None and kind == "spend" and label is not None:
            pot = A._pot(ctx, next(x.name for x in ctx.labels if x.id == label))
        if kind in ("income", "borrowed") and pot is None:
            pot = ctx.unallocated_id
        if pot is None and kind != "transfer":
            pot = first_pot or default
        person = A._person(ctx, a.get("person")) if kind in ("lent", "borrowed", "repayment") else None
        p = PlanPart(kind, f"{paisa / 100:.2f}", pot_id=pot if kind != "transfer" else None,
                     label_id=label if kind in ("spend", "other") and out else None, person=person,
                     claim=bool(a.get("claim")) and kind == "lent")
        if kind in ("lent", "borrowed", "repayment") and not person:
            p.person = (t.counterparty or "").strip()[:120] or None
            if not p.person:
                missing.append("person")
        if kind == "repayment":
            p.loan_id = _loan_for(db, user_id, p.person, LoanDirection.borrowed if out else LoanDirection.lent, paisa)
            if p.pot_id is None and p.loan_id is not None:   # back into the pot the loan came from
                p.pot_id = db.get(Loan, p.loan_id).pot_id or (ctx.unallocated_id if not out else None)
            if p.loan_id is None:
                missing.append("loan")
                reply = (reply + " " if reply else "") + f"I couldn't find an open loan with {p.person or 'them'} that covers this."
        if kind == "transfer":
            p.to_account_id = A._match(a.get("account"), [(x.id, x.name) for x in ctx.accounts if x.id != t.account_id]
                                       + [(x.id, x.institution or "") for x in ctx.accounts if x.institution and x.id != t.account_id])
            others = [x for x in ctx.accounts if x.id != t.account_id]
            if p.to_account_id is None and len(others) == 1:
                p.to_account_id = others[0].id
            if p.to_account_id is None:
                missing.append("account")
        if p.pot_id is None and kind != "transfer":
            missing.append("pot")
        parts.append(p)
    pots = {p.id: (p.name if p.kind.value == "user" else "Not in a pot yet") for p in choices.values()}
    labels = {x.id: x.name for x in ctx.labels}
    accts = {x.id: x.name for x in ctx.accounts}
    for p in parts:
        p.text = _line(p, out, pots, labels, accts)
    return Plan(t.id, parts, (reply or "").strip()[:300] or None, sorted(set(missing)))


INTENT = {("spend", True): Intent.purchase, ("other", True): Intent.other, ("other", False): Intent.other,
          ("income", False): Intent.income, ("lent", True): Intent.loan_given, ("repayment", True): Intent.loan_given,
          ("repayment", False): Intent.loan_repayment}


def apply(db: Session, user_id: int, txn_id: int, parts: list[PlanPart], fill_pot_id: int | None,
          operation_id: str | None = None) -> str:
    """Carry out a confirmed plan. Pots the plan left open take the pot chosen on the card."""
    from app.services import labels as label_svc
    from app.services import peers, splits
    t = ledger._owned(db, Transaction, txn_id, user_id)
    out = t.direction == Direction.debit
    if not parts:
        raise InvalidOperation("Nothing to sort")
    total = sum(to_paisa(p.amount) for p in parts)
    if total != t.amount:
        raise InvalidOperation(f"The parts add up to {A._money(total)}, not {A._money(t.amount)}")
    for p in parts:
        if p.kind not in (OUT_KINDS if out else IN_KINDS):
            raise InvalidOperation("That kind of part doesn't fit this payment")
        if p.pot_id is None and p.kind != "transfer":
            p.pot_id = fill_pot_id
            if p.pot_id is None:
                raise InvalidOperation("Choose a pot")
    if len(parts) == 1:
        p = parts[0]
        if p.kind == "transfer":
            ledger.complete_transfer(db, user_id, t.id, p.to_account_id)
            return "Recorded as a transfer"
        if p.kind in ("lent", "borrowed", "repayment"):
            action = {"lent": "lend", "borrowed": "borrow"}.get(p.kind, "repay")
            if action == "repay" and p.loan_id is None:
                raise InvalidOperation(f"No open loan with {p.person or 'them'} to repay")
            loans.sort_as_loan(db, user_id, t.id, action=loans.LoanAction(action), pot_id=p.pot_id,
                               loan_id=p.loan_id if action == "repay" else None, person=p.person,
                               kind="claim" if p.claim else "loan")
            peers.push(db, user_id)
            return p.text or "Sorted"
        ledger.assign_transaction(db, user_id, t.id, INTENT[(p.kind, out)], p.pot_id, operation_id=operation_id)
        if p.label_id is not None:
            label_svc.set_label(db, user_id, t.id, p.label_id)
        return p.text or "Sorted"
    if any(p.kind == "transfer" for p in parts):
        raise InvalidOperation("A transfer can't be split")
    if any(p.kind == "borrowed" for p in parts):
        raise InvalidOperation("Money you borrowed can't be one part of a split yet. Sort it as a loan.")
    if any(p.claim for p in parts):
        raise InvalidOperation("Claims can't be one part of a split yet. Sort it as a claim on its own.")
    split_parts = []
    for p in parts:
        if p.kind == "repayment" and p.loan_id is None:
            raise InvalidOperation(f"No open loan with {p.person or 'them'} to repay")
        pot = db.get(Pot, p.pot_id)
        split_parts.append(splits.Part(
            amount=to_paisa(p.amount), intent=INTENT[(p.kind, out)], pot_id=p.pot_id,
            loan_id=p.loan_id if p.kind == "repayment" else None,
            person=p.person if p.kind == "lent" else None,
            account_id=None if pot is not None and pot.account_id is not None else t.account_id))
    splits.split_transaction(db, user_id, t.id, split_parts, operation_id=operation_id)
    kids = list(db.scalars(select(Transaction).where(Transaction.parent_id == t.id).order_by(Transaction.id)))
    for p, kid in zip(parts, kids[-len(parts):]):
        if p.label_id is not None:
            label_svc.set_label(db, user_id, kid.id, p.label_id, remember=False)
    peers.push(db, user_id)
    return "Split into " + "; ".join(p.text for p in parts if p.text)


def plan_dict(p: Plan) -> dict:
    return asdict(p)
