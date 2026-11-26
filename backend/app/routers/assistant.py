"""Ask Tally (SRS 4.16, REQ-AI-01..06)."""
import base64
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from app.models import User
from app.schemas import (ApplyIn, ApplyResult, AssistantIn, AssistantOut, ChatTurn, DescribeIn, DraftIO, PlanApplied,
                         PlanApplyIn, PlanOut, PlanPartIO)
from app.security import RateLimiter
from app.services import assistant, describe
from app.services.ledger import InvalidOperation, LedgerError, NotFound

router = APIRouter(prefix="/assistant", tags=["assistant"])
limiter = RateLimiter(limit=20, window=60)  # per user: well under Groq's free 30/min


@router.get("/status")
def status_(user: User = Depends(current_user), settings: Settings = Depends(get_settings)):
    return {"available": bool(settings.groq_api_key), "allowed": bool(user.llm_opt_in)}


@router.post("/parse", response_model=AssistantOut)
def parse(body: AssistantIn, user: User = Depends(current_user), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    if not user.llm_opt_in:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Turn on AI help in Settings to use Ask Tally")
    if not limiter.allow(f"u{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's a lot of questions. Wait a minute.")
    try:
        p = assistant.parse(db, settings, user.id, body.text, history=[t.model_dump() for t in body.history])
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return AssistantOut(drafts=[DraftIO(**assistant.draft_dict(d)) for d in p.drafts], reply=p.reply, cards=p.cards)


def _voice_history(request: Request) -> list[dict]:
    """The body is raw audio, so earlier turns of the chat ride in a header (base64url JSON)."""
    raw = request.headers.get("x-ask-history", "")
    if not raw or len(raw) > 8000:
        return []
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        return [ChatTurn(**t).model_dump() for t in data[:8]] if isinstance(data, list) else []
    except (ValueError, TypeError):
        return []


@router.post("/voice", response_model=AssistantOut)
async def voice(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db),
                settings: Settings = Depends(get_settings)):
    """A voice note (raw audio body): transcribe it and turn it into drafts in the same request (REQ-AI-07)."""
    if not user.llm_opt_in:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Turn on AI help in Settings to use Ask Tally")
    if not limiter.allow(f"u{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's a lot of questions. Wait a minute.")
    audio = await request.body()
    try:
        heard = assistant.transcribe(db, settings, user.id, audio, request.headers.get("content-type", ""))
        if len(heard) < 2:
            return AssistantOut(drafts=[], reply="I didn't catch that. Try again a little closer to the mic.", heard=heard)
        p = assistant.parse(db, settings, user.id, heard, history=_voice_history(request))
    except InvalidOperation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return AssistantOut(drafts=[DraftIO(**assistant.draft_dict(d)) for d in p.drafts], reply=p.reply, cards=p.cards, heard=heard)


@router.post("/apply", response_model=ApplyResult)
def apply(body: ApplyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Carry out the drafts the user confirmed, one by one, through the normal services and checks.
    Each draft has its own operation id, so tapping Confirm twice never records anything twice."""
    done, failed = [], []
    for i, d in enumerate(body.drafts):
        draft = assistant.Draft(**{k: v for k, v in d.model_dump().items()})
        try:
            done.append(assistant.apply(db, user.id, draft, f"{body.operation_id}:{i}"))
        except (InvalidOperation, NotFound, ValueError) as exc:
            db.rollback()
            failed.append(f"{d.kind}: {exc}")
    return ApplyResult(done=done, failed=failed)


def _allowed(user: User) -> None:
    if not user.llm_opt_in:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Turn on AI help in Settings to use Ask Tally")
    if not limiter.allow(f"u{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "That's a lot of questions. Wait a minute.")


def _plan_out(p: describe.Plan, heard: str | None = None) -> PlanOut:
    return PlanOut(transaction_id=p.transaction_id, parts=[PlanPartIO(**vars(x)) for x in p.parts],
                   reply=p.reply, missing=p.missing, heard=heard)


@router.post("/describe/{txn_id}", response_model=PlanOut, tags=["review"])
def describe_payment(txn_id: int, body: DescribeIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)):
    """Review: "lunch with Ali, split 50/50, Food" → a plan for this one payment, to confirm in one tap."""
    _allowed(user)
    try:
        p = describe.plan(db, settings, user.id, txn_id, body.text, body.default_pot_id,
                          history=[t.model_dump() for t in body.history])
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return _plan_out(p)


@router.post("/describe/{txn_id}/voice", response_model=PlanOut, tags=["review"])
async def describe_by_voice(txn_id: int, request: Request, user: User = Depends(current_user),
                            db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The same, spoken: the body is raw audio; the card's pot rides in x-default-pot."""
    _allowed(user)
    audio = await request.body()
    try:
        default = int(request.headers.get("x-default-pot") or 0) or None
    except ValueError:
        default = None
    try:
        heard = assistant.transcribe(db, settings, user.id, audio, request.headers.get("content-type", ""))
        if len(heard) < 2:
            return PlanOut(transaction_id=txn_id, parts=[], reply="I didn't catch that. Try again a little closer to the mic.",
                           missing=["parts"], heard=heard)
        p = describe.plan(db, settings, user.id, txn_id, heard, default, history=_voice_history(request))
    except InvalidOperation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return _plan_out(p, heard)


@router.post("/describe/{txn_id}/apply", response_model=PlanApplied, tags=["review"])
def apply_plan(txn_id: int, body: PlanApplyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Carry out the confirmed plan through the normal Review services and checks."""
    parts = [describe.PlanPart(**p.model_dump()) for p in body.parts]
    try:
        done = describe.apply(db, user.id, txn_id, parts, body.pot_id, body.operation_id)
    except LedgerError:
        db.rollback()
        raise   # the app's ledger error handler gives the user the reason
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PlanApplied(done=done)
