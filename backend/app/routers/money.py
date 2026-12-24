"""Accounts, pots, transfers, reallocations, summaries, previews and reconciliation."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import Account, Pot, PotKind, ReviewItem, User
from app.money import to_paisa, to_pkr
from app.schemas import (
    AccountIn, AccountOut, AccountPatch, EntryOut, PotBalancesIn, PotIn, PotOut, PotPatch, ReallocationIn, ReconcileIn, ReconcileOut,
    SpendPreviewOut, SummaryOut, TransferIn,
)
from app.services import budget, features, ledger, loans, reports
from app.routers.budget import commitment_out, limit_out

router = APIRouter(tags=["money"])


def _entry(e) -> EntryOut:
    return EntryOut(id=e.id, kind=e.kind.value, memo=e.memo, effective_at=e.effective_at)


def accounts_out(db: Session, user_id: int, b: ledger.Balances) -> list[AccountOut]:
    rows = db.scalars(select(Account).where(Account.user_id == user_id).order_by(Account.id))
    pend = ledger.pending_by_account(db, user_id)
    return [AccountOut(id=a.id, name=a.name, kind=a.kind, identifier=a.identifier, institution=a.institution,
                       archived=a.archived, balance=to_pkr(b.accounts.get(a.id, 0)),
                       unsorted=to_pkr(pend.get(a.id, 0))) for a in rows]


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return accounts_out(db, user.id, ledger.balances(db, user.id))


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(body: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = ledger.create_account(db, user.id, body.name, body.kind, to_paisa(body.opening_balance),
                              identifier=body.identifier, institution=body.institution, as_of=body.as_of)
    return AccountOut(id=a.id, name=a.name, kind=a.kind, identifier=a.identifier, institution=a.institution,
                      archived=a.archived,
                      balance=to_pkr(to_paisa(body.opening_balance)))


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: int, body: AccountPatch, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    a = ledger.update_account(db, user.id, account_id, name=body.name, identifier=body.identifier,
                              institution=body.institution, archived=body.archived)
    bal = ledger.balances(db, user.id).accounts.get(a.id, 0)
    return AccountOut(id=a.id, name=a.name, kind=a.kind, identifier=a.identifier, institution=a.institution,
                      archived=a.archived, balance=to_pkr(bal))


def _pot_out(p: Pot, bal: int, owed: int = 0, spent: int = 0) -> PotOut:
    return PotOut(id=p.id, name=p.name, kind=p.kind, protected=p.protected, archived=p.archived, balance=to_pkr(bal),
                  account_id=p.account_id, owed=to_pkr(owed), free=to_pkr(bal - owed), spent_month=to_pkr(spent))


def pots_out(db: Session, user_id: int, b: ledger.Balances, pots: list[Pot], owed: dict[int, int]) -> list[PotOut]:
    spent = reports.spent_by_pot(db, user_id)
    return [_pot_out(p, b.pots.get(p.id, 0), owed.get(p.id, 0), spent.get(p.id, 0)) for p in pots]


def user_pots(db: Session, user_id: int) -> list[Pot]:
    return list(db.scalars(select(Pot).where(Pot.user_id == user_id).order_by(Pot.id)))


@router.get("/pots", response_model=list[PotOut])
def list_pots(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return pots_out(db, user.id, ledger.balances(db, user.id), user_pots(db, user.id), loans.owed_by_pot(db, user.id))


@router.post("/pots", response_model=PotOut, status_code=201)
def create_pot(body: PotIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    account_id = body.account_id
    if account_id is None:   # REQ-LED-14: the only account is the default; with several the user must choose
        active = list(db.scalars(select(Account).where(Account.user_id == user.id, Account.archived.is_(False))))
        if len(active) == 1:
            account_id = active[0].id
        elif len(active) > 1:
            raise ledger.InvalidOperation("Choose which account this pot is kept in")
    return _pot_out(ledger.create_pot(db, user.id, body.name, body.protected, account_id), 0)


@router.patch("/pots/{pot_id}", response_model=PotOut)
def update_pot(pot_id: int, body: PotPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    extra = {"account_id": body.account_id} if "account_id" in body.model_fields_set else {}
    p = ledger.update_pot(db, user.id, pot_id, name=body.name, protected=body.protected, archived=body.archived,
                          **extra)
    return _pot_out(p, ledger.balances(db, user.id).pots.get(p.id, 0), loans.owed_by_pot(db, user.id).get(p.id, 0),
                    reports.spent_by_pot(db, user.id).get(p.id, 0))


@router.get("/summary", response_model=SummaryOut)
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Combined, reserved and available funds for the dashboard (REQ-AFF-03)."""
    return summary_out(db, user.id, ledger.balances(db, user.id), user_pots(db, user.id))


def summary_out(db: Session, user_id: int, b: ledger.Balances, pot_rows: list[Pot]) -> SummaryOut:
    pots = {p.id: p for p in pot_rows}
    reserved = sum(v for pid, v in b.pots.items() if pots[pid].protected)
    pending = sum(v for pid, v in b.pots.items() if pots[pid].kind == PotKind.pending)
    open_reviews = db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == user_id, ReviewItem.resolved.is_(False)))
    unsorted = ledger.unsorted_spending(db, user_id)
    if features.POTS not in features.of_id(db, user_id):   # one balance, nothing set aside
        total = to_pkr(b.total_accounts)
        return SummaryOut(combined_balance=total, reserved=to_pkr(0), available=total, pending=to_pkr(pending),
                          unsorted_out=to_pkr(unsorted), review_items=open_reviews)
    return SummaryOut(combined_balance=to_pkr(b.total_accounts), reserved=to_pkr(reserved),
                      available=to_pkr(b.total_pots - reserved - pending - unsorted), pending=to_pkr(pending),
                      unsorted_out=to_pkr(unsorted), review_items=open_reviews)


@router.post("/transfers", response_model=EntryOut, status_code=201)
def transfer(body: TransferIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _entry(ledger.transfer(db, user.id, body.from_account, body.to_account, body.paisa,
                                  operation_id=body.operation_id, memo=body.memo, allow_overdraw=False))


@router.post("/reallocations", response_model=EntryOut, status_code=201)
def reallocate(body: ReallocationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _entry(ledger.reallocate(db, user.id, body.from_pot, body.to_pot, body.paisa,
                                    confirm_protected=body.confirm_protected, operation_id=body.operation_id))


@router.post("/pots/repair")
def repair_pots(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, int]:
    """Undo pot moves left behind by transfers that were sent back to Review or unlinked."""
    return {"reversed": ledger.repair_transfer_pots(db, user.id)}


@router.post("/pots/balances")
def set_pot_balances(body: PotBalancesIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, bool]:
    """Start fresh from today: set pots to what they really hold; the difference goes to or comes from
    Not in a pot. Run POST /pots/repair first so pot moves left by undone transfers are gone."""
    e = ledger.set_pot_balances(db, user.id, {t.pot_id: to_paisa(t.amount) for t in body.pots},
                                confirm_protected=body.confirm_protected)
    return {"changed": e is not None}


@router.post("/entries/{entry_id}/reverse", response_model=EntryOut, status_code=201)
def reverse(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _entry(ledger.reverse_entry(db, user.id, entry_id))


@router.get("/preview/spend", response_model=SpendPreviewOut)
def preview_spend(pot_id: int, amount: str = Query(examples=["3000"]), label_id: int | None = None,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Read-only affordability check (REQ-AFF-01/02)."""
    paisa = to_paisa(amount)
    p = ledger.preview_spend(db, user.id, pot_id, paisa)
    due = budget.upcoming(db, user.id, 30, pot_id if features.has(user, features.POTS) else None)
    after_due = p.pot_balance_after - sum(c.amount for c in due)
    return SpendPreviewOut(pot_id=p.pot_id, pot_balance=to_pkr(p.pot_balance),
                           pot_balance_after=to_pkr(p.pot_balance_after), available_total=to_pkr(p.available_total),
                           protected=p.protected, fits_in_pot=p.pot_balance_after >= 0,
                           limits_after=[limit_out(x) for x in budget.limit_statuses(db, user.id, paisa, pot_id, label_id)
                                         if (x.label_id == label_id if x.label_id is not None else x.pot_id in (None, pot_id))],
                           commitments_due=[commitment_out(c) for c in due],
                           pot_after_commitments=to_pkr(after_due) if due else None)


@router.post("/reconciliations", response_model=ReconcileOut, status_code=201)
def reconcile(body: ReconcileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = ledger.reconcile(db, user.id, body.account_id, to_paisa(body.confirmed_balance), body.as_of,
                         adjust=body.adjust)
    return ReconcileOut(id=r.id, account_id=r.account_id, as_of=r.as_of,
                        confirmed_balance=to_pkr(r.confirmed_balance), recorded_balance=to_pkr(r.recorded_balance),
                        difference=to_pkr(r.confirmed_balance - r.recorded_balance),
                        adjusted=r.adjustment_entry_id is not None)
