"""Labels: what money was spent on (SRS 4.19, REQ-LBL-01..06).

A pot says where money came from (Mess, Savings); a label says what it was for (Food, Laundry).
Every user starts with a ready-made set, renames or adds their own once, and reuses them. Tally fills
a label in by itself where it can: the label last used with the same payee, else a word in the
payee's name (foodpanda → Food, careem → Transport). The user can always change it, and that choice
is remembered for the payee.
"""
from __future__ import annotations

import re

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Counterparty, Direction, Intent, Label, Transaction
from app.services.ledger import InvalidOperation, NotFound, _owned, atomic

# Name, colour. Chosen for Pakistani students; anything can be renamed or archived.
DEFAULTS = [
    ("Food", "#E07A5F"), ("Groceries", "#81B29A"), ("Transport", "#3D85C6"), ("Laundry", "#7FB7BE"),
    ("Hostel & rent", "#6D597A"), ("Mobile & internet", "#5E60CE"), ("Shopping", "#E9A93A"),
    ("Studies", "#2A9D8F"), ("Health", "#D1495B"), ("Fun", "#F4A261"), ("Bills", "#8D99AE"),
    ("Gifts & charity", "#C77DFF"), ("Personal care", "#B5838D"), ("Other", "#9AA19C"),
]
PALETTE = [c for _, c in DEFAULTS]

# Words in a payee's name (or the bank's merchant category) that give a label away. Whole words only.
KEYWORDS = {
    "Food": "foodpanda kfc mcdonald mcdonalds subway hardees pizza burger cafe cafeteria coffee chai tea dhaba biryani "
            "restaurant bakery sweets canteen tuck shawarma fries juice gloria jeans tim hortons dominos broadway "
            "cheezious kababjees savour",
    "Groceries": "imtiaz carrefour metro grocery groceries mart superstore al-fatah alfatah chase naheed hyperstar "
                 "springs greenvalley",
    "Transport": "careem uber indrive yango bykea petrol fuel pso shell attock total parco daewoo faisal movers "
                 "railway rikshaw rickshaw bus metro-bus fare",
    "Laundry": "laundry dhobi drycleaner dryclean washing",
    "Hostel & rent": "hostel rent warden",
    "Mobile & internet": "jazz zong telenor ufone ptcl nayatel stormfiber easyload topup recharge internet wifi",
    "Shopping": "daraz outfitters khaadi sapphire limelight gulahmed bata servis amazon aliexpress temu",
    "Studies": "fee fees tuition university college giki books bookshop stationery photocopy udemy coursera",
    "Health": "pharmacy chemist medical hospital clinic doctor dawai lab labs",
    "Fun": "netflix spotify youtube cinema cinepax nueplex steam playstation game games",
    "Bills": "k-electric kelectric wapda lesco iesco pesco fesco mepco sngpl ssgc sui gas electricity bill",
    "Gifts & charity": "edhi chhipa shaukat charity donation zakat sadqa",
}
_KW = {name: set(words.split()) for name, words in KEYWORDS.items()}


def ensure(db: Session, user_id: int) -> None:
    """Give a user the ready-made labels the first time they need any."""
    if db.scalar(select(func.count()).select_from(Label).where(Label.user_id == user_id)):
        return
    for name, color in DEFAULTS:
        db.add(Label(user_id=user_id, name=name, color=color))
    db.flush()


def listing(db: Session, user_id: int, include_archived: bool = False) -> list[Label]:
    ensure(db, user_id)
    q = select(Label).where(Label.user_id == user_id)
    if not include_archived:
        q = q.where(Label.archived.is_(False))
    return list(db.scalars(q.order_by(Label.id)))


def _words(text: str) -> set[str]:
    t = (text or "").lower()
    return set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", t)) | set(re.findall(r"[a-z0-9]+", t))


def guess(db: Session, user_id: int, counterparty: str | None, counterparty_id: int | None,
          category: str | None = None) -> int | None:
    """The label a new payment most likely has, or None."""
    if counterparty_id:
        remembered = db.scalar(select(Counterparty.label_id).where(Counterparty.id == counterparty_id,
                                                                   Counterparty.user_id == user_id))
        if remembered:
            return remembered
    words = _words(f"{counterparty or ''} {category or ''}")
    if not words:
        return None
    hit = next((name for name, kw in _KW.items() if words & kw), None)
    if hit is None:
        return None
    ensure(db, user_id)
    return db.scalar(select(Label.id).where(Label.user_id == user_id, Label.name == hit, Label.archived.is_(False)))


def auto_label(db: Session, txn: Transaction) -> None:
    """Called when a payment is first recorded (REQ-LBL-03). Money out only: money in rarely needs one."""
    if txn.label_id is None and txn.direction == Direction.debit:
        txn.label_id = guess(db, txn.user_id, txn.counterparty, txn.counterparty_id, txn.category)


def owned(db: Session, user_id: int, label_id: int | None) -> int | None:
    if label_id is None:
        return None
    lab = db.get(Label, label_id)
    if lab is None or lab.user_id != user_id:
        raise NotFound("Label not found")
    if lab.archived:
        raise InvalidOperation(f"{lab.name} is archived")
    return lab.id


def set_label(db: Session, user_id: int, txn_id: int, label_id: int | None, remember: bool = True) -> Transaction:
    """Label one payment. The choice is remembered for its payee and given to their unlabelled payments."""
    with atomic(db):
        txn = _owned(db, Transaction, txn_id, user_id)
        old, txn.label_id = txn.label_id, owned(db, user_id, label_id)
        # Reviews count the parts of a split, so they follow the payment's label unless they have their own
        for part in db.scalars(select(Transaction).where(
                Transaction.parent_id == txn.id, Transaction.intent.in_([Intent.purchase, Intent.other]))):
            if part.label_id is None or part.label_id == old:
                part.label_id = txn.label_id
        if remember and txn.counterparty_id and label_id is not None:
            cp = db.get(Counterparty, txn.counterparty_id)
            if cp is not None and not cp.is_self:
                cp.label_id = label_id
                db.execute(update(Transaction).where(
                    Transaction.user_id == user_id, Transaction.counterparty_id == cp.id,
                    Transaction.label_id.is_(None), Transaction.direction == txn.direction).values(label_id=label_id))
    return txn


def _clean(name: str) -> str:
    name = " ".join((name or "").split())[:40]
    if not name:
        raise InvalidOperation("Give the label a name")
    return name


def create(db: Session, user_id: int, name: str, color: str | None = None) -> Label:
    with atomic(db):
        ensure(db, user_id)
        name = _clean(name)
        clash = db.scalar(select(Label).where(Label.user_id == user_id, func.lower(Label.name) == name.lower()))
        if clash is not None:
            if clash.archived:          # making it again brings it back
                clash.archived = False
                return clash
            raise InvalidOperation(f"You already have {clash.name}")
        n = db.scalar(select(func.count()).select_from(Label).where(Label.user_id == user_id)) or 0
        if n >= 60:
            raise InvalidOperation("That's a lot of labels. Archive some first.")
        lab = Label(user_id=user_id, name=name, color=color or PALETTE[n % len(PALETTE)])
        db.add(lab)
    return lab


def change(db: Session, user_id: int, label_id: int, *, name: str | None = None, color: str | None = None,
           archived: bool | None = None) -> Label:
    with atomic(db):
        lab = db.get(Label, label_id)
        if lab is None or lab.user_id != user_id:
            raise NotFound("Label not found")
        if name is not None:
            name = _clean(name)
            clash = db.scalar(select(Label.id).where(Label.user_id == user_id, func.lower(Label.name) == name.lower(),
                                                     Label.id != lab.id))
            if clash:
                raise InvalidOperation(f"You already have {name}")
            lab.name = name
        if color is not None:
            lab.color = color
        if archived is not None:
            lab.archived = archived   # old payments keep it; it just isn't offered any more
            if archived:
                db.execute(update(Counterparty).where(Counterparty.user_id == user_id,
                                                      Counterparty.label_id == lab.id).values(label_id=None))
    return lab
