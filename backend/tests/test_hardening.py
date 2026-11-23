"""Edge cases found in the November audit (docs/06-implementation/Audit-Findings.md), one test each."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import AlertLog, Person
from app.services import mailbox
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_mailbox import SETTINGS, bank_mail, fresh, fwd, me  # noqa: F401

NOW = datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def tx(client, h, account_id, **kw):
    body = {"account_id": account_id, "amount": "50", "direction": "debit", "occurred_at": NOW, "counterparty": "Tea"}
    body.update(kw)
    return client.post("/transactions", json=body, headers=h)


# AF-02
def test_two_identical_cash_entries_are_two_entries_but_a_retry_is_not(client):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    r1, r2 = tx(client, h, a["id"]), tx(client, h, a["id"])
    assert r1.json()["transaction"]["id"] != r2.json()["transaction"]["id"] and not r2.json()["duplicate"]
    r3, r4 = tx(client, h, a["id"], operation_id="op-1"), tx(client, h, a["id"], operation_id="op-1")
    assert r4.json()["duplicate"] and r3.json()["transaction"]["id"] == r4.json()["transaction"]["id"]


# AF-03
def test_dates_far_in_the_past_or_future_are_refused(client):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    for when in ["2031-01-01T10:00:00", "1990-01-01T10:00:00"]:
        assert tx(client, h, a["id"], occurred_at=when).status_code == 422
    loan = {"direction": "lent", "person": "Ali", "amount": "100"}
    assert client.post("/loans", json={**loan, "started_at": "1999-01-01T00:00:00"}, headers=h).status_code == 422
    assert client.post("/loans", json={**loan, "started_at": "2026-11-10T00:00:00",
                                       "due_at": "2026-01-01T00:00:00"}, headers=h).status_code == 422


# AF-04
def test_blank_names_are_refused(client):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    assert client.post("/accounts", json={"name": "   ", "kind": "bank"}, headers=h).status_code == 422
    assert client.post("/pots", json={"name": "  ", "account_id": a["id"]}, headers=h).status_code == 422
    r = client.post("/pots", json={"name": "  Food  ", "account_id": a["id"]}, headers=h)
    assert r.status_code == 201 and r.json()["name"] == "Food"


# AF-05
def test_typed_in_transfer_cannot_take_an_account_below_zero(client):
    h = signup(client)
    a, n, *_ = setup_workspace(client, h)   # NayaPay holds 5,000.50
    r = client.post("/transfers", json={"from_account": n["id"], "to_account": a["id"], "amount": "999999"}, headers=h)
    assert r.status_code == 400 and "only has PKR 5,000" in r.text
    ok = client.post("/transfers", json={"from_account": n["id"], "to_account": a["id"], "amount": "5000.50"}, headers=h)
    assert ok.status_code == 201


# AF-06
def test_sorting_into_a_pot_that_does_not_exist_is_a_404_not_a_crash(client):
    h = signup(client)
    a, _, _, everyday = setup_workspace(client, h)
    t = tx(client, h, a["id"]).json()["transaction"]["id"]
    client.post(f"/transactions/{t}/assign", json={"intent": "purchase", "pot_id": everyday["id"]}, headers=h)
    r = client.post(f"/transactions/{t}/reassign", json={"intent": "purchase", "pot_id": 99999}, headers=h)
    assert r.status_code == 404


# AF-07
def test_account_can_be_renamed_fixed_and_archived_only_when_empty(client):
    h = signup(client)
    a, n, *_ = setup_workspace(client, h)
    r = client.patch(f"/accounts/{n['id']}", json={"name": "NayaPay wallet", "identifier": "4321"}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "NayaPay wallet" and r.json()["identifier"] == "4321"
    assert client.patch(f"/accounts/{n['id']}", json={"archived": True}, headers=h).status_code == 400  # holds money
    client.post("/transfers", json={"from_account": n["id"], "to_account": a["id"], "amount": "5000.50"}, headers=h)
    assert client.patch(f"/accounts/{n['id']}", json={"archived": True}, headers=h).json()["archived"] is True
    # Meezan still has the pots kept in it
    assert client.patch(f"/accounts/{a['id']}", json={"archived": True}, headers=h).status_code == 400


# AF-08
def test_pair_links_expire_after_a_week(client, engine):
    from sqlalchemy.orm import sessionmaker
    ha, hb = signup(client, "a@example.com"), signup(client, "b@example.com")
    pid = client.post("/loans", json={"direction": "lent", "person": "Bilal", "amount": "300"}, headers=ha).json()["person_id"]
    tok = client.post(f"/people/{pid}/invite", headers=ha).json()["token"]
    s = sessionmaker(bind=engine)()
    p = s.scalar(select(Person).where(Person.pair_token == tok))
    p.pair_token_at = datetime.now(timezone.utc) - timedelta(days=8)
    s.commit()
    s.close()
    assert client.post(f"/pair/{tok}", json={}, headers=hb).status_code == 400
    fresh = client.post(f"/people/{pid}/invite", headers=ha).json()["token"]
    assert fresh != tok and client.post(f"/pair/{fresh}", json={}, headers=hb).status_code == 200


# AF-09
def test_password_reset_by_emailed_code_signs_out_other_devices(client, monkeypatch):
    from app.services import mailer
    sent = {}
    monkeypatch.setattr(mailer, "send", lambda s, to, subj, text: sent.update(to=to, code=text.split()[6].rstrip(".")))
    from app.services import resets
    monkeypatch.setattr(resets.mailer, "send", mailer.send)
    from app.config import Settings, get_settings
    from app.main import app
    app.dependency_overrides[get_settings] = lambda: Settings(imap_password="x", secret_key="k" * 32)
    old = signup(client, "me@example.com")
    assert client.post("/auth/reset/request", json={"email": "nobody@example.com"}).status_code == 202
    assert "to" not in sent  # nothing sent, same answer
    assert client.post("/auth/reset/request", json={"email": "me@example.com"}).status_code == 202
    code = sent["code"]
    assert len(code) == 6 and code.isdigit()
    bad = "000000" if code != "000000" else "111111"
    body = {"email": "me@example.com", "password": "brandnewpass1"}
    assert client.post("/auth/reset/confirm", json={**body, "code": bad}).status_code == 400
    r = client.post("/auth/reset/confirm", json={**body, "code": code})
    assert r.status_code == 200
    assert client.get("/auth/me", headers=old).status_code == 401   # the old session is gone
    assert client.post("/auth/reset/confirm", json={**body, "code": code}).status_code == 400  # one use
    assert client.post("/auth/login", json=body).status_code == 200


def test_reset_code_locks_after_five_wrong_tries(client, monkeypatch):
    from app.services import resets
    sent = {}
    monkeypatch.setattr(resets.mailer, "send", lambda s, to, subj, text: sent.update(code=text.split()[6].rstrip(".")))
    from app.config import Settings, get_settings
    from app.main import app
    app.dependency_overrides[get_settings] = lambda: Settings(imap_password="x", secret_key="k" * 32)
    signup(client, "me@example.com")
    client.post("/auth/reset/request", json={"email": "me@example.com"})
    body = {"email": "me@example.com", "password": "brandnewpass1"}
    wrong = "000000" if sent["code"] != "000000" else "111111"
    for _ in range(5):
        client.post("/auth/reset/confirm", json={**body, "code": wrong})
    assert client.post("/auth/reset/confirm", json={**body, "code": sent["code"]}).status_code == 400


# AF-01
def test_every_email_that_reaches_a_user_is_logged_without_content(db, fwd):
    mailbox.handle(db, bank_mail(fwd.token), SETTINGS)
    mailbox.handle(db, bank_mail(fwd.token, dkim_domain="evil.com"), SETTINGS)
    rows = list(db.scalars(select(AlertLog).where(AlertLog.user_id == fwd.user_id).order_by(AlertLog.id)))
    assert [r.outcome for r in rows] == ["posted", "rejected_unverified"]
    assert rows[0].transaction_id is not None and rows[0].sender.endswith("meezanbank.com")


# REQ-ING-15
def test_an_alert_that_fails_keeps_a_readable_copy_unless_it_looks_secret(db, fwd, monkeypatch):
    from app.models import ReviewItem
    from app.services import ingest
    monkeypatch.setattr(ingest, "ingest_email", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    mailbox.handle(db, bank_mail(fwd.token), SETTINGS)
    item = db.scalars(select(ReviewItem)).one()
    assert item.raw_text.startswith("From: ") and "<" not in item.raw_text and "PKR" in item.raw_text
    mailbox.handle(db, bank_mail(fwd.token, "meezan_otp"), SETTINGS)
    secret = db.scalars(select(ReviewItem).order_by(ReviewItem.id.desc())).first()
    assert secret.id != item.id and secret.raw_text is None


def test_review_email_endpoint_shows_own_copy_and_forgets_it_on_dismiss(client, engine):
    from sqlalchemy.orm import sessionmaker
    from app.models import ReviewItem, ReviewReason
    h, h2 = signup(client), signup(client, "other@example.com")
    uid = client.get("/auth/me", headers=h).json()["id"]
    s = sessionmaker(bind=engine)()
    s.add(ReviewItem(user_id=uid, reason=ReviewReason.unknown_format, detail="x",
                     raw_text="From: a@b\\nSubject: s\\n\\nPKR 500 sent"))
    s.commit()
    s.close()
    item = client.get("/review", headers=h).json()[0]
    assert item["has_email"] is True
    assert "PKR 500" in client.get(f"/review/{item['id']}/email", headers=h).json()["text"]
    assert client.get(f"/review/{item['id']}/email", headers=h2).status_code == 404
    client.post(f"/review/{item['id']}/resolve", headers=h)
    assert client.get(f"/review/{item['id']}/email", headers=h).status_code == 404
