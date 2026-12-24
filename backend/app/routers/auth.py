import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from app.models import User
from app.schemas import Credentials, GoogleIn, ResetConfirmIn, ResetRequestIn, DeleteAccountIn, RegisterIn, TokenOut, UserOut, UserPatch
from app.security import client_ip, create_token, hash_password, ip_limiter, login_limiter, verify_password
from app.services import budget, features, google_auth, ledger, mailer, resets

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    with ledger.atomic(db):
        user = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name)
        db.add(user)
        db.flush()
        ledger.ensure_system_pots(db, user.id)
    return TokenOut(access_token=create_token(user.id, user.token_version))


@router.post("/login", response_model=TokenOut)
def login(body: Credentials, request: Request, db: Session = Depends(get_db)):
    client = client_ip(request)
    # Per IP+email (stops guessing one account) and a looser per-IP cap (stops spraying many accounts).
    if not (login_limiter.allow(f"{client}|{body.email.lower()}") and ip_limiter.allow(client)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Try again later.")
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    return TokenOut(access_token=create_token(user.id, user.token_version))


@router.get("/google/config")
def google_config(settings: Settings = Depends(get_settings)):
    """The web client ID the sign-in button needs; null hides the button."""
    return {"client_id": settings.google_client_id or None}


@router.post("/google", response_model=TokenOut)
def google(body: GoogleIn, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Sign in or sign up with a Google ID token (REQ-AUTH-05). Google has verified the email,
    so an existing account with that email is signed in, not duplicated."""
    if not ip_limiter.allow(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Try again later.")
    if not settings.google_client_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Google sign-in is not set up")
    try:
        email, name = google_auth.verify(body.credential, settings.google_client_id)
    except google_auth.InvalidToken as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google sign-in failed. Please try again.") from exc
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        with ledger.atomic(db):
            # No password: a random one nobody knows. "Forgot password" style flows aren't needed.
            user = User(email=email, password_hash=hash_password(secrets.token_urlsafe(32)), full_name=name,
                        email_verified=True)
            db.add(user)
            db.flush()
            ledger.ensure_system_pots(db, user.id)
        return TokenOut(access_token=create_token(user.id, user.token_version), created=True)
    reset = not user.email_verified
    if reset:
        # Someone may have signed up with this email without owning it (password sign-up doesn't
        # check the inbox). Google just proved ownership: retire that password and sign out every
        # session it opened, so a squatter can't keep watching the real owner's money.
        with ledger.atomic(db):
            user.password_hash = hash_password(secrets.token_urlsafe(32))
            user.token_version = (user.token_version or 0) + 1
            user.email_verified = True
    return TokenOut(access_token=create_token(user.id, user.token_version), password_reset=reset)


@router.post("/reset/request", status_code=202)
def reset_request(body: ResetRequestIn, request: Request, db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    """Email a 6-digit code. The answer is the same whether or not the email has an account."""
    if not ip_limiter.allow(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
    try:
        resets.request(db, settings, body.email)
    except mailer.MailNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Password reset is not available right now") from exc
    except OSError as exc:  # SMTP down: say so rather than pretend a code was sent
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Couldn't send the email. Try again soon.") from exc
    return {"sent": True}


@router.post("/reset/confirm", response_model=TokenOut)
def reset_confirm(body: ResetConfirmIn, request: Request, db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    if not ip_limiter.allow(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
    user = resets.confirm(db, settings, body.email, body.code, body.password)
    return TokenOut(access_token=create_token(user.id, user.token_version))


@router.post("/refresh", response_model=TokenOut)
def refresh(user: User = Depends(current_user)):
    """Clients call this on use, so a session only expires after 7 days of inactivity (REQ-AUTH-03)."""
    return TokenOut(access_token=create_token(user.id, user.token_version))


def _user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, full_name=u.full_name, llm_opt_in=u.llm_opt_in,
                   security_discards=u.security_discards or 0, sort_mode=u.sort_mode or "ask",
                   income_day=u.income_day, next_income_on=u.next_income_on, digests=[d for d in (u.digests or "").split(",") if d],
                   ask_voice=u.ask_voice, ask_first=bool(u.ask_first),
                   features=[f for f in features.ALL if features.has(u, f)], setup_done=features.answered(u))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return _user_out(user)


@router.patch("/me", response_model=UserOut)
def update_me(body: UserPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    with ledger.atomic(db):
        if body.full_name is not None:
            user.full_name = body.full_name.strip() or None
        if body.llm_opt_in is not None:
            user.llm_opt_in = body.llm_opt_in
        if body.sort_mode is not None:
            user.sort_mode = body.sort_mode
        if body.income_day is not None:
            user.income_day = body.income_day or None
        if "next_income_on" in body.model_fields_set:   # REQ-AFF-06
            d = body.next_income_on
            if d is not None and not budget.today() < d <= budget.today() + timedelta(days=400):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a date after today and within about a year")
            user.next_income_on = d
        if body.digests is not None:
            user.digests = ",".join(p for p in ("day", "week", "month") if p in body.digests)
        if body.ask_voice is not None:
            user.ask_voice = body.ask_voice
        if body.ask_first is not None:
            user.ask_first = body.ask_first
        if body.features is not None:
            try:
                features.save(db, user, body.features)
            except ValueError as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _user_out(user)


@router.delete("/me", status_code=204)
def delete_me(body: DeleteAccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Permanently delete the account and all data (REQ-AUTH-05)."""
    if body.confirm != "DELETE":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Type "DELETE" to confirm')
    ledger.delete_user(db, user.id)
