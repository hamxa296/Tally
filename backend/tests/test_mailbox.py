"""SC-05 shared-inbox ingestion: address tokens, forwarder lock, DKIM, Gmail confirmation, poller."""
from email.message import EmailMessage

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import inbox
from app.config import Settings
from app.models import AccountKind, Forwarding, ForwardingStatus, Transaction
from app.services import ledger, mailbox
from tests.alerts import load
from tests.conftest import make_user

INBOX = "tally.inbox@gmail.com"
SETTINGS = Settings(inbox_address=INBOX, imap_password="x", cron_secret="s" * 32)
SRC = "student.one@gmail.com"


def raw_mail(token, sender, subject, body, *, dkim_domain=None, forwarded_for=SRC, auth_host="mx.google.com",
             extra_auth=None, html=False):
    m = EmailMessage()
    m["Delivered-To"] = f"tally.inbox+{token}@gmail.com" if token else INBOX
    if auth_host:
        dkim = f"dkim=pass header.i=@{dkim_domain} header.s=s1" if dkim_domain else "dkim=none"
        m["Authentication-Results"] = f"{auth_host}; {dkim}; spf=pass smtp.mailfrom={sender}"
    if extra_auth:
        m["Authentication-Results"] = extra_auth  # lower down = added earlier, by someone else
    if forwarded_for:
        m["X-Forwarded-For"] = f"{forwarded_for} tally.inbox+{token}@gmail.com"
        m["X-Forwarded-To"] = f"tally.inbox+{token}@gmail.com"
    m["From"] = f"Bank <{sender}>"
    m["To"] = forwarded_for or "someone@gmail.com"
    m["Subject"] = subject
    if html:
        m.set_content("plain fallback")
        m.add_alternative(f"<html><body>{body}</body></html>", subtype="html")
    else:
        m.set_content(body)
    return m.as_bytes()


def bank_mail(token, name="meezan_debit", **kw):
    sender, subject, body = load(name)
    kw.setdefault("dkim_domain", sender.partition("@")[2])
    return raw_mail(token, sender, subject, body, **kw)


def confirmation(token, source=SRC, code="123456789", dkim_domain="google.com"):
    subject = f"(#{code}) Gmail Forwarding Confirmation - Receive Mail from {source}"
    return raw_mail(token, inbox.GMAIL_CONFIRM_SENDER, subject,
                    f"{source} has requested to automatically forward mail to your email address",
                    dkim_domain=dkim_domain, forwarded_for=None)


@pytest.fixture()
def me(db):
    u = make_user(db)
    ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 5_000_000, identifier="1111", institution="meezan")
    ledger.create_account(db, u.id, "NayaPay", AccountKind.wallet, 1_000_000, identifier="7777", institution="nayapay")
    return u


@pytest.fixture()
def fwd(db, me):
    return mailbox.get_or_create(db, me.id)


def txns(db, uid):
    return db.scalar(select(func.count()).select_from(Transaction).where(Transaction.user_id == uid))


# --- parsing ---------------------------------------------------------------------------------

def test_token_comes_from_our_delivered_to(fwd):
    mail = inbox.parse(bank_mail(fwd.token), INBOX)
    assert mail.token == fwd.token and mail.sender == "no-reply@meezanbank.com"
    assert mail.forwarded_for == SRC and "meezanbank.com" in mail.dkim_domains


def test_token_for_another_inbox_is_ignored(fwd):
    raw = bank_mail(fwd.token).replace(b"tally.inbox+", b"other.inbox+")
    assert inbox.parse(raw, INBOX).token is None


def test_only_the_topmost_google_auth_header_counts(fwd):
    # Attacker adds their own "dkim=pass" header; our Gmail's real verdict on top says none.
    raw = bank_mail(fwd.token, dkim_domain=None,
                    extra_auth="mx.google.com; dkim=pass header.i=@meezanbank.com")
    assert inbox.parse(raw, INBOX).dkim_domains == set()


def test_auth_header_not_from_google_is_ignored(fwd):
    raw = bank_mail(fwd.token, auth_host="evil.example")
    assert inbox.parse(raw, INBOX).dkim_domains == set()


def test_dkim_alignment():
    assert inbox.dkim_aligned("no-reply@meezanbank.com", {"meezanbank.com"})
    assert inbox.dkim_aligned("askari.inet@askaribank.com.pk", {"mail.askaribank.com.pk"})
    assert not inbox.dkim_aligned("no-reply@meezanbank.com", {"evil.com"})
    assert not inbox.dkim_aligned("no-reply@meezanbank.com", {"notmeezanbank.com"})


def test_html_part_is_preferred(fwd):
    sender, subject, body = load("meezan_debit")
    mail = inbox.parse(raw_mail(fwd.token, sender, subject, body, dkim_domain="meezanbank.com", html=True), INBOX)
    assert "<html>" in mail.body


# --- handling --------------------------------------------------------------------------------

def test_alert_is_posted_and_activates_forwarding(db, me, fwd):
    assert mailbox.handle(db, bank_mail(fwd.token), SETTINGS) == "posted"
    assert txns(db, me.id) == 1
    db.refresh(fwd)
    assert fwd.status == ForwardingStatus.active and fwd.last_alert_at is not None


def test_unknown_token_is_dropped(db, me, fwd):
    assert mailbox.handle(db, bank_mail("z" * 26), SETTINGS) == "unknown_token"
    assert mailbox.handle(db, bank_mail(None), SETTINGS) == "unknown_token"
    assert txns(db, me.id) == 0


def test_forged_bank_sender_without_dkim_is_rejected(db, me, fwd):
    assert mailbox.handle(db, bank_mail(fwd.token, dkim_domain="evil.com"), SETTINGS) == "rejected_unverified"
    assert mailbox.handle(db, bank_mail(fwd.token, dkim_domain=None), SETTINGS) == "rejected_unverified"
    assert txns(db, me.id) == 0


def test_dkim_can_be_relaxed_in_settings(db, me, fwd):
    relaxed = Settings(inbox_address=INBOX, require_dkim=False)
    assert mailbox.handle(db, bank_mail(fwd.token, dkim_domain=None), relaxed) == "posted"


def test_non_bank_sender_is_unsupported(db, me, fwd):
    raw = raw_mail(fwd.token, "promo@shop.example", "Sale", "50% off", dkim_domain="shop.example")
    assert mailbox.handle(db, raw, SETTINGS) == "unsupported"


def test_gmail_confirmation_records_code_and_source(db, me, fwd):
    assert mailbox.handle(db, confirmation(fwd.token), SETTINGS) == "confirmation"
    db.refresh(fwd)
    assert fwd.status == ForwardingStatus.awaiting_confirmation
    assert fwd.confirm_code == "123456789" and fwd.source == SRC


def test_fake_confirmation_without_google_dkim_is_rejected(db, me, fwd):
    assert mailbox.handle(db, confirmation(fwd.token, dkim_domain="evil.com"), SETTINGS) == "confirm_unverified"
    db.refresh(fwd)
    assert fwd.source is None and fwd.confirm_code is None


def test_confirmation_signed_by_google_subdomain_is_accepted(db, me, fwd):
    assert mailbox.handle(db, confirmation(fwd.token, dkim_domain="accounts.google.com"), SETTINGS) == "confirmation"


def test_confirmation_code_read_from_body_when_subject_differs(db, me, fwd):
    raw = raw_mail(fwd.token, inbox.GMAIL_CONFIRM_SENDER, "Confirmación de reenvío",
                   f"<p>{SRC} has requested to automatically forward mail to your email address.</p>"
                   "<p>Confirmation code: 987654321</p>", dkim_domain="google.com", forwarded_for=None)
    assert mailbox.handle(db, raw, SETTINGS) == "confirmation"
    assert fwd.confirm_code == "987654321" and fwd.source == SRC


def test_confirmation_with_only_a_link_is_accepted(db, me, fwd):
    link = "https://mail.google.com/mail/vf-%5BANGjdJ9_abc%5D-xyz123"
    raw = raw_mail(fwd.token, inbox.GMAIL_CONFIRM_SENDER,
                   f"Gmail Forwarding Confirmation - Receive Mail from {SRC}",
                   f"<p>{SRC} has requested to automatically forward mail to your email address "
                   f"tally.inbox+{fwd.token}@gmail.com. To allow {SRC} to automatically forward mail to your "
                   f"address, please click the link below to confirm the request:</p><a href=\"{link}\">{link}</a>",
                   dkim_domain="google.com", forwarded_for=None)
    assert mailbox.handle(db, raw, SETTINGS) == "confirmation"
    assert fwd.confirm_url == link and fwd.source == SRC and fwd.confirm_code is None
    assert fwd.status == ForwardingStatus.awaiting_confirmation


def test_confirmation_link_must_be_on_mail_google_com():
    assert inbox.confirmation_url('<a href="https://evil.example/mail/vf-abcdefghijkl">x</a>') is None
    assert inbox.confirmation_url("https://mail.google.com.evil.io/mail/vf-abcdefghijkl") is None


def test_unparseable_confirmation_is_reported(db, me, fwd):
    raw = raw_mail(fwd.token, inbox.GMAIL_CONFIRM_SENDER, "Hello", "nothing here",
                   dkim_domain="google.com", forwarded_for=None)
    assert mailbox.handle(db, raw, SETTINGS) == "confirm_unparsed"


def test_after_confirmation_only_that_gmail_may_forward(db, me, fwd):
    mailbox.handle(db, confirmation(fwd.token), SETTINGS)
    assert mailbox.handle(db, bank_mail(fwd.token, forwarded_for="attacker@gmail.com"), SETTINGS) == "rejected_forwarder"
    assert mailbox.handle(db, bank_mail(fwd.token, forwarded_for=None), SETTINGS) == "rejected_forwarder"
    assert mailbox.handle(db, bank_mail(fwd.token), SETTINGS) == "posted"
    db.refresh(fwd)
    assert fwd.confirm_code is None  # cleared once forwarding is proven to work


def test_otp_forwarded_to_inbox_is_still_discarded(db, me, fwd):
    assert mailbox.handle(db, bank_mail(fwd.token, "meezan_otp"), SETTINGS) == "discarded"
    assert txns(db, me.id) == 0


def test_regenerate_kills_old_address(db, me, fwd):
    old = fwd.token
    mailbox.handle(db, confirmation(old), SETTINGS)
    new = mailbox.regenerate(db, me.id)
    assert new.token != old and new.source is None and new.status == ForwardingStatus.not_set
    assert mailbox.handle(db, bank_mail(old), SETTINGS) == "unknown_token"


def test_tokens_are_unique_and_readable():
    toks = {mailbox.new_token() for _ in range(500)}
    assert len(toks) == 500
    assert all(len(t) == 26 and not set(t) & set("01lo") for t in toks)


def test_deleting_user_removes_forwarding(db, me, fwd):
    ledger.delete_user(db, me.id)
    assert db.get(Forwarding, me.id) is None


# --- poller ----------------------------------------------------------------------------------

class FakeIMAP:
    def __init__(self, messages):
        self.boxes = {"INBOX": dict(enumerate(messages, start=1)), "[Gmail]/Trash": {}}
        self.box, self.deleted, self.logged_in = "INBOX", set(), False

    def login(self, user, pw):
        self.logged_in = True

    def select(self, box):
        self.box = box

    def uid(self, cmd, *args):
        msgs = self.boxes[self.box]
        if cmd == "SEARCH":
            return "OK", [b" ".join(str(u).encode() for u in msgs)]
        if cmd == "FETCH":
            return "OK", [(b"1 (BODY[] {n}", msgs[int(args[0])])]
        if cmd == "MOVE":
            for u in args[0].split(b","):
                self.boxes[args[1]][int(u)] = msgs.pop(int(u))
            return "OK", []
        if cmd == "STORE":
            self.deleted |= {int(u) for u in args[0].split(b",")}
            return "OK", []
        raise AssertionError(cmd)

    def expunge(self):
        for u in self.deleted:
            self.boxes[self.box].pop(u, None)
        self.deleted.clear()

    def logout(self):
        pass


def test_empty_inbox_never_opens_the_database():
    def no_db():
        raise AssertionError("database opened for an empty inbox")
    res = mailbox.poll(SETTINGS, no_db, imap_factory=lambda: FakeIMAP([]))
    assert res.fetched == 0 and not res.db_used


def test_poll_processes_and_permanently_deletes(engine, db, me, fwd):
    imap = FakeIMAP([bank_mail(fwd.token), bank_mail(fwd.token, "meezan_otp"), b"garbage", bank_mail("nobody")])
    res = mailbox.poll(SETTINGS, sessionmaker(bind=engine, expire_on_commit=False), imap_factory=lambda: imap)
    assert res.fetched == 4 and res.outcomes["posted"] == 1 and res.outcomes["discarded"] == 1
    assert res.outcomes["unknown_token"] == 2
    assert imap.boxes["INBOX"] == {} and imap.boxes["[Gmail]/Trash"] == {}
    assert txns(db, me.id) == 1


def test_db_outage_leaves_mail_for_next_run(fwd):
    from sqlalchemy.exc import OperationalError

    class DownSession:
        def add(self, *_):
            pass
        def commit(self):
            raise OperationalError("insert", {}, Exception("down"))
        def scalar(self, *_):
            raise OperationalError("select", {}, Exception("down"))
        def rollback(self):
            pass
        def close(self):
            pass

    imap = FakeIMAP([bank_mail(fwd.token), bank_mail(fwd.token)])
    res = mailbox.poll(SETTINGS, DownSession, imap_factory=lambda: imap)
    assert res.outcomes["db_unavailable"] == 1 and len(imap.boxes["INBOX"]) == 2


def test_overlapping_polls_process_an_email_once(engine, me, fwd):
    raw = bank_mail(fwd.token)
    first = mailbox.poll(SETTINGS, sessionmaker(bind=engine), imap_factory=lambda: FakeIMAP([raw]))
    second = mailbox.poll(SETTINGS, sessionmaker(bind=engine), imap_factory=lambda: FakeIMAP([raw]))
    assert first.fetched == 1 and "already_processed" not in first.outcomes
    assert second.outcomes == {"already_processed": 1}


def test_stale_claim_from_a_failed_run_is_taken_over(engine, db, me, fwd):
    from datetime import datetime, timedelta, timezone
    import hashlib
    from app.models import ProcessedMail
    raw = bank_mail(fwd.token)
    db.add(ProcessedMail(digest=hashlib.sha256(raw).hexdigest(),
                         created_at=datetime.now(timezone.utc) - timedelta(minutes=10)))
    db.commit()
    res = mailbox.poll(SETTINGS, sessionmaker(bind=engine), imap_factory=lambda: FakeIMAP([raw]))
    assert "already_processed" not in res.outcomes and res.fetched == 1


def test_poll_respects_batch_size(engine, me, fwd):
    imap = FakeIMAP([bank_mail("nobody")] * 5)
    small = Settings(inbox_address=INBOX, imap_password="x", poll_batch=2)
    res = mailbox.poll(small, sessionmaker(bind=engine), imap_factory=lambda: imap)
    assert res.fetched == 2 and len(imap.boxes["INBOX"]) == 3


# --- routes ----------------------------------------------------------------------------------

def test_forwarding_routes_and_cron_guard(engine, monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from app.db import get_db
    from app.main import app
    from app.routers import inbox as inbox_routes
    from app.security import login_limiter

    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    login_limiter.reset()
    from app.security import ip_limiter
    ip_limiter.reset()
    called = []
    monkeypatch.setattr(inbox_routes.mailbox, "poll",
                        lambda s, f: called.append(1) or mailbox.PollResult())
    try:
        with TestClient(app) as c:
            tok = c.post("/auth/register", json={"email": "f@example.com", "password": "password123"})
            h = {"Authorization": f"Bearer {tok.json()['access_token']}"}
            a = c.get("/settings/forwarding", headers=h).json()
            assert a["address"].startswith("tally.inbox+") and a["status"] == "not_set"
            assert c.get("/settings/forwarding", headers=h).json()["address"] == a["address"]
            b = c.post("/settings/forwarding/regenerate", headers=h).json()
            assert b["address"] != a["address"]
            assert c.get("/settings/forwarding").status_code == 401

            assert c.post("/internal/poll-inbox").status_code == 404
            assert c.post("/internal/poll-inbox", headers={"X-Cron-Secret": "wrong"}).status_code == 404
            assert not called
            r = c.post("/internal/poll-inbox", headers={"X-Cron-Secret": SETTINGS.cron_secret})
            assert r.status_code == 200 and called
    finally:
        app.dependency_overrides.clear()


def test_alert_that_fails_to_process_lands_in_review_not_lost(db, me, fwd, monkeypatch):
    """An unexpected error must not make an alert vanish: the user is told to add it by hand."""
    from app.models import ReviewItem
    from app.services import ingest

    def boom(*a, **k):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(ingest, "ingest_email", boom)
    assert mailbox.handle(db, bank_mail(fwd.token, "meezan_otp"), SETTINGS) == "review"
    item = db.query(ReviewItem).one()
    assert "couldn't be added" in item.detail and item.raw_text is None
