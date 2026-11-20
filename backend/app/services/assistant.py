"""Ask Tally: describe money in plain words, get editable drafts, confirm them (REQ-AI-01 to -06).

Built for speed: exactly one model call per message. The model only *proposes* tool calls; the server
turns them into drafts, matches names to the user's real accounts, pots, people and unsorted payments,
and returns them for review. Nothing is written until the user confirms, and confirming goes through
the same ledger services (and checks) as the normal forms.

What the model sees: today's date and the *names* of the user's accounts, pots and people, plus the
payee, amount and date of up to 15 unsorted payments. Never balances, emails or account numbers.
"""
from __future__ import annotations

import difflib
import http.client
import json
import logging
import re
import urllib.error
import uuid
import urllib.parse
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (Account, Direction, Intent, Loan, LoanDirection, Person, Pot, PotKind, Transaction,
                        TxnStatus)
from app.money import to_paisa, to_pkr
from app.services import ledger, loans
from app.services.ledger import InvalidOperation

log = logging.getLogger(__name__)
PKT = timezone(timedelta(hours=5))


class AssistantUnavailable(Exception):
    """No key, quota used up, or the provider is down: the normal forms still work."""


# ------------------------------------------------------------------ tools the model may call

def _tool(name: str, desc: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required, "additionalProperties": False}}}


_AMT = {"type": "number", "description": "Rupees, e.g. 1250 or 99.5"}
_DATE = {"type": "string", "description": "YYYY-MM-DD; omit for today"}
TOOLS = [
    _tool("record_spending", "Money the user paid out for something.",
          {"amount": _AMT, "account": {"type": "string"}, "payee": {"type": "string"},
           "pot": {"type": "string", "description": "Which pot paid for it"}, "date": _DATE},
          ["amount"]),
    _tool("record_income", "Money the user received that is not a loan or repayment (allowance, salary, gift).",
          {"amount": _AMT, "account": {"type": "string"}, "payer": {"type": "string"},
           "pot": {"type": "string"}, "date": _DATE}, ["amount"]),
    _tool("record_loan", "A new loan. lent = user gave money and is owed; borrowed = user received money and owes. "
          "Give account only if money actually moved through one of the user's accounts.",
          {"direction": {"type": "string", "enum": ["lent", "borrowed"]}, "person": {"type": "string"},
           "amount": _AMT, "account": {"type": "string"}, "pot": {"type": "string"}, "date": _DATE,
           "note": {"type": "string"}}, ["direction", "person", "amount"]),
    _tool("record_repayment", "Paying back an existing loan. they_paid_me = the person repaid the user; "
          "i_paid_them = the user repaid the person.",
          {"direction": {"type": "string", "enum": ["they_paid_me", "i_paid_them"]}, "person": {"type": "string"},
           "amount": _AMT, "account": {"type": "string"}, "pot": {"type": "string"}, "date": _DATE},
          ["direction", "person", "amount"]),
    _tool("move_between_pots", "Move money from one pot to another (no bank movement).",
          {"from_pot": {"type": "string"}, "to_pot": {"type": "string"}, "amount": _AMT},
          ["from_pot", "to_pot", "amount"]),
    _tool("transfer_between_accounts", "Move money between two of the user's own accounts.",
          {"from_account": {"type": "string"}, "to_account": {"type": "string"}, "amount": _AMT},
          ["from_account", "to_account", "amount"]),
    _tool("sort_pending", "Put an unsorted payment from the list into a pot.",
          {"transaction_id": {"type": "integer"}, "pot": {"type": "string"}}, ["transaction_id", "pot"]),
    _tool("check_afford", "Answer 'can I afford X' without changing anything.",
          {"amount": _AMT, "pot": {"type": "string"}}, ["amount"]),
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


# ------------------------------------------------------------------ drafts

@dataclass
class Draft:
    kind: str                     # spend | income | loan | repayment | move | transfer | sort
    amount: str | None = None
    account_id: int | None = None
    to_account_id: int | None = None
    pot_id: int | None = None
    to_pot_id: int | None = None
    person: str | None = None
    direction: str | None = None  # loans: lent|borrowed; repayments: they_paid_me|i_paid_them
    payee: str | None = None
    note: str | None = None
    date: str | None = None       # YYYY-MM-DD, Pakistan time
    transaction_id: int | None = None
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Parsed:
    drafts: list[Draft]
    reply: str | None = None
    model: str | None = None


@dataclass
class _Ctx:
    accounts: list[Account]
    pots: list[Pot]
    people: list[Person]
    pending: list[Transaction]
    unallocated_id: int | None


def _context(db: Session, user_id: int) -> _Ctx:
    accounts = list(db.scalars(select(Account).where(Account.user_id == user_id, Account.archived.is_(False))
                               .order_by(Account.id)))
    all_pots = list(db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.archived.is_(False)).order_by(Pot.id)))
    pots = [p for p in all_pots if p.kind == PotKind.user]
    unalloc = next((p.id for p in all_pots if p.kind == PotKind.unallocated), None)
    people = list(db.scalars(select(Person).where(Person.user_id == user_id).order_by(Person.name)))
    pending = list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending, Transaction.parent_id.is_(None))
        .order_by(Transaction.occurred_at.desc()).limit(15)))
    return _Ctx(accounts, pots, people, pending, unalloc)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _match(name: str | None, options: list[tuple[int, str]]) -> int | None:
    """Exact, then prefix/contains, then close spelling. Ambiguous or unknown → None (the user picks)."""
    n = _norm(name or "")
    if not n:
        return None
    # The same row can appear under two labels (name and bank): count distinct rows, not labels.
    exact = {i for i, o in options if _norm(o) == n}
    if len(exact) == 1:
        return exact.pop()
    part = {i for i, o in options if _norm(o).startswith(n) or n in _norm(o)}
    if len(part) == 1:
        return part.pop()
    close = difflib.get_close_matches(n, list({_norm(o) for _, o in options}), n=3, cutoff=0.75)
    ids = {i for i, o in options if _norm(o) in close}
    if len(ids) == 1:
        return ids.pop()
    return None


def _account(ctx: _Ctx, name: str | None) -> int | None:
    if not name and len(ctx.accounts) == 1:
        return ctx.accounts[0].id  # one account: no need to ask
    opts = [(a.id, a.name) for a in ctx.accounts] + [(a.id, a.institution or "") for a in ctx.accounts if a.institution]
    return _match(name, opts)


def _pot(ctx: _Ctx, name: str | None) -> int | None:
    return _match(name, [(p.id, p.name) for p in ctx.pots])


def _person(ctx: _Ctx, name: str | None) -> str | None:
    """Known people are matched to their saved spelling; a new name is kept as typed."""
    if not name or not name.strip():
        return None
    pid = _match(name, [(p.id, p.name) for p in ctx.people])
    return next((p.name for p in ctx.people if p.id == pid), name.strip()[:120])


def _amount(v) -> str | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return f"{x:.2f}" if 0 < x < 1e10 else None


def _date(v) -> str | None:
    if not v:
        return None
    try:
        d = datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    today = datetime.now(PKT).date()
    return d.isoformat() if datetime(2000, 1, 1).date() <= d <= today else None


def _draft(ctx: _Ctx, name: str, a: dict) -> Draft | str | None:
    amt = _amount(a.get("amount"))
    if name == "record_spending":
        d = Draft("spend", amt, account_id=_account(ctx, a.get("account")), pot_id=_pot(ctx, a.get("pot")),
                  payee=(a.get("payee") or "").strip()[:200] or None, date=_date(a.get("date")))
        need = ["amount", "account_id", "pot_id"]
    elif name == "record_income":
        d = Draft("income", amt, account_id=_account(ctx, a.get("account")),
                  pot_id=_pot(ctx, a.get("pot")) or ctx.unallocated_id,
                  payee=(a.get("payer") or "").strip()[:200] or None, date=_date(a.get("date")))
        need = ["amount", "account_id"]
    elif name == "record_loan":
        moved = bool(a.get("account"))
        d = Draft("loan", amt, account_id=_account(ctx, a.get("account")) if moved else None,
                  pot_id=_pot(ctx, a.get("pot")), person=_person(ctx, a.get("person")),
                  direction=a.get("direction") if a.get("direction") in ("lent", "borrowed") else None,
                  note=(a.get("note") or "").strip()[:300] or None, date=_date(a.get("date")))
        need = ["amount", "person", "direction"] + (["account_id"] if moved else [])
        if moved and d.direction == "lent":
            need.append("pot_id")
    elif name == "record_repayment":
        d = Draft("repayment", amt, account_id=_account(ctx, a.get("account")), pot_id=_pot(ctx, a.get("pot")),
                  person=_person(ctx, a.get("person")), date=_date(a.get("date")),
                  direction=a.get("direction") if a.get("direction") in ("they_paid_me", "i_paid_them") else None)
        need = ["amount", "person", "direction", "account_id"]
    elif name == "move_between_pots":
        d = Draft("move", amt, pot_id=_pot(ctx, a.get("from_pot")), to_pot_id=_pot(ctx, a.get("to_pot")))
        need = ["amount", "pot_id", "to_pot_id"]
    elif name == "transfer_between_accounts":
        d = Draft("transfer", amt, account_id=_account(ctx, a.get("from_account")),
                  to_account_id=_match(a.get("to_account"), [(x.id, x.name) for x in ctx.accounts]
                                       + [(x.id, x.institution or "") for x in ctx.accounts if x.institution]))
        need = ["amount", "account_id", "to_account_id"]
    elif name == "sort_pending":
        tid = a.get("transaction_id")
        t = next((x for x in ctx.pending if x.id == tid), None)
        if t is None:
            return None  # the model named a payment that isn't in the list: drop it
        d = Draft("sort", to_pkr(t.amount), transaction_id=t.id, pot_id=_pot(ctx, a.get("pot")),
                  payee=t.counterparty, direction="out" if t.direction == Direction.debit else "in",
                  account_id=t.account_id)
        need = ["pot_id"]
    else:
        return None
    d.missing = [k for k in need if getattr(d, k) in (None, "")]
    return d


def _afford(db: Session, user_id: int, ctx: _Ctx, a: dict) -> str:
    amt = _amount(a.get("amount"))
    if amt is None:
        return "How much is it?"
    paisa = to_paisa(amt)
    pot_id = _pot(ctx, a.get("pot"))
    b = ledger.balances(db, user_id)
    if pot_id is None:
        free = sum(v for k, v in b.pots.items() if k in {p.id for p in ctx.pots if not p.protected}) + \
            b.pots.get(ctx.unallocated_id or -1, 0)
        verdict = "Yes" if free >= paisa else "Not without dipping into protected money"
        return f"{verdict}: PKR {amt} against PKR {to_pkr(free)} free to spend."
    p = ledger.preview_spend(db, user_id, pot_id, paisa)
    name = next(x.name for x in ctx.pots if x.id == pot_id)
    if p.pot_balance_after >= 0:
        return f"Yes. {name} has PKR {to_pkr(p.pot_balance)}; after this it would have PKR {to_pkr(p.pot_balance_after)}."
    return f"Not from {name}: it has PKR {to_pkr(p.pot_balance)}, PKR {to_pkr(-p.pot_balance_after)} short."


# ------------------------------------------------------------------ the model call

def _prompt(ctx: _Ctx) -> str:
    today = datetime.now(PKT).date()
    pend = "; ".join(f"#{t.id} {'out' if t.direction == Direction.debit else 'in'} PKR {to_pkr(t.amount)} "
                     f"{(t.counterparty or 'unknown')[:40]} {t.occurred_at.astimezone(PKT).date().isoformat()}"
                     for t in ctx.pending) or "none"
    return (
        "You turn a student's short note about their money into tool calls for the budgeting app Tally. "
        "Call one tool per money event the note describes; never invent amounts or people. "
        "Use the user's own names for accounts and pots when they match. If the note asks a question you "
        "cannot answer with check_afford, or describes nothing to record, reply in one short sentence instead. "
        "Rs, PKR, k (=1000) are rupees. Understand Roman Urdu (e.g. 'diye'=gave, 'liye'=took, 'wapis'=back).\n"
        f"Today: {today.isoformat()} ({today.strftime('%A')}).\n"
        f"Accounts: {', '.join(a.name for a in ctx.accounts) or 'none'}.\n"
        f"Pots: {', '.join(p.name for p in ctx.pots) or 'none'}.\n"
        f"People: {', '.join(p.name for p in ctx.people) or 'none'}.\n"
        f"Unsorted payments: {pend}."
    )


_conn: "http.client.HTTPSConnection | None" = None  # reused while the server stays warm: skips a TLS handshake


def _post(settings: Settings, path: str, payload: bytes, timeout: float,
          content_type: str = "application/json") -> dict:
    """POST over a kept-alive HTTPS connection; one reconnect if the old one was dropped."""
    global _conn
    url = urllib.parse.urlsplit(settings.groq_base_url.rstrip("/") + path)
    headers = {"Authorization": f"Bearer {settings.groq_api_key}", "Content-Type": content_type,
               "Connection": "keep-alive"}
    for attempt in (0, 1):
        if _conn is None or (_conn.host, _conn.port) != (url.hostname, url.port or (443 if url.scheme == "https" else 80)):
            cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
            _conn = cls(url.hostname, url.port, timeout=timeout)
        _conn.timeout = timeout
        if _conn.sock is not None:
            _conn.sock.settimeout(timeout)
        try:
            _conn.request("POST", url.path, body=payload, headers=headers)
            r = _conn.getresponse()
            data = r.read()
        except (http.client.HTTPException, ConnectionError, OSError):
            _conn.close()
            _conn = None
            if attempt:
                raise
            continue
        if r.status >= 400:
            raise urllib.error.HTTPError(path, r.status, r.reason, {}, None)
        return json.loads(data)
    raise ConnectionError("unreachable")


def _call(settings: Settings, model: str, messages: list[dict], timeout: float) -> dict:
    body = {"model": model, "messages": messages, "tools": TOOLS, "tool_choice": "auto",
            "temperature": 0, "max_completion_tokens": 400}
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"  # speed over deliberation: the drafts are reviewed anyway
    return _post(settings, "/chat/completions", json.dumps(body).encode(), timeout)


def _complete(settings: Settings, messages: list[dict]) -> tuple[dict, str]:
    if not settings.groq_api_key:
        raise AssistantUnavailable("Ask Tally is not set up yet")
    last: Exception | None = None
    # The first model gets a short leash: if it's slow, the backup usually answers sooner than waiting longer.
    plan = [(settings.assistant_model, min(4.0, settings.assistant_timeout_s)),
            (settings.assistant_fallback_model, settings.assistant_timeout_s)]
    for model, timeout in plan:
        if not model:
            continue
        try:
            return _call(settings, model, messages, timeout), model
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError, KeyError) as exc:  # 429/5xx/timeouts: try backup
            last = exc
            log.warning("assistant: %s failed: %s", model, type(exc).__name__)
    raise AssistantUnavailable("Ask Tally is busy right now. Try again in a minute, or use the forms.") from last


# ------------------------------------------------------------------ voice (REQ-AI-07)

AUDIO_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3",
               "audio/wav": "wav", "audio/x-m4a": "m4a", "audio/aac": "m4a"}
MAX_AUDIO = 900_000  # 30 s of speech is ~100-250 KB; the API refuses bodies over 1 MB anyway


def _multipart(fields: dict[str, str], file: tuple[str, str, bytes]) -> tuple[bytes, str]:
    boundary = "tally" + uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    name, ctype, data = file
    out += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def transcribe(db: Session, settings: Settings, user_id: int, audio: bytes, content_type: str, call=None) -> str:
    """Speech to text with Groq Whisper. The user's own names are given as a hint so 'Meezan', 'NayaPay'
    or a friend's name come back spelled the way Tally knows them. The audio is not kept."""
    base = (content_type or "").split(";")[0].strip().lower()
    if base not in AUDIO_TYPES:
        raise InvalidOperation("That recording format isn't supported")
    if not audio or len(audio) > MAX_AUDIO:
        raise InvalidOperation("Keep voice notes under 30 seconds")
    if call:
        return call(audio)
    if not settings.groq_api_key:
        raise AssistantUnavailable("Ask Tally is not set up yet")
    ctx = _context(db, user_id)
    hint = ", ".join([a.name for a in ctx.accounts] + [p.name for p in ctx.pots] + [p.name for p in ctx.people])
    body, ctype = _multipart(
        {"model": settings.transcribe_model, "temperature": "0", "response_format": "json",
         "prompt": f"Money notes in English or Urdu. PKR, rupees. {hint}"[:800]},
        (f"note.{AUDIO_TYPES[base]}", base, audio))
    try:
        r = _post(settings, "/audio/transcriptions", body, settings.assistant_timeout_s, ctype)
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as exc:
        raise AssistantUnavailable("Couldn't hear that right now. Try again, or type it.") from exc
    return (r.get("text") or "").strip()[:500]


def parse(db: Session, settings: Settings, user_id: int, text: str, call=None) -> Parsed:
    """One model call → drafts. `call` replaces the HTTP call in tests."""
    ctx = _context(db, user_id)
    messages = [{"role": "system", "content": _prompt(ctx)}, {"role": "user", "content": text.strip()[:500]}]
    resp, model = (call(messages), "test") if call else _complete(settings, messages)
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    drafts: list[Draft] = []
    answers: list[str] = []
    for tc in (msg.get("tool_calls") or [])[:8]:
        fn = tc.get("function") or {}
        name = fn.get("name")
        if name not in TOOL_NAMES:
            continue
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            continue
        if not isinstance(args, dict):
            continue
        if name == "check_afford":
            answers.append(_afford(db, user_id, ctx, args))
            continue
        d = _draft(ctx, name, args)
        if isinstance(d, Draft):
            drafts.append(d)
    reply = " ".join(answers) or (None if drafts else (msg.get("content") or "").strip()[:400] or
                                  "I couldn't find anything to record in that. Try: “spent 300 on chai from NayaPay, Mess”.")
    return Parsed(drafts, reply, model)


# ------------------------------------------------------------------ confirming drafts

def _when(d: Draft) -> datetime:
    if d.date:
        day = datetime.strptime(d.date, "%Y-%m-%d").date()
        if day != datetime.now(PKT).date():
            return datetime.combine(day, time(12, 0), PKT).astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def _need(d: Draft, *keys: str) -> None:
    gone = [k for k in keys if getattr(d, k) in (None, "")]
    if gone:
        labels = {"account_id": "an account", "to_account_id": "the other account", "pot_id": "a pot",
                  "to_pot_id": "the pot to move into", "person": "who", "direction": "which way", "amount": "the amount"}
        raise InvalidOperation("Choose " + ", ".join(labels.get(k, k) for k in gone))


def _repay_loan(db: Session, user_id: int, d: Draft, txn: Transaction) -> None:
    want = LoanDirection.lent if d.direction == "they_paid_me" else LoanDirection.borrowed
    key = _norm(d.person or "")
    open_loans = [l for l in db.scalars(select(Loan).where(Loan.user_id == user_id, Loan.direction == want)
                                        .order_by(Loan.started_at, Loan.id))
                  if _norm(l.person) == key and l.principal - sum(p.amount for p in l.payments) > 0]
    if not open_loans:
        raise InvalidOperation(f"No open loan with {d.person} that way. Add the loan first, or record it as income/spending.")
    amount = to_paisa(d.amount)
    owed = [(l, l.principal - sum(p.amount for p in l.payments)) for l in open_loans]
    pot = d.pot_id or open_loans[0].pot_id or None
    if pot is None:
        pot = next(p.id for p in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.kind == PotKind.unallocated)))
    fit = next((l for l, left in owed if left >= amount), None)
    if fit is not None:
        loans.sort_as_loan(db, user_id, txn.id, action=loans.LoanAction.repay, pot_id=pot, loan_id=fit.id)
        return
    person = open_loans[0].person_id
    if person is not None:
        plan, net = loans.settle_plan(db, user_id, person, out=d.direction == "i_paid_them")
        if net == amount:
            loans.sort_as_loan(db, user_id, txn.id, action=loans.LoanAction.settle, pot_id=pot, person_id=person)
            return
    raise InvalidOperation(f"PKR {d.amount} is more than any single loan with {d.person}. "
                           "It was recorded; split it across loans in Review.")


def apply(db: Session, user_id: int, d: Draft, op: str) -> str:
    """Carry out one confirmed draft with the normal services. Returns a short 'done' line."""
    _need(d, "amount")
    amount = to_paisa(d.amount)
    if d.kind in ("spend", "income"):
        _need(d, "account_id", *(["pot_id"] if d.kind == "spend" else []))
        direction = Direction.debit if d.kind == "spend" else Direction.credit
        txn, _ = ledger.record_transaction(db, user_id, d.account_id, amount, direction, _when(d),
                                           counterparty=d.payee, operation_id=op)
        pot = d.pot_id or next(p.id for p in db.scalars(select(Pot).where(Pot.user_id == user_id,
                                                                          Pot.kind == PotKind.unallocated)))
        ledger.assign_transaction(db, user_id, txn.id, Intent.purchase if d.kind == "spend" else Intent.income,
                                  pot, operation_id=op + ":a")
        return f"{'Spent' if d.kind == 'spend' else 'Received'} PKR {d.amount}"
    if d.kind == "loan":
        _need(d, "person", "direction")
        if d.account_id is None:  # just registering who owes whom
            loans.create_loan(db, user_id, direction=LoanDirection(d.direction), person=d.person, principal=amount,
                              started_at=_when(d), pot_id=d.pot_id, note=d.note)
        else:
            if d.direction == "lent":
                _need(d, "pot_id")
            direction = Direction.debit if d.direction == "lent" else Direction.credit
            txn, _ = ledger.record_transaction(db, user_id, d.account_id, amount, direction, _when(d),
                                               counterparty=d.person, operation_id=op)
            pot = d.pot_id or next(p.id for p in db.scalars(select(Pot).where(Pot.user_id == user_id,
                                                                              Pot.kind == PotKind.unallocated)))
            loans.sort_as_loan(db, user_id, txn.id, action=loans.LoanAction(
                "lend" if d.direction == "lent" else "borrow"), pot_id=pot, person=d.person, note=d.note)
        from app.services import peers
        peers.push(db, user_id)
        return f"{'Lent' if d.direction == 'lent' else 'Borrowed'} PKR {d.amount} {'to' if d.direction == 'lent' else 'from'} {d.person}"
    if d.kind == "repayment":
        _need(d, "person", "direction", "account_id")
        direction = Direction.credit if d.direction == "they_paid_me" else Direction.debit
        txn, _ = ledger.record_transaction(db, user_id, d.account_id, amount, direction, _when(d),
                                           counterparty=d.person, operation_id=op)
        _repay_loan(db, user_id, d, txn)
        from app.services import peers
        peers.push(db, user_id)
        return f"Repayment of PKR {d.amount} {'from' if d.direction == 'they_paid_me' else 'to'} {d.person}"
    if d.kind == "move":
        _need(d, "pot_id", "to_pot_id")
        ledger.reallocate(db, user_id, d.pot_id, d.to_pot_id, amount, operation_id=op)
        return f"Moved PKR {d.amount} between pots"
    if d.kind == "transfer":
        _need(d, "account_id", "to_account_id")
        ledger.transfer(db, user_id, d.account_id, d.to_account_id, amount, operation_id=op, allow_overdraw=False)
        return f"Transferred PKR {d.amount}"
    if d.kind == "sort":
        _need(d, "transaction_id", "pot_id")
        t = ledger._owned(db, Transaction, d.transaction_id, user_id)
        ledger.assign_transaction(db, user_id, t.id, Intent.purchase if t.direction == Direction.debit else Intent.income,
                                  d.pot_id, operation_id=op)
        return f"Sorted PKR {to_pkr(t.amount)} {t.counterparty or ''}".strip()
    raise InvalidOperation("Unknown kind of change")


def draft_dict(d: Draft) -> dict:
    return asdict(d)
