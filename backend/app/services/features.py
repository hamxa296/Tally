"""Which parts of Tally a person uses.

Someone who only lends to friends doesn't need accounts, pots and bills on their screen. A short
questionnaire after sign-up picks the parts, `users.features` remembers them, and everything else stays
out of sight: tabs, pages, prompts, notifications. Hiding a part never deletes anything; turning it back
on brings it back as it was.

Always read the choice through this module. NULL means the questions haven't been answered yet, and
counts as everything, so nothing is ever hidden from somebody who didn't ask for it.
"""
from sqlalchemy.orm import Session

from app.models import User

LOANS = "loans"   # who owes who, and repayments (works with no accounts at all)
MONEY = "money"   # accounts, transactions, Review, spending
POTS = "pots"     # money set aside for a purpose
PLAN = "plan"     # bills, limits, "can I afford it?"
BANK = "bank"     # payments recorded from the bank's alert emails

ALL = (LOANS, MONEY, POTS, PLAN, BANK)
_EVERYTHING = frozenset(ALL)
NEEDS = {POTS: MONEY, PLAN: MONEY, BANK: MONEY}   # these make no sense without the accounts they work on

# Which part a screen belongs to, so nothing links or notifies into a part that is off.
_SCREENS = {"/review": MONEY, "/transactions": MONEY, "/summaries": MONEY, "/accounts": MONEY, "/pots": POTS,
            "/plan": PLAN, "/loans": LOANS, "/settings/forwarding": BANK}


def of(user: User | None) -> frozenset[str]:
    """The parts this person has on."""
    if user is None or user.features is None:
        return _EVERYTHING
    return frozenset(k for k in user.features.split(",") if k in _EVERYTHING)


def has(user: User | None, part: str) -> bool:
    return part in of(user)


def of_id(db: Session, user_id: int) -> frozenset[str]:
    return of(db.get(User, user_id))


def answered(user: User) -> bool:
    """Has this person been through the questionnaire (or were they here before it existed)?"""
    return user.features is not None


def clean(parts) -> list[str]:
    """Known parts only, in a fixed order, and none whose groundwork is missing. Raises ValueError when
    nothing usable is left: a Tally with no parts would be an empty app."""
    want = set(parts)
    out = [k for k in ALL if k in want and (k not in NEEDS or NEEDS[k] in want)]
    if not (LOANS in out or MONEY in out):
        raise ValueError("Keep at least one part: loans, or your own money")
    return out


def save(db: Session, user: User, parts) -> frozenset[str]:
    """Remember the choice. Only what is shown changes; no money, loan or setting is touched."""
    from app.services import ledger
    chosen = clean(parts)
    with ledger.atomic(db):
        user.features = ",".join(chosen)
    return of(user)


def shows(user: User | None, link: str | None) -> bool:
    """Can this person open that screen? Used to keep quiet about parts that are off."""
    part = _SCREENS.get((link or "").split("?")[0].rstrip("/"))
    return part is None or has(user, part)
