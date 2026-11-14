"""Instant alerts (SC-05): Gmail push notifications through Google Cloud Pub/Sub.

Flow:
  1. Once, someone signs in as the Tally inbox account at /internal/gmail/connect. Tally asks only for
     the gmail.metadata scope and refuses any account other than settings.inbox_address.
  2. Tally calls Gmail's users.watch, so every change to the inbox's INBOX label is published to the
     Pub/Sub topic. Pub/Sub POSTs each notification to /internal/gmail/push.
  3. The push handler checks that Google signed the request as our Pub/Sub service account, then
     runs the ordinary IMAP poll. The notification body (address + historyId) is not used at all,
     so nothing in it can change what is processed.
  4. Gmail's watch lapses after 7 days, so the scheduled poll renews it once a day (renew_if_due);
     /internal/gmail/renew does the same on demand.

The IMAP poller on a schedule stays on as the fallback: if push breaks, alerts are only slower.
Only the standard library is used for the HTTP calls.
"""
import base64
import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import GmailLink

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
GOOGLE_CERTS = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_TTL = 600

_jwks: jwt.PyJWKClient | None = None


class PushError(Exception):
    pass


def configured(s: Settings) -> bool:
    return bool(s.gmail_client_id and s.gmail_client_secret and s.gmail_topic)


# --- small crypto helpers -------------------------------------------------------------------------

def _fernet(s: Settings) -> Fernet:
    key = hashlib.sha256(b"tally-gmail-token:" + s.secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(s: Settings, value: str) -> str:
    return _fernet(s).encrypt(value.encode()).decode()


def decrypt(s: Settings, value: str) -> str:
    try:
        return _fernet(s).decrypt(value.encode()).decode()
    except InvalidToken as exc:  # server secret rotated: the inbox must be connected again
        raise PushError("stored Gmail token can no longer be read; connect the inbox again") from exc


def make_state(s: Settings, now: float | None = None) -> str:
    ts = str(int(now if now is not None else time.time()))
    sig = hmac.new(s.secret_key.encode(), b"gmail-state:" + ts.encode(), hashlib.sha256).hexdigest()
    return f"{ts}.{sig}"


def check_state(s: Settings, state: str, now: float | None = None) -> bool:
    ts, _, sig = state.partition(".")
    if not ts.isdigit():
        return False
    good = hmac.new(s.secret_key.encode(), b"gmail-state:" + ts.encode(), hashlib.sha256).hexdigest()
    fresh = (now if now is not None else time.time()) - int(ts) <= STATE_TTL
    return fresh and hmac.compare_digest(sig, good)


# --- Google HTTP calls ------------------------------------------------------------------------------

def _http(url: str, data: dict | None = None, token: str | None = None, as_json: bool = False) -> dict:
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        if as_json:
            body, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
        else:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - fixed Google URLs only
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode(errors="replace")
        raise PushError(f"Google returned {exc.code}: {detail}") from exc


def auth_url(s: Settings, redirect_uri: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": s.gmail_client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent",
        "login_hint": s.inbox_address, "state": make_state(s),
    })


def _access_token(s: Settings, refresh_token: str) -> str:
    out = _http(TOKEN_URL, {"client_id": s.gmail_client_id, "client_secret": s.gmail_client_secret,
                            "refresh_token": refresh_token, "grant_type": "refresh_token"})
    return out["access_token"]


def _watch(s: Settings, access_token: str) -> datetime:
    out = _http(f"{GMAIL}/watch", {"topicName": s.gmail_topic, "labelIds": ["INBOX"],
                                   "labelFilterBehavior": "INCLUDE"}, token=access_token, as_json=True)
    return datetime.fromtimestamp(int(out["expiration"]) / 1000, tz=timezone.utc)


def connect(db: Session, s: Settings, code: str, redirect_uri: str) -> GmailLink:
    """Finish the OAuth sign-in: only the Tally inbox account is accepted. Then start the watch."""
    tokens = _http(TOKEN_URL, {"client_id": s.gmail_client_id, "client_secret": s.gmail_client_secret,
                               "code": code, "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    refresh, access = tokens.get("refresh_token"), tokens["access_token"]
    email = _http(f"{GMAIL}/profile", token=access).get("emailAddress", "").lower()
    if email != s.inbox_address.lower():
        raise PushError(f"signed in as the wrong account; use {s.inbox_address}")
    if not refresh:
        raise PushError("Google sent no refresh token; remove Tally's access in the Google account and retry")
    link = db.get(GmailLink, 1) or GmailLink(id=1)
    link.email, link.refresh_token_enc = email, encrypt(s, refresh)
    link.watch_expires_at = _watch(s, access)
    db.add(link)
    db.commit()
    return link


def renew(db: Session, s: Settings) -> GmailLink:
    link = db.get(GmailLink, 1)
    if link is None:
        raise PushError("the inbox is not connected yet")
    link.watch_expires_at = _watch(s, _access_token(s, decrypt(s, link.refresh_token_enc)))
    db.commit()
    return link


RENEW_EVERY = timedelta(days=1)
WATCH_DAYS = timedelta(days=7)


def renew_if_due(db: Session, s: Settings) -> bool:
    """Called on every scheduled poll: renews Gmail's watch once a day. Errors never break the poll."""
    if not configured(s):
        return False
    link = db.get(GmailLink, 1)
    if link is None:
        return False
    now = datetime.now(timezone.utc)
    exp = link.watch_expires_at
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp is not None and exp - now > WATCH_DAYS - RENEW_EVERY:
        return False
    renew(db, s)
    return True


# --- verifying Pub/Sub's push request --------------------------------------------------------------

def verify_push(s: Settings, authorization: str, jwks: jwt.PyJWKClient | None = None) -> dict:
    """Pub/Sub signs each push with a Google OIDC token for our service account. Anything else is refused."""
    global _jwks
    if not (s.gmail_push_account and s.gmail_push_audience):
        raise PushError("push is not configured")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise PushError("missing bearer token")
    client = jwks or _jwks or jwt.PyJWKClient(GOOGLE_CERTS, cache_keys=True)
    if jwks is None:
        _jwks = client
    try:
        key = client.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=s.gmail_push_audience,
                            options={"require": ["exp", "iat", "iss", "aud"]})
    except jwt.PyJWTError as exc:
        raise PushError(f"bad token: {exc.__class__.__name__}") from exc
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise PushError("wrong issuer")
    if claims.get("email", "").lower() != s.gmail_push_account.lower() or not claims.get("email_verified"):
        raise PushError("not our Pub/Sub service account")
    return claims
