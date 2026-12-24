"""Ask Tally (SRS 4.16, REQ-AI-01..19)."""
import base64
import binascii
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from app.models import AssistantAction, User
from app.schemas import (ApplyIn, ApplyResult, AskIn, AskOut, AssistantIn, AssistantOut, ChatTurn, DescribeIn, DoneIO, DraftIO,
                         PlanApplied, PlanApplyIn, PlanOut, PlanPartIO, SpeakIn, UndoIn, UndoOut)
from app.security import RateLimiter
from app.services import actions, assistant, describe, talk
from app.services.ledger import InvalidOperation, LedgerError

router = APIRouter(prefix="/assistant", tags=["assistant"])
limiter = RateLimiter(limit=20, window=60)  # per user: well under Groq's free 30/min
speech_limiter = RateLimiter(limit=30, window=60)


@router.get("/status")
def status_(user: User = Depends(current_user), settings: Settings = Depends(get_settings)):
    return {"available": bool(settings.groq_api_key), "allowed": bool(user.llm_opt_in),
            "voice": user.ask_voice, "ask_first": bool(user.ask_first)}


def _draft_in(d: DraftIO) -> assistant.Draft:
    data = d.model_dump()
    data["change"] = d.change.model_dump(exclude_defaults=True) if d.change is not None else None
    return assistant.Draft(**data)


def _drafts_out(ds: list[assistant.Draft]) -> list[DraftIO]:
    return [DraftIO(**assistant.draft_dict(d)) for d in ds]


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db),
        settings: Settings = Depends(get_settings)):
    """One turn of the conversation, typed or spoken. Clear requests are carried out here and come back in
    `done` with an undo; anything that needs the user comes back in `drafts` or `choices` (REQ-AI-14..16)."""
    _allowed(user)
    heard = None
    try:
        if body.audio:
            try:
                audio = base64.b64decode(body.audio, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "That recording didn't arrive in one piece. Try again.") from exc
            heard = assistant.transcribe(db, settings, user.id, audio, body.audio_type)
        text = heard if heard is not None else body.text
        waiting = [_draft_in(d) for d in body.waiting]
        choices = [_draft_in(d) for d in body.choices]
        if len(text.strip()) < (2 if heard is not None else 1):
            line = "I didn't catch that. Try again a little closer to the mic." if heard is not None else "Tell me what to do."
            return AskOut(reply=line, say=line, heard=heard, drafts=body.waiting, choices=body.choices)
        t = talk.converse(db, settings, user, text, op=f"ask:{body.request_id}", history=[h.model_dump() for h in body.history],
                          waiting=waiting, choices=choices, spoken=body.spoken)
    except InvalidOperation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return AskOut(reply=t.reply, say=t.say, lang="ur" if assistant._roman_urdu(t.say or "") else "en",
                  drafts=_drafts_out(t.drafts), choices=_drafts_out(t.choices), done=[DoneIO(**d) for d in t.done],
                  cards=t.cards, open=t.open, memo=t.memo, heard=heard, voice=t.voice, end=t.end)


@router.post("/undo", response_model=UndoOut)
def undo(body: UndoIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Put back changes Ask Tally made, exactly as they were, or say why that's no longer possible."""
    rows = list(db.scalars(select(AssistantAction).where(AssistantAction.user_id == user.id, AssistantAction.id.in_(body.ids))))
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That isn't something I did")
    out = actions.undo(db, user.id, rows)
    return UndoOut(undone=[r.id for r in out.rows], text=out.text, problems=out.problems)


@router.post("/speak")
def speak(body: SpeakIn, user: User = Depends(current_user), settings: Settings = Depends(get_settings)):
    """One short piece of a reply in a natural voice (WAV). 503 is normal: the phone's own voice takes over."""
    if not user.llm_opt_in or not user.ask_voice:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Spoken replies are off")
    if not speech_limiter.allow(f"u{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too much talking. Wait a minute.")
    try:
        wav = talk.speak(settings, body.text)
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})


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
    return AssistantOut(drafts=_drafts_out(p.drafts), reply=p.reply, cards=p.cards)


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
    return AssistantOut(drafts=_drafts_out(p.drafts), reply=p.reply, cards=p.cards, heard=heard)


@router.post("/apply", response_model=ApplyResult)
def apply(body: ApplyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Carry out the drafts the user confirmed, one by one, through the normal services and checks.
    Each draft has its own operation id, so tapping Confirm twice never records anything twice."""
    done, failed, acts = [], [], []
    for i, d in enumerate(body.drafts):
        try:
            out = actions.do(db, user.id, _draft_in(d), f"{body.operation_id}:{i}")
        except (LedgerError, ValueError) as exc:
            db.rollback()
            failed.append(f"{d.title or d.kind.capitalize()}: {exc}")
            continue
        if out.rows:
            done.append(out.text)
            acts.append(DoneIO(ids=[r.id for r in out.rows], text=out.text, undoable=out.undoable))
        failed += out.problems
    return ApplyResult(done=done, failed=failed, actions=acts)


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
