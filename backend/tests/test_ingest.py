"""Email ingestion end to end: accounts, counterparties, own-transfer pairing, reversals, safety."""
import pytest
from sqlalchemy import func, select

from app.models import AccountKind, Counterparty, Intent, PotKind, ReviewItem, ReviewReason, Transaction, TxnStatus
from app.services import counterparties, ledger
from app.services.ingest import Outcome, ingest_email
from tests.alerts import load
from tests.conftest import make_user


@pytest.fixture()
def me(db):
    u = make_user(db, "me@example.com")
    u.full_name = "Test User"
    db.commit()
    accts = {
        "meezan": ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 5_000_000, identifier="1111",
                                        institution="meezan"),
        "nayapay": ledger.create_account(db, u.id, "NayaPay", AccountKind.wallet, 1_000_000, identifier="7777",
                                         institution="nayapay"),
        "askari": ledger.create_account(db, u.id, "Askari", AccountKind.bank, 500_000, identifier="6666",
                                        institution="askari"),
    }
    return u, accts


def ing(db, user, name, **replace):
    sender, subject, body = load(name)
    for k, v in replace.items():
        body = body.replace(k, v)
        subject = subject.replace(k, v)
    return ingest_email(db, user, sender, subject, body)


def pending_total(db, uid):
    return ledger.balances(db, uid).pots[ledger.system_pot(db, uid, PotKind.pending).id]


def test_meezan_to_nayapay_is_paired_as_own_transfer(db, me):
    u, a = me
    r1 = ing(db, u, "meezan_debit")
    r2 = ing(db, u, "nayapay_received_from_meezan_self")
    assert r1.outcome == r2.outcome == Outcome.posted
    assert r2.paired_with == r1.transaction_id
    for tid in (r1.transaction_id, r2.transaction_id):
        t = db.get(Transaction, tid)
        assert t.intent == Intent.own_transfer and t.status == TxnStatus.assigned
    assert pending_total(db, u.id) == 0
    b = ledger.balances(db, u.id)
    assert b.accounts[a["meezan"].id] == 5_000_000 - 358_400
    assert b.accounts[a["nayapay"].id] == 1_000_000 + 358_400
    assert b.total_accounts == b.total_pots


def test_askari_to_nayapay_pairs_too(db, me):
    u, _ = me
    r1 = ing(db, u, "askari_raast_to_nayapay_self")
    r2 = ing(db, u, "nayapay_received_from_meezan_self", **{
        "Rs. 3,584": "Rs. 500", "11 Nov 2026, 06:09 PM": "07 Nov 2026, 10:42 PM", "Meezan Bank": "Askari Bank",
        "Meezan-1111": "Askari-6666", "●●●●1111": "●●●●6666", "AMEZNPKKA00300000000000000000000001": "X1"})
    assert r2.paired_with == r1.transaction_id
    assert pending_total(db, u.id) == 0


def test_payment_to_a_friend_is_not_paired(db, me):
    u, _ = me
    ing(db, u, "nayapay_sent")
    r = ing(db, u, "meezan_credit", **{"35,000.00": "3,000.00", "15:19": "10:15", "21-Oct-2026": "12-Nov-2026"})
    assert r.paired_with is None
    assert db.get(Transaction, r.transaction_id).status == TxnStatus.pending


def test_reversal_cancels_original(db, me):
    u, a = me
    r1 = ing(db, u, "nayapay_sent_then_reversed_1")
    r2 = ing(db, u, "nayapay_sent_then_reversed_2")
    assert r2.paired_with == r1.transaction_id
    assert {db.get(Transaction, t).intent for t in (r1.transaction_id, r2.transaction_id)} == {Intent.reversal}
    assert ledger.balances(db, u.id).accounts[a["nayapay"].id] == 1_000_000
    assert pending_total(db, u.id) == 0


def test_reversal_after_assignment_returns_money_to_same_pot(db, me):
    u, _ = me
    friends = ledger.create_pot(db, u.id, "Friends")
    unalloc = ledger.system_pot(db, u.id, PotKind.unallocated)
    ledger.reallocate(db, u.id, unalloc.id, friends.id, 200_000)
    r1 = ing(db, u, "nayapay_sent_then_reversed_1")
    ledger.assign_transaction(db, u.id, r1.transaction_id, Intent.purchase, friends.id)
    ing(db, u, "nayapay_sent_then_reversed_2")
    assert ledger.balances(db, u.id).pots[friends.id] == 200_000


def test_same_email_twice_is_a_duplicate(db, me):
    u, _ = me
    assert ing(db, u, "nayapay_sent").outcome == Outcome.posted
    assert ing(db, u, "nayapay_sent").outcome == Outcome.duplicate
    assert db.scalar(select(func.count()).select_from(Transaction)) == 1


def test_meezan_same_minute_duplicate_is_flagged_for_review(db, me):
    u, _ = me
    ing(db, u, "meezan_debit_short")
    assert ing(db, u, "meezan_debit_short").outcome == Outcome.duplicate
    items = list(db.scalars(select(ReviewItem)))
    assert [i.reason for i in items] == [ReviewReason.possible_duplicate]


def test_otp_and_password_emails_are_discarded_without_trace(db, me):
    u, _ = me
    for name in ("nayapay_otp", "askari_account_opening_credentials"):
        assert ing(db, u, name).outcome == Outcome.discarded
    assert db.scalar(select(func.count()).select_from(ReviewItem)) == 0
    assert db.scalar(select(func.count()).select_from(Transaction)) == 0


@pytest.mark.parametrize("name", ["meezan_login", "askari_login", "nayapay_card_authorization",
                                  "nayapay_insufficient_funds"])
def test_non_money_emails_are_ignored(db, me, name):
    u, _ = me
    assert ing(db, u, name).outcome == Outcome.ignored
    assert db.scalar(select(func.count()).select_from(Transaction)) == 0


def test_unsupported_sender(db, me):
    u, _ = me
    assert ingest_email(db, u, "deals@shop.pk", "Sale", "Rs. 500 off").outcome == Outcome.unsupported


def test_counterparty_persists_and_labels_stick(db, me):
    u, _ = me
    r1 = ing(db, u, "nayapay_sent")
    cp_id = db.get(Transaction, r1.transaction_id).counterparty_id
    counterparties.update(db, u.id, cp_id, display_name="Bilal (roommate)", notes="splits groceries")
    r2 = ing(db, u, "nayapay_sent", **{"aaaa0000000000000000001": "aaaa0000000000000000099",
                                       "12 Nov 2026, 10:10 AM": "13 Nov 2026, 09:00 AM"})
    assert db.get(Transaction, r2.transaction_id).counterparty_id == cp_id
    cp = db.get(Counterparty, cp_id)
    assert (cp.display_name, cp.institution, cp.account_last_digits) == ("Bilal (roommate)", "sadapay", "2222")


def test_same_name_different_account_is_a_different_person(db, me):
    u, _ = me
    r1 = ing(db, u, "nayapay_sent")
    r2 = ing(db, u, "nayapay_sent", **{"●●●●2222": "●●●●8888", "aaaa0000000000000000001": "zz1"})
    c1, c2 = (db.get(Transaction, r.transaction_id).counterparty_id for r in (r1, r2))
    assert c1 != c2
    merged = counterparties.merge(db, u.id, c1, c2)
    r3 = ing(db, u, "nayapay_sent", **{"●●●●2222": "●●●●8888", "aaaa0000000000000000001": "zz2",
                                       "10:10 AM": "11:10 AM"})
    assert db.get(Transaction, r3.transaction_id).counterparty_id == merged.id


def test_merchant_spend_keeps_category_and_fee(db, me):
    u, _ = me
    r = ing(db, u, "nayapay_card_online_fx")
    t = db.get(Transaction, r.transaction_id)
    assert (t.amount, t.fee, t.category) == (525_288, 35_288, "Digital Goods - Large Digital Goods Merchant")
    assert db.get(Counterparty, t.counterparty_id).kind.value == "merchant"


def test_unknown_account_goes_to_review(db):
    u = make_user(db, "new@example.com")
    r = ing(db, u, "nayapay_sent")
    assert r.outcome == Outcome.review
    assert db.scalar(select(ReviewItem)).reason == ReviewReason.unmatched_account


def test_single_account_learns_its_digits(db):
    u = make_user(db, "solo@example.com")
    acct = ledger.create_account(db, u.id, "My Meezan", AccountKind.bank, 0, institution="meezan")
    assert ing(db, u, "meezan_debit").outcome == Outcome.posted
    assert db.get(type(acct), acct.id).identifier == "1111"


def test_broken_known_format_goes_to_review(db, me):
    u, _ = me
    r = ingest_email(db, u, "service@nayapay.com", "You sent Rs. 5", "| Total Amount | Rs. 5 |")
    assert r.outcome == Outcome.review
