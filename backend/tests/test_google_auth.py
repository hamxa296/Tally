"""Sign in with Google (REQ-AUTH-05): real RS256 tokens signed by a test key stand in for Google's."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db import get_db
from app.main import app
from app.security import ip_limiter, login_limiter
from app.services import google_auth

CID = "123-test.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _K:
    def __init__(self, k):
        self.key = k


def tok(key=KEY, **over):
    claims = {"iss": "https://accounts.google.com", "aud": CID, "exp": int(time.time()) + 600,
              "iat": int(time.time()), "email": "Sara@Gmail.com", "email_verified": True, "name": "Sara Khan",
              "sub": "1"}
    claims.update(over)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256")


@pytest.fixture()
def client(engine, monkeypatch):
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(google_auth._jwks, "get_signing_key_from_jwt", lambda t: _K(KEY.public_key()))
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: Settings(google_client_id=CID)
    login_limiter.reset()
    ip_limiter.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_config_exposes_client_id(client):
    assert client.get("/auth/google/config").json() == {"client_id": CID}


def test_first_google_sign_in_creates_account_then_signs_in(client):
    r = client.post("/auth/google", json={"credential": tok()})
    assert r.status_code == 200 and r.json()["created"] is True
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["email"] == "sara@gmail.com" and me["full_name"] == "Sara Khan"
    again = client.post("/auth/google", json={"credential": tok()})
    assert again.status_code == 200 and again.json()["created"] is False


def test_google_signs_into_existing_password_account(client):
    client.post("/auth/register", json={"email": "sara@gmail.com", "password": "longpassword1"})
    r = client.post("/auth/google", json={"credential": tok()})
    assert r.status_code == 200 and r.json()["created"] is False


def test_google_locks_out_whoever_set_an_unverified_password(client):
    """AF-10: someone signs up with sara@gmail.com without owning it. When Sara signs in with Google,
    their password stops working and their open session ends."""
    squat = client.post("/auth/register", json={"email": "sara@gmail.com", "password": "squatter123"}).json()
    sh = {"Authorization": f"Bearer {squat['access_token']}"}
    r = client.post("/auth/google", json={"credential": tok()})
    assert r.json()["password_reset"] is True
    assert client.get("/auth/me", headers=sh).status_code == 401
    assert client.post("/auth/login", json={"email": "sara@gmail.com", "password": "squatter123"}).status_code == 401
    again = client.post("/auth/google", json={"credential": tok()}).json()
    assert again["password_reset"] is False   # verified now: nothing is reset a second time


@pytest.mark.parametrize("bad", [
    {"aud": "someone-else"}, {"iss": "https://evil.example"}, {"email_verified": False},
    {"exp": int(time.time()) - 3600}, {"email": None},
])
def test_rejects_bad_tokens(client, bad):
    assert client.post("/auth/google", json={"credential": tok(**bad)}).status_code == 401


def test_rejects_token_signed_by_another_key(client):
    assert client.post("/auth/google", json={"credential": tok(key=OTHER)}).status_code == 401


def test_hidden_when_not_configured(client):
    app.dependency_overrides[get_settings] = lambda: Settings(google_client_id="")
    assert client.get("/auth/google/config").json() == {"client_id": None}
    assert client.post("/auth/google", json={"credential": tok()}).status_code == 404
