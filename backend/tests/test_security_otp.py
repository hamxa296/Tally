"""OTP / secret protection tests.

The core guarantee: a one-time code, password or PIN that reaches Tally is never stored,
logged or returned. We test it with a canary (a unique fake code) that is pushed through every
entry point, in many disguises, and then search EVERY text column of EVERY table and all
captured logs for it.
"""
import logging
import random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import String, select, text

from app.db import Base
from app.models import AccountKind, ReviewItem, Transaction
from app.parsers import ParsedAlert, parse_alert
from app.sensitive import SensitiveDataBlocked, canonical, looks_sensitive, redact
from app.services import ledger
from app.services.ingest import Outcome, ingest_email
from tests.alerts import FIXTURES, load
from tests.conftest import make_user

BANK_SENDERS = ["service@nayapay.com", "no-reply@meezanbank.com", "askari.inet@askaribank.com.pk",
                "alerts@hbl.com", "noreply@jazzcash.com.pk", "unknown@example.com"]

# Realistic OTP / credential emails in many styles. {code} is replaced by a canary.
OTP_TEMPLATES = [
    "Hi! Please enter the following One Time PIN in the NayaPay app to proceed: {code} This OTP is valid for 5 minutes.",
    "Your OTP for Meezan Mobile Banking is {code}. Do not share it with anyone.",
    "Dear Customer, {code} is your one-time password for Raast transfer of PKR 5,000.00.",
    "Your verification code is {code}",
    "Use code {code} to sign in. If this wasn't you, ignore this email.",
    "Login code: {code}",
    "Security code {code} - expires in 10 minutes",
    "Your MPIN has been reset. New MPIN: {code}",
    "IBAN: PK00ASCM0000000000006666 Username: someone Password: {code}",
    "Your 2FA code is {code}",
    "آپ کا او ٹی پی {code} ہے۔ کسی کو مت بتائیں",
    "<table><tr><td>One&nbsp;Time&nbsp;Password</td><td>{code}</td></tr></table>",
    "<b>O</b><b>T</b><b>P</b>: <span>{code}</span>",
    "O​T​P: {code}",                        # zero-width spaces
    "ＯＴＰ　{code}",                                   # fullwidth characters
    "0TP: {code}",                                    # zero instead of O
    "o.t.p {code}",
    "Your pass code is {code}",
    "Authentication code: {code}",
    "CVV: {code}",
    "Your PIN is {code}",
    "&#79;&#84;&#80; {code}",                         # HTML numeric entities
    "&amp;#79;&amp;#84;&amp;#80; is {code}",          # double-encoded
]


def canary() -> str:
    return str(random.randint(100000, 999999))


def all_text_in_db(db) -> str:
    """Every string value in every table, concatenated."""
    chunks = []
    for table in Base.metadata.sorted_tables:
        cols = [c.name for c in table.columns if isinstance(c.type, String)]
        if not cols:
            continue
        for row in db.execute(text(f"SELECT {', '.join(cols)} FROM {table.name}")):
            chunks.extend(str(v) for v in row if v is not None)
    return "\n".join(chunks)


@pytest.fixture()
def me(db):
    u = make_user(db, "me@example.com")
    u.full_name = "Test User"
    db.commit()
    for inst, digits in (("nayapay", "7777"), ("meezan", "1111"), ("askari", "6666")):
        ledger.create_account(db, u.id, inst.title(), AccountKind.bank, 100_000, identifier=digits, institution=inst)
    return u


# ---------------------------------------------------------------- detection
@pytest.mark.parametrize("template", OTP_TEMPLATES)
def test_every_otp_style_is_detected(template):
    assert looks_sensitive(template.format(code=canary()))


@pytest.mark.parametrize("name", sorted(p.stem for p in FIXTURES.glob("*.txt")
                                        if not any(k in p.stem for k in ("otp", "credentials"))))
def test_real_alerts_are_not_false_positives(name):
    """Legit alerts (redacted from real emails) must still get through."""
    sender, subject, body = load(name)
    assert not looks_sensitive(subject, body), name


@pytest.mark.parametrize("subject_only", ["Your OTP to login without password", "OTP", "Verification code"])
def test_subject_alone_is_enough(subject_only):
    assert not isinstance(parse_alert("service@nayapay.com", subject_only, "Hello"), ParsedAlert)


# ---------------------------------------------------------------- canary: nothing stored anywhere
@pytest.mark.parametrize("template", OTP_TEMPLATES)
@pytest.mark.parametrize("sender", BANK_SENDERS)
def test_canary_never_stored(db, me, template, sender, caplog):
    code = canary()
    caplog.set_level(logging.DEBUG)
    r = ingest_email(db, me, sender, "Alert", template.format(code=code))
    assert r.outcome in (Outcome.discarded, Outcome.unsupported)
    assert code not in all_text_in_db(db)
    assert code not in caplog.text
    assert code not in (r.detail or "")


def test_otp_hidden_inside_a_real_transaction_email_is_discarded(db, me):
    """A transaction email that ALSO carries a code: fail closed, drop the whole email."""
    code = canary()
    sender, subject, body = load("nayapay_sent")
    r = ingest_email(db, me, sender, subject, body.replace("| Channel | Raast |", f"| Your OTP | {code} |"))
    assert r.outcome == Outcome.discarded
    assert db.scalar(select(Transaction)) is None
    assert code not in all_text_in_db(db)


@pytest.mark.parametrize("field", [
    "PAN auto entry via ICC read from contactless Interface and PIN 4821",   # digits: a PIN value
    "contactless and PIN. Your OTP is below",                              # another secret word
    "Use this one time password to sign in",
    "Credential on File (VISA) 4821",                                       # digits next to it
    "Credentials on file. Your OTP is below",
])
def test_entry_mode_field_cannot_hide_a_secret(field):
    """The 'Type of Transaction' field is ignored only when it is a plain description."""
    sender, subject, body = load("nayapay_card_pos_pin")
    body = body.replace("PAN auto entry via ICC read from contactless Interface and PIN", field)
    assert looks_sensitive(subject, body), field


def test_discards_are_counted_but_content_is_not(db, me):
    for _ in range(3):
        ingest_email(db, me, "service@nayapay.com", "Your OTP", f"OTP {canary()}")
    db.refresh(me)
    assert me.security_discards == 3


# ---------------------------------------------------------------- fuzzing
_noise = st.sampled_from(["", " ", "​", "‌", "﻿", "&nbsp;", "<i></i>", "­"])


@settings(max_examples=300, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(keyword=st.sampled_from(["OTP", "One Time PIN", "one-time password", "verification code", "passcode",
                                "Password", "MPIN", "security code"]),
       noise=st.lists(_noise, min_size=0, max_size=6),
       upper=st.booleans(),
       code=st.integers(min_value=1000, max_value=99999999))
def test_fuzzed_disguises_are_detected(keyword, noise, upper, code):
    """Randomly sprinkle invisible characters, entities and tags between letters and change case."""
    chars = list(keyword.upper() if upper else keyword)
    for i, n in enumerate(noise):
        if chars:
            chars.insert(min(len(chars), (i * 3) % (len(chars) + 1)), n)
    payload = f"Dear user, your {''.join(chars)} is {code}."
    assert looks_sensitive(payload), payload


@settings(max_examples=200)
@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=300))
def test_detector_never_crashes(s):
    looks_sensitive(s)
    redact(s)
    canonical(s)


# ---------------------------------------------------------------- storage guard (layer 2)
def test_db_refuses_secret_even_if_ingestion_is_bypassed(db, me):
    db.add(ReviewItem(user_id=me.id, reason="unknown_format", raw_text="Your OTP is 482913"))
    with pytest.raises(SensitiveDataBlocked):
        db.flush()
    db.rollback()
    assert db.scalar(select(ReviewItem)) is None


def test_db_guard_on_counterparty_rename(db, me):
    from app.models import Counterparty
    cp = Counterparty(user_id=me.id, display_name="Bilal")
    db.add(cp)
    db.commit()
    cp.display_name = "my otp 123456"
    with pytest.raises(SensitiveDataBlocked):
        db.flush()
    db.rollback()


# ---------------------------------------------------------------- redaction & logs (layer 3)
def test_review_items_are_redacted(db, me):
    r = ingest_email(db, me, "service@nayapay.com", "You sent Rs. 5",
                     "| Total Amount | Rs. 5 | call 03001234567 IBAN PK12NAYA0000001234567890 id 6af54a3e6b88b62ba4af295b")
    assert r.outcome == Outcome.review
    raw = db.scalar(select(ReviewItem)).raw_text
    assert "03001234567" not in raw and "PK12NAYA" not in raw and "6af54a3e6b88b62ba4af295b" not in raw


def test_log_scrubber_withholds_secret_lines(caplog):
    from app.logging_filter import ScrubSecrets
    logger = logging.getLogger("tally.test")
    logger.addFilter(ScrubSecrets())
    code = canary()
    with caplog.at_level(logging.INFO, logger="tally.test"):
        logger.info("received body: Your OTP is %s", code)
        logger.info("phone %s", "03001234567")
    assert code not in caplog.text and "03001234567" not in caplog.text
    assert "withheld" in caplog.text
