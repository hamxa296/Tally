"""SC-05 instant alerts: Gmail push via Pub/Sub. Google is never called; its keys and replies are faked."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db import get_db
from app.main import app
from app.models import GmailLink
from app.routers import gmail_push as routes
from app.services import gmail_push

SA = "tally-push@tally-inbox.iam.gserviceaccount.com"
AUD = "https://api.example.com/internal/gmail/push"
S = Settings(inbox_address="tally.inbox@gmail.com", imap_password="x", cron_secret="c" * 32,
             secret_key="k" * 40, gmail_client_id="cid", gmail_client_secret="csecret",
             gmail_topic="projects/p/topics/t", gmail_push_account=SA, gmail_push_audience=AUD)

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJWKS:
    def get_signing_key_from_jwt(self, _token):
        return type("K", (), {"key": KEY.public_key()})()


def token(key=KEY, **over):
    claims = {"iss": "https://accounts.google.com", "aud": AUD, "email": SA, "email_verified": True,
              "iat": int(time.time()), "exp": int(time.time()) + 600, "sub": "1"}
    claims.update(over)
    return "Bearer " + jwt.encode(claims, key, algorithm="RS256")


# --- verifying the push ------------------------------------------------------------------------

def test_push_signed_by_our_service_account_is_accepted():
    assert gmail_push.verify_push(S, token(), jwks=FakeJWKS())["email"] == SA


@pytest.mark.parametrize("auth", [
    "", "Bearer", "Basic abc", "Bearer not-a-jwt",
])
def test_push_without_a_valid_token_is_refused(auth):
    with pytest.raises(gmail_push.PushError):
        gmail_push.verify_push(S, auth, jwks=FakeJWKS())


@pytest.mark.parametrize("over", [
    {"email": "someone-else@gmail.com"},                 # any Google account can get a Google token
    {"email_verified": False},
    {"aud": "https://evil.example/push"},                # token minted for another service
    {"iss": "https://evil.example"},
    {"exp": int(time.time()) - 10},
])
def test_push_with_wrong_claims_is_refused(over):
    with pytest.raises(gmail_push.PushError):
        gmail_push.verify_push(S, token(**over), jwks=FakeJWKS())


def test_push_signed_with_another_key_is_refused():
    with pytest.raises(gmail_push.PushError):
        gmail_push.verify_push(S, token(key=OTHER_KEY), jwks=FakeJWKS())


def test_push_refused_when_not_configured():
    with pytest.raises(gmail_push.PushError):
        gmail_push.verify_push(Settings(), token(), jwks=FakeJWKS())


# --- state and token storage -------------------------------------------------------------------

def test_oauth_state_is_signed_and_expires():
    st = gmail_push.make_state(S, now=1000)
    assert gmail_push.check_state(S, st, now=1100)
    assert not gmail_push.check_state(S, st, now=1000 + gmail_push.STATE_TTL + 1)
    assert not gmail_push.check_state(S, st.replace(st[-1], "0" if st[-1] != "0" else "1"), now=1100)
    assert not gmail_push.check_state(S, "x.y", now=1100)


def test_refresh_token_is_encrypted_at_rest():
    enc = gmail_push.encrypt(S, "1//refresh")
    assert "refresh" not in enc and gmail_push.decrypt(S, enc) == "1//refresh"
    with pytest.raises(gmail_push.PushError):
        gmail_push.decrypt(Settings(secret_key="another" * 6), enc)


def test_auth_url_asks_only_for_metadata_scope():
    url = gmail_push.auth_url(S, "https://api.example.com/internal/gmail/callback")
    assert "gmail.metadata" in url and "gmail.readonly" not in url and "access_type=offline" in url


# --- connecting and renewing -------------------------------------------------------------------

def fake_google(email="tally.inbox@gmail.com", refresh="1//r"):
    calls = []

    def _http(url, data=None, token=None, as_json=False):
        calls.append(url)
        if url == gmail_push.TOKEN_URL:
            out = {"access_token": "at"}
            if data.get("grant_type") == "authorization_code" and refresh:
                out["refresh_token"] = refresh
            return out
        if url.endswith("/profile"):
            return {"emailAddress": email}
        if url.endswith("/watch"):
            assert data["topicName"] == S.gmail_topic and data["labelIds"] == ["INBOX"]
            return {"historyId": "1", "expiration": str(int((time.time() + 7 * 86400) * 1000))}
        raise AssertionError(url)
    return _http, calls


def test_connect_stores_encrypted_token_and_starts_watch(db, monkeypatch):
    http, calls = fake_google()
    monkeypatch.setattr(gmail_push, "_http", http)
    link = gmail_push.connect(db, S, "code", "https://x/cb")
    assert link.email == "tally.inbox@gmail.com" and link.watch_expires_at is not None
    assert gmail_push.decrypt(S, link.refresh_token_enc) == "1//r"
    assert any(c.endswith("/watch") for c in calls)


def test_connect_refuses_any_other_account(db, monkeypatch):
    monkeypatch.setattr(gmail_push, "_http", fake_google(email="attacker@gmail.com")[0])
    with pytest.raises(gmail_push.PushError):
        gmail_push.connect(db, S, "code", "https://x/cb")
    assert db.get(GmailLink, 1) is None


def test_renew_uses_stored_token(db, monkeypatch):
    monkeypatch.setattr(gmail_push, "_http", fake_google()[0])
    gmail_push.connect(db, S, "code", "https://x/cb")
    http, calls = fake_google()
    monkeypatch.setattr(gmail_push, "_http", http)
    gmail_push.renew(db, S)
    assert calls[0] == gmail_push.TOKEN_URL and calls[1].endswith("/watch")


# --- routes ------------------------------------------------------------------------------------

@pytest.fixture()
def client(engine, monkeypatch):
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: S
    polls = []
    monkeypatch.setattr(routes.mailbox, "poll", lambda s, f: polls.append(1) or routes.mailbox.PollResult())
    monkeypatch.setattr(gmail_push, "_jwks", FakeJWKS())
    with TestClient(app) as c:
        c.polls = polls
        yield c
    app.dependency_overrides.clear()


def test_push_route_polls_only_for_signed_requests(client):
    assert client.post("/internal/gmail/push", json={}).status_code == 403
    assert client.post("/internal/gmail/push", headers={"Authorization": token(email="x@gmail.com")}).status_code == 403
    assert client.polls == []
    assert client.post("/internal/gmail/push", headers={"Authorization": token()}, json={}).status_code == 204
    assert client.polls == [1]


def test_connect_redirects_to_google_and_callback_checks_state(client):
    r = client.get("/internal/gmail/connect", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith(gmail_push.AUTH_URL)
    assert client.get("/internal/gmail/callback?code=x&state=forged").status_code == 400


def test_renew_needs_the_cron_secret(client):
    assert client.post("/internal/gmail/renew").status_code == 404
    r = client.post("/internal/gmail/renew", headers={"X-Cron-Secret": "c" * 32})
    assert r.status_code == 503  # nothing connected yet


def test_routes_hidden_when_push_is_not_configured(client):
    app.dependency_overrides[get_settings] = lambda: Settings(cron_secret="c" * 32)
    assert client.get("/internal/gmail/connect", follow_redirects=False).status_code == 404


def test_renew_if_due_renews_once_a_day(db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(gmail_push, "_http", fake_google()[0])
    assert gmail_push.renew_if_due(db, S) is False          # nothing connected yet
    link = gmail_push.connect(db, S, "code", "https://x/cb")  # fresh watch: ~7 days left
    assert gmail_push.renew_if_due(db, S) is False
    link.watch_expires_at = datetime.now(timezone.utc) + timedelta(days=5)
    db.commit()
    http, calls = fake_google()
    monkeypatch.setattr(gmail_push, "_http", http)
    assert gmail_push.renew_if_due(db, S) is True and calls[-1].endswith("/watch")
    assert gmail_push.renew_if_due(db, Settings()) is False   # push not configured: never touches Google
