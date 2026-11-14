"""SC-05 instant alerts: connect the Tally inbox to Gmail push, receive pushes, renew the watch."""
import hmac
import logging
from html import escape

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import SessionLocal, get_db
from app.services import gmail_push, mailbox

router = APIRouter(prefix="/internal/gmail", tags=["internal"], include_in_schema=False)
log = logging.getLogger("tally.gmail_push")


def _callback_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return f"{proto}://{request.headers.get('host', request.url.netloc)}/internal/gmail/callback"


def _page(title: str, text: str, code: int = 200) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta name=viewport content='width=device-width'><title>{escape(title)}</title>"
                        f"<body style='font:16px system-ui;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
                        f"<h1 style='font-size:1.4rem'>{escape(title)}</h1><p>{escape(text)}</p>", status_code=code)


@router.get("/connect")
def connect(request: Request, settings: Settings = Depends(get_settings)):
    """Starts Google sign-in for the Tally inbox account. Any other account is refused at the callback."""
    if not gmail_push.configured(settings):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return RedirectResponse(gmail_push.auth_url(settings, _callback_url(request)))


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = "",
             db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not gmail_push.configured(settings):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if error or not code or not gmail_push.check_state(settings, state):
        return _page("Not connected", "The sign-in was cancelled or expired. Start again from the connect link.", 400)
    try:
        link = gmail_push.connect(db, settings, code, _callback_url(request))
    except gmail_push.PushError as exc:
        return _page("Not connected", str(exc), 400)
    return _page("Instant alerts are on",
                 f"{link.email} is connected. New bank alerts now reach Tally within seconds. You can close this tab.")


@router.post("/push", status_code=204)
def push(authorization: str = Header(default=""), settings: Settings = Depends(get_settings)):
    """Pub/Sub calls this when the inbox changes. Signed by Google, or refused. Then: the normal poll."""
    try:
        gmail_push.verify_push(settings, authorization)
    except gmail_push.PushError as exc:
        log.warning("gmail push refused: %s", exc)
        raise HTTPException(status.HTTP_403_FORBIDDEN) from exc
    if settings.imap_password:
        res = mailbox.poll(settings, SessionLocal)
        if res.fetched:
            log.info("gmail push: %s", dict(res.outcomes))
    return Response(status_code=204)


@router.post("/renew")
def renew(x_cron_secret: str = Header(default=""), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    """Called daily by the scheduler: Gmail's watch lapses after 7 days."""
    if not settings.cron_secret or not hmac.compare_digest(x_cron_secret, settings.cron_secret):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if not gmail_push.configured(settings):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Gmail push is not configured")
    try:
        link = gmail_push.renew(db, settings)
    except gmail_push.PushError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {"watch_expires_at": link.watch_expires_at.isoformat()}
