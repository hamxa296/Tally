"""Labels, spending reviews and the one-request Home bundle (SRS 4.19, 4.20; NFR-PRF-04)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from app.models import Forwarding, LoanDirection, Transaction, TxnStatus, User
from app.money import to_pkr
from app.schemas import HomeOut, LabelIn, LabelOut, LabelPatch, ReportOut, SetLabelIn, TransactionOut
from app.services import budget, exports, features, labels, ledger, loans, notify, reports
from app.services.ledger import InvalidOperation, NotFound

router = APIRouter(tags=["labels and reviews"])


def _label(x) -> LabelOut:
    return LabelOut(id=x.id, name=x.name, color=x.color, archived=x.archived)


def _fail(exc: Exception):
    code = status.HTTP_404_NOT_FOUND if isinstance(exc, NotFound) else status.HTTP_400_BAD_REQUEST
    raise HTTPException(code, str(exc)) from exc


@router.get("/labels", response_model=list[LabelOut])
def list_labels(include_archived: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = [_label(x) for x in labels.listing(db, user.id, include_archived)]
    db.commit()  # the ready-made set is created on first use
    return out


@router.post("/labels", response_model=LabelOut, status_code=201)
def create_label(body: LabelIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return _label(labels.create(db, user.id, body.name, body.color))
    except (InvalidOperation, NotFound) as exc:
        _fail(exc)


@router.patch("/labels/{label_id}", response_model=LabelOut)
def change_label(label_id: int, body: LabelPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return _label(labels.change(db, user.id, label_id, name=body.name, color=body.color, archived=body.archived))
    except (InvalidOperation, NotFound) as exc:
        _fail(exc)


@router.put("/transactions/{txn_id}/label", response_model=TransactionOut)
def label_transaction(txn_id: int, body: SetLabelIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Say what a payment was for. Remembered for its payee (REQ-LBL-03)."""
    from app.routers.transactions import txn_out
    try:
        return txn_out(labels.set_label(db, user.id, txn_id, body.label_id))
    except (InvalidOperation, NotFound) as exc:
        _fail(exc)


def report_out(db: Session, user_id: int, r: reports.Report) -> ReportOut:
    current = r.start <= reports.today() < r.end
    return ReportOut(
        period=r.period, start=r.start, end=r.end, title=r.title, spent=to_pkr(r.spent), money_in=to_pkr(r.money_in),
        net=to_pkr(r.net), unsorted=to_pkr(r.unsorted), fees=to_pkr(r.fees), count=r.count,
        by_label=[{**x, "amount": to_pkr(x["amount"]), "previous": to_pkr(x["previous"])} for x in r.by_label],
        by_pot=[{**x, "amount": to_pkr(x["amount"])} for x in r.by_pot],
        top_payees=[{**x, "amount": to_pkr(x["amount"])} for x in r.top_payees],
        days=[{"date": d["date"].isoformat(), "spent": to_pkr(d["spent"])} for d in r.days],
        biggest={**r.biggest, "amount": to_pkr(r.biggest["amount"]), "on": r.biggest["on"].isoformat()} if r.biggest else None,
        loans={k: to_pkr(v) for k, v in r.loans.items()},
        previous={**r.previous, "spent": to_pkr(r.previous["spent"]), "money_in": to_pkr(r.previous["money_in"]),
                  "start": r.previous["start"].isoformat()},
        free_now=to_pkr(reports.free_to_spend(db, user_id)) if current else None,
    )


@router.get("/reports", response_model=ReportOut)
def get_report(period: str = Query("week", pattern="^(day|week|month)$"), on: date | None = Query(None, alias="date"),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Where the money went in the day, week (Monday to Sunday) or month holding `date` (REQ-REP-01..04)."""
    on = on or reports.today()
    if on > reports.today() + timedelta(days=1) or on.year < 2000:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a date up to today")
    return report_out(db, user.id, reports.build(db, user.id, period, on))


def to_review(db: Session, user_id: int) -> int:
    """The Review badge: unsorted payments, open review items and own transfers still needing a step."""
    from app.models import ReviewItem
    if features.MONEY not in features.of_id(db, user_id):
        return 0   # no Review in this Tally
    pending = db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending, Transaction.parent_id.is_(None))) or 0
    items = db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == user_id, ReviewItem.resolved.is_(False))) or 0
    pots = db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.user_id == user_id, Transaction.pot_move_pending.is_(True))) or 0
    return pending + items + pots + len(ledger.unpaired_transfers(db, user_id))


@router.get("/home", response_model=HomeOut)
def home(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Home and the menu in one request, so opening the app is one round trip, not fifteen (NFR-PRF-04)."""
    from app.routers.auth import _user_out
    from app.routers.budget import commitment_out, limit_out
    from app.routers.money import accounts_out, pots_out, summary_out, user_pots
    on = features.of(user)
    labs = labels.listing(db, user.id)
    fwd = db.scalar(select(Forwarding.status).where(Forwarding.user_id == user.id))
    # Balances, pots and loans are read once here and shared by the summary, accounts and pots below.
    b = ledger.balances(db, user.id)
    pot_rows = user_pots(db, user.id)
    views = loans.list_registered(db, user.id)
    owe = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.borrowed)
    owed = sum(max(v.outstanding, 0) for v in views if v.loan.direction == LoanDirection.lent)
    week = reports.build(db, user.id, "week")
    out = HomeOut(
        user=_user_out(user), summary=summary_out(db, user.id, b, pot_rows), accounts=accounts_out(db, user.id, b),
        pots=pots_out(db, user.id, b, pot_rows, loans.owed_by_pot(db, user.id, views)),
        labels=[_label(x) for x in labs], to_review=to_review(db, user.id),
        unread=notify.unread_count(db, user.id),
        forwarding_status=fwd.value if fwd is not None else "not_set_up",
        # Parts that are off stay out of the answer (and their queries out of the way).
        limits=[] if features.PLAN not in on else [limit_out(x) for x in budget.shown_limits(db, user.id) if x.level != "ok"],
        bills=[] if features.PLAN not in on else [commitment_out(c) for c in budget.upcoming(db, user.id, days=7)],
        loans={"owed_to_me": to_pkr(owed), "i_owe": to_pkr(owe)},
        assistant={"available": bool(settings.groq_api_key), "allowed": bool(user.llm_opt_in)},
        week={"title": week.title, "start": week.start.isoformat(), "spent": to_pkr(week.spent),
              "previous": to_pkr(week.previous["spent"]),
              "by_label": [{"name": x["name"], "color": x["color"], "amount": to_pkr(x["amount"])} for x in week.by_label[:4]]},
    )
    db.commit()
    return out


@router.get("/exports/{kind}")
def export(kind: str, start: date | None = None, end: date | None = None,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Spending as CSV for a date range, both ends included (REQ-REP-07).

    kind: transactions, by_label, by_pot, by_month, or all (a zip of the four).
    Defaults to this month so far.
    """
    if kind not in exports.KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown export. Pick one of: {', '.join(exports.KINDS)}")
    t = reports.today()
    start = start or t.replace(day=1)
    end = end or t
    if end < start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The end date is before the start date")
    if (end - start).days > exports.MAX_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a range of ten years or less")
    data = exports.build(db, user.id, kind, start, end + timedelta(days=1))
    name = exports.filename(kind, start, end)
    media = "application/zip" if kind == "all" else "text/csv; charset=utf-8"
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
