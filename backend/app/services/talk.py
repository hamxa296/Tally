"""The conversation with Ask Tally: one message in, what was done and what to say out (REQ-AI-14 to -19).

Who decides what:
- The model reads the message and names actions. It never sees the result, so Tally writes "what was done" itself.
- Tally does an action straight away when the user clearly asked for it, everything in it came from them, and
  it can be put back exactly (services/actions.py keeps the way back, and "undo" takes it).
- Anything else waits for a yes: what can't be undone, what a friend would see, protected money, big batches,
  and details Tally had to guess. People who want to be asked every time can switch that on.

Short answers ("yes", "undo that", "the second one", "from Mess") are handled here without the model: they are
instant, and they can't be misread. Nothing about the chat is stored on the server; the app sends the last few
turns, and `memo` is the note it keeps with each reply so that "that one" still means something next time.
"""
from __future__ import annotations

import difflib
import http.client
import logging
import re
import urllib.error
import urllib.parse
from dataclasses import dataclass, field, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Direction, Intent, Transaction, User
from app.money import to_paisa
from app.services import actions, assistant as A
from app.services import features, ledger
from app.services.ledger import InvalidOperation, LedgerError

log = logging.getLogger(__name__)
Draft = A.Draft


@dataclass
class Turn:
    reply: str | None = None
    say: str | None = None                                  # the same, to be read out loud
    drafts: list[Draft] = field(default_factory=list)       # waiting for a yes or a missing detail
    choices: list[Draft] = field(default_factory=list)      # "which one?"
    done: list[dict] = field(default_factory=list)          # {"ids", "text", "undoable"}
    cards: list[dict] = field(default_factory=list)
    open: str | None = None                                 # a page to show
    memo: str | None = None
    voice: bool | None = None                               # the user just turned spoken replies on or off
    end: bool = False                                       # they said that's all: stop listening
    model: str | None = None


# ------------------------------------------------------------------ short answers, without the model

_FILLER = re.compile(r"\b(?:tally|please|plz|pls|thanks|thank you|shukriya|yaar|bhai|just|then|so|um+|uh+|acha|achha|well|hey)\b")
_YES = {"yes", "y", "yeah", "yep", "yup", "ya", "sure", "ok", "okay", "k", "do it", "yes do it", "go ahead", "yes go ahead", "confirm", "correct",
        "right", "thats right", "that s right", "save", "save it", "yes save it", "sounds good", "perfect", "haan", "han", "haan ji", "ji", "ji haan",
        "jee", "haan karo", "haan kar do", "kar do", "kardo", "karo", "karlo", "kar lo", "theek hai", "thik hai", "theek", "bilkul", "of course",
        "definitely", "absolutely", "yes yes", "do all", "do them", "all of them", "yes all"}
_NO = {"no", "n", "nope", "nah", "cancel", "cancel it", "cancel that", "leave it", "leave them", "leave that", "dont", "don t", "do not", "no dont",
       "no don t", "don t do it", "dont do it", "not now", "never mind", "nevermind", "forget it", "skip", "skip it", "nahi", "nahin", "na", "mat karo",
       "nahi karo", "rehne do", "rehnay do", "chor do", "choro", "no leave it", "no cancel", "neither", "none", "none of them"}
_UNDO = {"undo", "undo that", "undo it", "undo this", "undo the last one", "undo last", "undo everything", "take that back", "take it back", "reverse that",
         "reverse it", "revert", "revert that", "revert it", "undo karo", "undo kar do", "no undo that", "no undo", "that was wrong undo it"}
_END = {"thats all", "that s all", "that is all", "bye", "goodbye", "stop", "stop listening", "im done", "i m done", "nothing", "nothing else", "bas",
        "that s it", "thats it", "ok bye", "okay bye", "good night", "khuda hafiz", "allah hafiz", "no thats all", "no that s all"}
_ORDER = {"first": 0, "1": 0, "1st": 0, "one": 0, "pehla": 0, "pehli": 0, "pehle": 0, "second": 1, "2": 1, "2nd": 1, "two": 1, "doosra": 1, "dusra": 1,
          "doosri": 1, "dusri": 1, "third": 2, "3": 2, "3rd": 2, "three": 2, "teesra": 2, "teesri": 2, "fourth": 3, "4": 3, "4th": 3, "four": 3,
          "fifth": 4, "5": 4, "5th": 4, "sixth": 5, "6": 5, "6th": 5, "last": -1, "akhri": -1, "aakhri": -1}


def _bare(text: str) -> str:
    return " ".join(_FILLER.sub(" ", A._norm(text)).split())


def _means(t: str, words: set[str]) -> bool:
    """One of these answers, or two in a row ("ok save it", "no leave it")."""
    if t in words:
        return True
    w = t.split()
    return any(" ".join(w[:i]) in words and " ".join(w[i:]) in words for i in range(1, len(w)))


def _pick(text: str, choices: list[Draft]) -> int | None:
    """"the second one", "950", "the Imtiaz one", or the row's own words: which choice is meant."""
    t = re.sub(r"\b(?:the|one|number|no|wala|wali|option|it s|its|that)\b", " ", _bare(text)).split()
    if len(t) == 0 and _bare(text) == "one":
        return 0
    if len(t) == 1 and t[0] in _ORDER and not (t[0].isdigit() and int(t[0]) > len(choices)):
        i = _ORDER[t[0]]
        return (len(choices) - 1 if i < 0 else i) if i < len(choices) else None
    if not t or len(t) > 6:
        return None
    words = [w for w in t if w not in ("from", "on", "to", "in", "of", "pkr", "rs")]
    rows = [f" {A._norm((c.title or '').replace(',', ''))} {A._norm((c.detail or '').replace(',', ''))} " for c in choices]
    hits = [i for i, r in enumerate(rows) if words and all(f" {w} " in r for w in words)]
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------ what may be done straight away

_QUESTION = re.compile(r"""^\s*(?:(?:and|so|but|ok(?:ay)?|hey|tally|aur)[\s,]+)*(?:what|whats|how|why|when|where|who|whose|which|is|are|am|was|were|do|does|did|has|have|
    should|can\s+i|could\s+i|may\s+i|tell\s+me|show|kitn[aei]|kya|kyun?|kab|kahan|kaun)\b|\?\s*$""", re.I | re.X)
_REQUEST = re.compile(r"\b(?:can|could|will|would)\s+(?:you|u|we)\b|\bplease\b|\bplz\b|\b(?:kar\s*d[oe]|karo|kardo)\b", re.I)


def _only_asking(text: str) -> bool:
    """A question isn't a request to change something. If the model answers one with a change (it misread, or a
    payee's name reads like an instruction), Tally checks with the user instead of doing it."""
    return bool(_QUESTION.search(text)) and not _REQUEST.search(text)


_NUMBER_WORDS = re.compile(r"\b(?:hundred|thousand|lakh|crore|sau|hazaa?r|hazar|dhai|dedh|paanch|panch|das|bees|pachas|fifty|twenty|thirty|forty|sixty|seventy|"
                           r"eighty|ninety|ten|eleven|twelve|fifteen)\b", re.I)
_UNITS = {"k": 1000, "hazar": 1000, "hazaar": 1000, "thousand": 1000, "lakh": 100_000, "lac": 100_000, "lacs": 100_000, "crore": 10_000_000, "cr": 10_000_000,
          "hundred": 100, "sau": 100}


def _numbers(text: str) -> set[int]:
    """Every amount the user said, in paisa: "2k", "1,500", "1.5 lakh"."""
    out = set()
    for n, unit in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*([a-z]+)?", text.lower()):
        try:
            x = float(n.replace(",", ""))
        except ValueError:
            continue
        out.add(round(x * 100))
        if unit in _UNITS:
            out.add(round(x * _UNITS[unit] * 100))
    return out


def _their_amounts(asked: str, recs: list[Draft]) -> bool:
    """Did these amounts come from the user? Each one was said, or is an equal share of one that was, or
    together they add up to one that was (a shared bill)."""
    amounts = [to_paisa(d.amount) for d in recs if d.amount]
    said = _numbers(asked)
    if not said:
        return bool(_NUMBER_WORDS.search(asked))
    ok = lambda p: p in said or any(p * n in said or abs(p * n - s) <= n for s in said for n in range(2, 11))   # noqa: E731
    return all(map(ok, amounts)) or sum(amounts) in said or any(abs(sum(amounts) - s) <= 1 for s in said)


def _usual(db: Session, user_id: int, payee: str | None) -> Transaction | None:
    """The last purchase from the same place, for the pot and account they'd most likely say."""
    key = A._norm(payee or "")
    if len(key) < 3:
        return None
    rows = db.scalars(select(Transaction).where(Transaction.user_id == user_id, Transaction.direction == Direction.debit,
                                                Transaction.intent == Intent.purchase, Transaction.parent_id.is_(None))
                      .order_by(Transaction.occurred_at.desc(), Transaction.id.desc()).limit(150))
    return next((t for t in rows if A._norm(t.counterparty or "") == key), None)


@dataclass
class _Run:
    db: Session
    user: User
    op: str
    ctx: A._Ctx
    asked: str                       # this message
    turn: Turn = field(default_factory=Turn)
    lines: list[str] = field(default_factory=list)      # what Tally says, in order
    notes: list[str] = field(default_factory=list)      # for the memo
    n: int = 0
    asking: bool = False             # the reply already ends in a question

    def do(self, d: Draft) -> bool:
        """Carry one draft out now. When the ledger refuses, the reason goes on the draft and it waits."""
        try:
            out = actions.do(self.db, self.user.id, d, f"{self.op}:{self.n}")
        except (LedgerError, ValueError) as exc:
            self.db.rollback()
            why = str(exc)
            if d.kind == "change":
                self.lines.append(_sentence(why))
            else:
                self.wait(d, None, [why])
            return False
        finally:
            self.n += 1
        if out.rows:
            self.turn.done.append({"ids": [r.id for r in out.rows], "text": out.text, "undoable": out.undoable})
            self.lines.append(_sentence(out.text))
            ids = [str(i) for i in (d.change or {}).get("ids", [])] or [str(x) for x in _made(self.db, out)]
            self.notes.append(f"Tally did: {out.text}" + (f" (#{', #'.join(ids[:8])})" if ids else ""))
        if out.problems:
            self.lines.append(_sentence(f"{len(out.problems)} couldn't be done: {out.problems[0]}"))
        if d.kind == "change" and (d.change or {}).get("do") == "voice":
            self.turn.voice = bool(self.user.ask_voice)
        return bool(out.rows)

    def wait(self, d: Draft, ask: str | None, warnings: list[str] | None = None) -> None:
        self.turn.drafts.append(replace(d, ask=ask if ask is not None else d.ask, warnings=[*d.warnings, *(warnings or [])]))


def _made(db: Session, out: actions.Outcome) -> list[int]:
    import json
    return [s["id"] for r in out.rows if r.undo for s in json.loads(r.undo) if s["s"] in ("drop", "state")]


def _sentence(t: str) -> str:
    t = (t or "").strip()
    return t if not t or t[-1] in ".!?:" else t + "."


FREE = {"voice"}   # nothing in the user's money changes


def _hold_change(run: _Run, d: Draft) -> str | None:
    if (d.change or {}).get("do") in FREE:
        return None
    if d.ask:
        return d.ask
    if run.user.ask_first:
        return ""
    if _only_asking(run.asked):
        return "You didn't ask me to change anything, so I'm checking first."
    return None


def _fill_usual(run: _Run, recs: list[Draft]) -> set[tuple[int, str]]:
    """Fill what the user left out: what they did last time at the same place, or the account their pot is
    kept in. Returns what came from there, as (draft, field), so it isn't treated as a wild guess."""
    ctx, pots, sure = run.ctx, {p.id: p for p in run.ctx.pots}, set()
    accts = {a.id: a for a in ctx.accounts}
    for d in recs:
        acct = d.account_id is not None and _said_account(ctx, d.account_id)
        pot = d.pot_id in pots and A._said(ctx, pots[d.pot_id].name)
        if d.kind == "spend" and not (acct and pot):
            last = _usual(run.db, run.user.id, d.payee)
            if last is not None and not pot and last.pot_id in pots:
                d.pot_id, pot = last.pot_id, True
                sure.add((id(d), "pot"))
            if last is not None and not acct and last.account_id in accts:
                d.account_id, acct = last.account_id, True
                sure.add((id(d), "account"))
        home = pots[d.pot_id].account_id if d.pot_id in pots else None
        if d.kind in ("spend", "loan") and home in accts and pot and not acct and (d.kind == "spend" or d.account_id is not None):
            d.account_id = home      # "chai 120 from Mess": paid from the account Mess is kept in
        d.missing = [m for m in d.missing if getattr(d, m) in (None, "")]
    return sure


def _said_account(ctx: A._Ctx, account_id: int) -> bool:
    return len(ctx.accounts) == 1 or any(A._said(ctx, n) for a in ctx.accounts if a.id == account_id for n in (a.name, a.institution) if n)


def _guessed(ctx: A._Ctx, d: Draft, sure: set[tuple[int, str]]) -> list[str]:
    """Names on this draft that nobody said and nothing explains."""
    pots = {p.id: p for p in ctx.pots}
    if d.kind not in ("spend", "income", "loan", "repayment", "transfer"):
        return []
    out = []
    pot_ok = d.pot_id not in pots or len(pots) == 1 or (id(d), "pot") in sure or A._said(ctx, pots[d.pot_id].name)
    home = pots[d.pot_id].account_id if d.pot_id in pots else None
    if d.account_id is not None and not (_said_account(ctx, d.account_id) or (id(d), "account") in sure or (pot_ok and home == d.account_id)):
        out.append(next((a.name for a in ctx.accounts if a.id == d.account_id), "the account"))
    if not pot_ok:
        out.append(pots[d.pot_id].name)
    return out


def _hold_records(run: _Run, recs: list[Draft], sure: set[tuple[int, str]], answered: bool) -> bool:
    """Does this group wait? New payments from one message belong together (a shared bill), so they are
    recorded together or not at all. `answered`: the user has just filled in the last gap themselves."""
    ctx, held = run.ctx, False
    pots = {p.id: p for p in ctx.pots}
    known = {A._norm(p.name) for p in ctx.people}
    for d in recs:
        guessed = [] if answered else _guessed(ctx, d, sure)
        safe = pots.get(d.pot_id)
        out = d.kind in ("spend", "move") or (d.kind == "loan" and d.direction == "lent") or (d.kind == "repayment" and d.direction == "i_paid_them") \
            or (d.kind == "sort" and d.direction == "out")
        friend = actions.linked(run.db, run.user.id, d.person) if d.kind in ("loan", "repayment") else None
        if safe is not None and safe.protected and out:
            d.ask = f"{safe.name} is protected."
        elif friend:
            d.ask = f"{friend} will see this in their Tally too."
        elif d.person and A._norm(d.person) not in known:
            d.ask = f"{d.person} is new in your loans, so check the name."
        elif guessed:
            d.ask = f"You didn't say {A._or(guessed, 'and')}, so check I guessed right."
        held = held or bool(d.missing or d.ask or d.warnings)
    if run.user.ask_first or (not answered and _only_asking(run.asked)):
        held = True
    if not held and not answered and not _their_amounts(ctx.asked, recs):
        recs[0].ask, held = "I worked out the amounts myself, so check them.", True
    return held


# ------------------------------------------------------------------ what to ask

def _what(d: Draft) -> str:
    amt = A._money(to_paisa(d.amount)) if d.amount else "it"
    if d.kind in ("spend", "sort", "income") and d.payee:
        return f"{amt} {'from' if d.kind == 'income' else 'for'} {d.payee}"
    if d.kind == "loan" and d.person:
        return f"{amt} {'to' if d.direction == 'lent' else 'from'} {d.person}"
    return amt


def _ask_missing(ctx: A._Ctx, d: Draft) -> str:
    accts, pots = [a.name for a in ctx.accounts], [p.name for p in ctx.pots]
    what, k = _what(d), d.missing[0]
    out = d.kind in ("spend", "transfer") or (d.kind == "loan" and d.direction == "lent") or (d.kind == "repayment" and d.direction == "i_paid_them") \
        or (d.kind == "sort" and d.direction == "out")
    if k == "amount":
        return f"How much was {'it' if not d.payee else d.payee}?"
    if k == "person":
        return "Who was it with?"
    if k == "direction":
        return f"Did {d.person or 'they'} pay you back, or did you pay them back?" if d.kind == "repayment" else "Did you lend it or borrow it?"
    if k in ("account_id", "to_account_id"):
        if not accts:
            return "You have no accounts in Tally yet. Add one first, then tell me again."
        return f"Which account did {what} {'come from' if out and k == 'account_id' else 'go into'}: {A._or(accts)}?"
    if not pots:
        return "You have no pots yet. Tell me to make one, like “make a Mess pot”."
    return f"Which pot should {what} {'come from' if k == 'pot_id' and (out or d.kind == 'move') else 'go into'}: {A._or(pots)}?"


def _ask_waiting(run: _Run) -> str:
    """One question for everything that waits."""
    ds = run.turn.drafts
    gap = next((d for d in ds if d.missing), None)
    warn = " ".join(dict.fromkeys(_sentence(w) for d in ds for w in d.warnings))
    if gap is not None:
        return " ".join(x for x in (warn, _ask_missing(run.ctx, gap)) if x)
    why = " ".join(dict.fromkeys(_sentence(d.ask) for d in ds if d.ask))
    if len(ds) == 1 and ds[0].kind == "change":
        return " ".join(x for x in (f"{ds[0].title}?", why) if x)
    if len(ds) == 1:
        d = ds[0]
        line = {"spend": f"{_what(d)} from {_name(run.ctx.pots, d.pot_id) or _name(run.ctx.accounts, d.account_id) or 'your money'}",
                "income": f"{_what(d)} into {_name(run.ctx.accounts, d.account_id) or 'your account'}",
                "loan": f"{'lent ' if d.direction == 'lent' else 'borrowed '}{_what(d)}",
                "repayment": f"{d.person} paid you back {_what(d)}" if d.direction == "they_paid_me" else f"you paid {d.person} back {_what(d)}",
                "move": f"{_what(d)} from {_name(run.ctx.pots, d.pot_id)} to {_name(run.ctx.pots, d.to_pot_id)}",
                "transfer": f"{_what(d)} from {_name(run.ctx.accounts, d.account_id)} to {_name(run.ctx.accounts, d.to_account_id)}"}.get(d.kind, _what(d))
        return " ".join(x for x in (warn, why, f"{line[:1].upper()}{line[1:]}. Shall I save it?") if x)
    return " ".join(x for x in (warn, why, f"Shall I {'do' if any(d.kind == 'change' for d in ds) else 'save'} these {len(ds)}?") if x)


def _name(rows, i: int | None) -> str | None:
    return next((r.name for r in rows if r.id == i), None)


def _fill(run: _Run, waiting: list[Draft]) -> bool:
    """A short answer to "which pot?", "which account?", "how much?" or "who?": put it in place."""
    gap = next((d for d in waiting if d.missing), None)
    words = re.sub(r"\b(?:from|in|into|the|pot|account|it|was|to|with|use|se|mein|wala|wale|put)\b", " ", _bare(run.asked)).split()
    if gap is None or not words or len(words) > 3:
        return False
    said, k, ctx = " ".join(words), gap.missing[0], run.ctx
    if k in ("pot_id", "to_pot_id"):
        val = A._pot(ctx, said)
    elif k in ("account_id", "to_account_id"):
        val = A._match(said, [(a.id, a.name) for a in ctx.accounts] + [(a.id, a.institution) for a in ctx.accounts if a.institution])
    elif k == "amount":
        nums = _numbers(run.asked)
        val = f"{max(nums) / 100:.2f}" if nums and max(nums) >= 100 else None
    elif k == "person" and not any(ch.isdigit() for ch in said):
        pid = A._match(said, [(p.id, p.name) for p in ctx.people])
        val = _name(ctx.people, pid)     # a new name goes through the model, which knows a name from a phrase
    else:
        val = None
    if val is None:
        return False
    for d in waiting:
        if k in d.missing:
            setattr(d, k, val)
            d.missing = [m for m in d.missing if m != k]
    return True


# ------------------------------------------------------------------ one message

_CLAIM = re.compile(r"\b(?:done|i(?:'ve| have| just)? (?:sent|moved|removed|deleted|sorted|labelled|labeled|recorded|added|saved|set|made|created|changed|updated|marked)|"
                    r"(?:has|have|is|are) (?:been |now )?(?:sent back|moved|removed|deleted|recorded|added|saved|updated))\b", re.I)


def _waiting_note(waiting: list[Draft], choices: list[Draft], ctx: A._Ctx) -> str:
    """For the model: what the user is being asked, so "make it 130" or "no, from Everyday" makes sense."""
    if waiting:
        rows = []
        for d in waiting:
            if d.kind == "change":
                rows.append(d.title or "a change")
                continue
            bits = [d.kind, f"PKR {d.amount}" if d.amount else "", d.payee or d.person or "", d.direction or "",
                    f"account {_name(ctx.accounts, d.account_id)}" if d.account_id else "", f"pot {_name(ctx.pots, d.pot_id)}" if _name(ctx.pots, d.pot_id) else "",
                    f"to pot {_name(ctx.pots, d.to_pot_id)}" if d.to_pot_id else "", f"label {_name(ctx.labels, d.label_id)}" if d.label_id else "",
                    f"(missing: {', '.join(m.removesuffix('_id').replace('_', ' ') for m in d.missing)})" if d.missing else ""]
            rows.append(" ".join(b for b in bits if b))
        return ("\nWaiting for the user's yes or a detail, NOT done yet: " + "; ".join(rows) + ". If they agree, answer {\"type\":\"yes\"}; if not, "
                "{\"type\":\"no\"}. If they change or add a detail, return the COMPLETE updated actions instead.\n")
    if choices:
        return ("\nTally just asked which of these they mean: " + "; ".join(
            f"{i + 1}. {(('#%s ' % c.change['ids'][0]) if (c.change or {}).get('ids') else '')}{c.title}" + (f" ({c.detail})" if c.detail else "")
            for i, c in enumerate(choices[:6])) + ".\n")
    return ""


SPOKEN = ("\nThe user is talking to you and your reply is read out loud: answer in 1 or 2 short, natural sentences, the most important number "
          "first. No lists, no bold, no symbols.\n")


def _known_ids(*texts: str) -> set[int]:
    return {int(x) for t in texts for x in re.findall(r"#(\d+)", t or "")}


def _check_ids(act: dict, known: set[int]) -> dict:
    """The model may only point at payments it was shown; a made-up number would be somebody else's lunch."""
    w = act.get("which")
    if isinstance(w, dict) and w.get("id") and str(w["id"]).lstrip("#").isdigit() and int(str(w["id"]).lstrip("#")) not in known:
        w = {k: v for k, v in w.items() if k != "id"}
        return {**act, "which": w or {"payee": "?"}}
    return act


def _replayed(db: Session, user_id: int, op: str) -> Turn | None:
    """The same message sent twice (the first answer got lost on a weak connection): say what it did, do nothing."""
    from app.models import AssistantAction
    rows = list(db.scalars(select(AssistantAction).where(AssistantAction.user_id == user_id, AssistantAction.operation_id.startswith(op + ":", autoescape=True))
                           .order_by(AssistantAction.id)))
    if not rows:
        return None
    t = Turn(reply=" ".join(_sentence(r.text) for r in rows[:4]) + (f" And {len(rows) - 4} more." if len(rows) > 4 else ""),
             done=[{"ids": [r.id], "text": r.text, "undoable": bool(r.undo) and r.undone_at is None} for r in rows])
    t.say = speakable(t.reply)
    return t


def undo_last(run: _Run) -> None:
    rows = actions.last_group(run.db, run.user.id)
    if not rows:
        run.lines.append("There's nothing of mine left to undo.")
        return
    out = actions.undo(run.db, run.user.id, rows)
    if out.text:
        run.lines.append(_sentence(out.text))
        run.notes.append(f"Tally did: {out.text}")
        if any('"s": "voice"' in (r.undo or "") for r in out.rows):
            run.turn.voice = bool(run.user.ask_voice)
    run.lines += [_sentence(p) for p in out.problems[:2]]


def _quick(run: _Run, waiting: list[Draft], choices: list[Draft], spoken: bool) -> bool:
    """True when the message was a short answer Tally could deal with by itself."""
    t = _bare(run.asked)
    if not t or len(t) > 60:
        return False
    if _means(t, _UNDO):
        undo_last(run)
        return True
    if choices:
        i = _pick(run.asked, choices)
        if i is not None:
            _act_or_ask(run, choices[i], chosen=True)
            return True
    if (waiting or choices) and _means(t, _NO):
        run.lines.append("Okay, I left it as it was.")
        run.notes.append("The user said no, nothing was changed")
        return True
    if waiting and _means(t, _YES):
        _confirm(run, waiting)
        return True
    if waiting and _fill(run, waiting):
        for d in waiting:
            d.ask = None
        _records(run, waiting, answered=True)
        return True
    if spoken and _means(t, _END):
        run.lines.append("Okay. Talk soon.")
        run.turn.end = True
        return True
    return False


def _confirm(run: _Run, waiting: list[Draft]) -> None:
    if any(d.missing for d in waiting):
        run.turn.drafts = waiting
        return
    for d in waiting:
        d.warnings = []
        run.do(d)


def _act_or_ask(run: _Run, d: Draft, chosen: bool = False) -> bool:
    if d.kind != "change":     # a payment to sort that still needs its pot
        if d.missing:
            run.wait(d, None)
            return False
        return run.do(d)
    why = d.ask if chosen else _hold_change(run, d)
    if why or (why == "" and run.user.ask_first):
        run.wait(d, why or None)
        return False
    return run.do(d)


def _records(run: _Run, recs: list[Draft], answered: bool = False) -> None:
    """New payments: record them now, or show them for the user to check."""
    sure = _fill_usual(run, recs)
    if not answered:
        A._shared_bill(recs, run.ctx.asked)
    held = _hold_records(run, recs, sure, answered)
    todo = [d for d in recs if d.kind in ("spend", "income")]
    plain = [list(d.warnings) for d in recs]
    A._cash_follows(run.ctx, recs)
    if held:
        run.turn.drafts += recs
        return
    before = len(run.turn.done)
    for d, w in zip(recs, plain):
        follow = d.warnings[len(w):]
        d.warnings = w
        if run.do(d) and follow and d in todo:
            run.lines += follow
    if len(run.turn.done) > before and len(recs) == 1 and recs[0].kind == "spend" and run.ctx.has(features.POTS):
        pot = next((p for p in run.ctx.pots if p.id == recs[0].pot_id), None)
        if pot is not None:
            run.lines.append(f"{pot.name} has {A._money(ledger.balances(run.db, run.user.id).pots.get(pot.id, 0))} left.")


def converse(db: Session, settings: Settings, user: User, text: str, *, op: str, history: list[dict] | None = None,
             waiting: list[Draft] | None = None, choices: list[Draft] | None = None, spoken: bool = False, call=None) -> Turn:
    """One turn of the chat. `waiting` and `choices` are what the last reply left open, sent back by the app."""
    again = _replayed(db, user.id, op)
    if again is not None:
        return again
    waiting, choices = list(waiting or []), list(choices or [])
    asked = text.strip()[:500]
    ctx = A._context(db, user.id)
    ctx.asked = asked
    run = _Run(db, user, op, ctx, asked)
    if _quick(run, waiting, choices, spoken):
        return _finish(run)
    if waiting or choices:    # an answer to a question also counts what they said when they first asked
        ctx.asked = " ".join([*(h["content"] for h in A._history(history) if h["role"] == "user"), asked])[-1500:]

    snap = A._snapshot(db, user.id, ctx)
    system = A._prompt(ctx, snap) + _waiting_note(waiting, choices, ctx) + (SPOKEN if spoken else "") + "\n" + A._language(asked)
    messages = [{"role": "system", "content": system}, *A._history(history), {"role": "user", "content": asked}]
    resp, run.turn.model = (call(messages), "test") if call else A._complete(settings, messages)
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    acts, said = A._actions(msg)
    known = _known_ids(system, *(h["content"] for h in A._history(history)))
    said = said if said and not said.startswith("{") else ""

    recs: list[tuple[str, dict]] = []
    asks: list[tuple[str, dict]] = []
    changes: list[dict] = []
    for name, a in acts[:10]:
        if name in ("ask", "check_afford"):
            asks.append((name, a))
        elif name == "sort_pending":
            changes.append(a)
        elif name == "change":
            changes.append(a)
        else:
            recs.append((name, a))
    changes.sort(key=lambda a: {"undo": 0, "yes": 1, "no": 1}.get(a.get("type"), 2))   # "undo that and make it 130"
    replaced = bool(recs) or any(a.get("type") not in ("open", "voice", "undo") for a in changes)

    for a in changes:
        kind = a.get("type")
        if kind == "undo":
            undo_last(run)
        elif kind == "yes":
            if waiting:
                _confirm(run, waiting)
        elif kind == "no":
            if waiting or choices:
                run.lines.append("Okay, I left it as it was.")
        elif kind == "open":
            run.turn.open = _page(ctx, a)
        else:
            a = _check_ids(a, known)
            if kind == "sort" and a.get("transaction_id") and not a.get("which"):
                a = _check_ids({**a, "which": {"id": a["transaction_id"]}}, known)
            _change(run, a)
        run.ctx = ctx = _again(db, user.id, ctx)

    drafts: list[Draft] = []
    for name, a in recs:
        if (off := A.off_note(ctx, _RECORD_PART.get(name))) is not None:
            run.lines.append(off)
            continue
        d = A._draft(ctx, name, a)
        if isinstance(d, Draft):
            drafts.append(d)
    if drafts:
        A._repayments_without_loans(db, user.id, drafts)
        _records(run, drafts)

    if waiting and not replaced and not run.turn.drafts and not run.turn.choices:
        run.turn.drafts = waiting   # they asked something else in between: the question still stands
    acted = bool(run.lines or run.turn.done or run.turn.drafts or run.turn.choices)

    answers: list[str] = []
    for name, a in asks:
        ans = A._afford(db, user.id, ctx, a) if name == "check_afford" else A._answer(db, user.id, ctx, a)
        if ans:
            answers.append(ans)
    answers = list(dict.fromkeys(answers))
    if answers:
        card = A._payments_card(ctx)
        if run.turn.done:
            snap = A._snapshot(db, user.id, ctx)
        words = A._compose(settings, snap + (SPOKEN if spoken else ""), history, asked, answers, call, listed=card is not None) or " ".join(answers)
        run.lines.append(words)
        if card:
            run.turn.cards.append(card)
            run.notes.append("Payments shown: " + "; ".join(f"#{t.id} {actions.name_of(t)} {actions._day(t)}" for t in ctx.listed[:8]))
    elif said:
        said = A._clean(said[:4000], False) or ""
        if _CLAIM.search(said):     # it can't know: what was done is on the lines above, or nothing was
            said = "" if acted or run.turn.open else "I haven't changed anything yet. Tell me which payment you mean, like “the 950 to Imtiaz”."
        if said:
            run.lines.append(said)
    show = A._show(msg)
    if show:
        run.turn.cards += A._cards(db, user.id, ctx, show)
    return _finish(run)


_RECORD_PART = {"record_loan": features.LOANS, "record_repayment": features.LOANS, "record_spending": features.MONEY, "record_income": features.MONEY,
                "move_between_pots": features.POTS, "transfer_between_accounts": features.MONEY}
_PAGE_PART = {"/review": features.MONEY, "/pots": features.POTS, "/loans": features.LOANS, "/accounts": features.MONEY, "/transactions": features.MONEY,
              "/plan": features.PLAN, "/summaries": features.MONEY, "/rules": features.POTS, "/afford": features.MONEY}


def _page(ctx: A._Ctx, a: dict) -> str | None:
    to = actions.PAGES.get(A._norm(str(a.get("page") or "")))
    return to if to and A.off_note(ctx, _PAGE_PART.get(to)) is None else None


def _again(db: Session, user_id: int, old: A._Ctx) -> A._Ctx:
    """What Tally holds after a change ("make a Trip pot and move 2000 into it")."""
    ctx = A._context(db, user_id)
    ctx.asked, ctx.listed, ctx.found = old.asked, old.listed, old.found
    return ctx


def _change(run: _Run, a: dict) -> None:
    p = actions.plan(run.db, run.user, run.ctx, a)
    if p.choices:
        run.turn.choices += p.choices
        run.lines.append(p.say or "Which one do you mean?")
        run.asking = True
        return
    for d in p.drafts:
        _act_or_ask(run, d)
    if p.say:
        run.lines.append(p.say)
        run.asking = run.asking or p.say.endswith("?")
    if p.about:
        run.notes.append("Talking about payment " + ", ".join(f"#{i}" for i in p.about))


def _finish(run: _Run) -> Turn:
    t = run.turn
    if t.drafts and not run.asking:
        run.lines.append(_ask_waiting(run))
        run.asking = True
    if t.drafts:
        run.notes.append("Waiting for the user: " + "; ".join((d.title or f"{d.kind} {_what(d)}") for d in t.drafts[:4]))
    if t.choices:
        run.notes.append("Asked which one: " + "; ".join(
            f"{'#%s ' % c.change['ids'][0] if (c.change or {}).get('ids') else ''}{c.title}" for c in t.choices[:6]))
    if t.open and not run.lines:
        run.lines.append("Here you go.")
    lines = list(dict.fromkeys(x for x in run.lines if x))
    # Many changes at once: the rows under the reply name each one, so the reply only counts them.
    if len(t.done) > 3:
        texts = {_sentence(d["text"]) for d in t.done}
        lines = [f"Done. I made {len(t.done)} changes."] + [x for x in lines if x not in texts]
    t.reply = " ".join(lines) if all("\n" not in x and not x.startswith("- ") for x in lines) else "\n".join(lines)
    if not t.reply:
        t.reply = "I didn't catch what to do there. Try “chai 120 from NayaPay”, “put the last one back in Review” or “how am I doing this month?”."
    extra = ""
    if t.choices:
        extra = " " + _sentence(A._or([f"{c.title}{f', {c.detail.split(chr(183))[0].strip()}' if c.detail else ''}" for c in t.choices[:3]]))
    t.say = speakable(t.reply + extra)
    t.memo = ("[" + ". ".join(run.notes)[:560].replace("[", "(").replace("]", ")") + "]") if run.notes else None
    return t


# ------------------------------------------------------------------ out loud (REQ-AI-17)

def speakable(text: str | None, limit: int = 380) -> str:
    """The reply as it should be said: "PKR 1,250" is "1,250 rupees", no bold, bullets or quotes, and it
    stops at a whole sentence when it is long (the screen shows all of it)."""
    t = re.sub(r"\*\*|[“”\"`#]", "", text or "")
    t = re.sub(r"(?m)^\s*[-•]\s*", "", t)
    t = re.sub(r"-PKR\s?([\d,]+(?:\.\d+)?)", r"minus \1 rupees", t)
    t = re.sub(r"PKR\s?([\d,]+(?:\.\d+)?)", r"\1 rupees", t)
    t = re.sub(r"\s*·\s*", ", ", t)
    t = ". ".join(x.strip().rstrip(".") if not x.strip().endswith(("?", "!", ":")) else x.strip() for x in t.split("\n") if x.strip())
    t = re.sub(r"\s+", " ", re.sub(r"([?!:])\.", r"\1", t)).strip()
    t = _sentence(t)
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > 60 else cut[:cut.rfind(" ")] + "."


def speak(settings: Settings, text: str, call=None) -> bytes:
    """A natural voice for one short piece of a reply (WAV). It has a small daily allowance, so any failure is
    normal: the app then uses the phone's own voice."""
    text = " ".join((text or "").split())[:200]
    if not text:
        raise InvalidOperation("Nothing to say")
    if call:
        return call(text)
    if not settings.groq_api_key or not settings.speech_model:
        raise A.AssistantUnavailable("No voice set up")
    try:
        return A._post_raw(settings, "/audio/speech", {"model": settings.speech_model, "input": text, "voice": settings.speech_voice,
                                                       "response_format": "wav"}, settings.assistant_timeout_s)
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as exc:
        log.info("assistant: voice unavailable: %s %s", type(exc).__name__, getattr(exc, "code", ""))
        raise A.AssistantUnavailable("The voice isn't available right now") from exc
