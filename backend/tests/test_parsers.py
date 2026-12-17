"""Parsers against redacted real alert emails (DOC-01 Meezan, DOC-02 NayaPay, DOC-03 Askari)."""
from datetime import datetime

import pytest

from app.models import CounterpartyKind, Direction
from app.parsers import Ignored, ParsedAlert, Sensitive, parse_alert
from app.parsers.base import PKT, html_to_text
from tests.alerts import load


def parse(name):
    return parse_alert(*load(name))


def t(y, mo, d, h, mi, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=PKT)


# ---------------------------------------------------------------- Meezan
def test_meezan_debit():
    a = parse("meezan_debit")
    assert isinstance(a, ParsedAlert)
    assert (a.institution, a.kind, a.direction, a.amount, a.fee) == ("meezan", "sent", Direction.debit, 358_400, 0)
    assert a.account_last_digits == "1111"
    assert a.counterparty.name == "T.USER"
    assert a.occurred_at == t(2026, 11, 11, 18, 9)


def test_meezan_debit_without_subject_includes_fee():
    a = parse("meezan_debit_nosubject_fee")
    assert a.amount == 307_300 and a.fee == 300  # 3,070 sent + Rs 3 fee
    assert a.counterparty.name == "TEST USER" and a.counterparty.institution == "Askari Bank"


def test_meezan_credit_sender_is_in_beneficiary_field():
    a = parse("meezan_credit")
    assert a.direction == Direction.credit and a.amount == 3_500_000
    assert a.counterparty.name == "A.KHAN" and a.counterparty.institution == "Askari Bank"


def test_meezan_short_debit_has_no_counterparty():
    a = parse("meezan_debit_short")
    assert a.amount == 130_000 and a.counterparty is None and a.occurred_at == t(2026, 10, 21, 18, 18)


def test_meezan_login_ignored():
    assert isinstance(parse("meezan_login"), Ignored)


# ---------------------------------------------------------------- NayaPay
def test_nayapay_sent_captures_recipient():
    a = parse("nayapay_sent")
    assert (a.kind, a.direction, a.amount) == ("sent", Direction.debit, 300_000)
    assert (a.counterparty.name, a.counterparty.institution, a.counterparty.last_digits) == (
        "Bilal Ahmed", "SadaPay", "2222")
    assert a.reference == "aaaa0000000000000000001"
    assert a.occurred_at == t(2026, 11, 12, 10, 10)


def test_nayapay_received_captures_sender():
    a = parse("nayapay_received_from_meezan_self")
    assert (a.kind, a.direction, a.amount) == ("received", Direction.credit, 358_400)
    assert (a.counterparty.name, a.counterparty.institution, a.counterparty.last_digits) == (
        "Test User", "Meezan Bank", "1111")


def test_nayapay_to_nayapay_received_names_the_sender():
    """Regression: wallet-to-wallet emails have no Source Acc. Title; this showed as 'Unknown'."""
    a = parse("nayapay_p2p_received")
    assert (a.kind, a.direction, a.amount, a.fee) == ("received", Direction.credit, 50_000, 0)
    assert (a.counterparty.name, a.counterparty.institution) == ("Test Friend", "NayaPay")
    assert a.occurred_at == t(2026, 11, 26, 12, 59)
    assert "testfriend123" not in repr(a)


def test_nayapay_to_nayapay_sent_is_parsed():
    """Regression: wallet-to-wallet sends had no Destination Acc. Title and failed as 'unknown type'."""
    a = parse("nayapay_p2p_sent")
    assert (a.kind, a.direction, a.amount, a.fee) == ("sent", Direction.debit, 160_000, 0)
    assert (a.counterparty.name, a.counterparty.institution) == ("Test Friend", "NayaPay")


def test_nayapay_transfer_falls_back_to_subject_name():
    sender, subject, body = load("nayapay_p2p_received")
    body = body.replace("testfriend123@nayapay", "")  # card layout changed: name only in the subject
    a = parse_alert(sender, "You got Rs. 500 from Ali Khan 🎉", body)
    assert a.counterparty.name in ("Test Friend", "Ali Khan")
    a = parse_alert(sender, "You got Rs. 500 from Ali Khan 🎉", body.replace("Test Friend", ""))
    assert a.counterparty.name == "Ali Khan"


def test_nayapay_card_spend_has_merchant_category_and_card():
    a = parse("nayapay_card_pos")
    assert (a.kind, a.amount, a.card_last_digits) == ("card", 20_000, "4444")
    assert a.counterparty.kind == CounterpartyKind.merchant
    assert a.counterparty.name == "GHULAM ISHAQ KHAN IN SWABI PK"
    assert a.category.startswith("Colleges")


def test_nayapay_tap_and_pin_card_spend_is_parsed():
    """Regression: 'contactless Interface and PIN' names an entry method, not a PIN; it was discarded."""
    a = parse("nayapay_card_pos_pin")
    assert (a.kind, a.amount, a.card_last_digits) == ("card", 333_100, "4444")
    assert a.counterparty.name == "TEST FOODS ISLAMABAD PK" and a.category == "Fast Food Restaurants"


def test_nayapay_fx_fees_are_separated():
    a = parse("nayapay_card_online_fx")
    assert a.amount == 525_288 and a.fee == 35_288  # 5,252.88 total, 4,900 principal


def test_nayapay_saved_card_usd_payment_is_parsed():
    """Regression: 'Credential on File (VISA)' (a card saved with the merchant) was discarded as a
    credential, and the USD 'Transaction Amount' was taken as the PKR principal."""
    a = parse("nayapay_card_online_usd")
    assert (a.kind, a.amount, a.card_last_digits) == ("card", 358_388, "5555")
    assert a.fee == 27_087  # 3,583.88 total, 3,313.01 in PKR before fees
    assert a.counterparty.name == "EXAMPLE SUBSCRIPTION +4700000000 NO"


def test_nayapay_retail_qr():
    a = parse("nayapay_retail_qr")
    assert (a.kind, a.amount, a.counterparty.name, a.category) == (
        "retail", 15_000, "CAMPUS GENERAL STORE", "Grocery Stores and Supermarkets")


def test_nayapay_atm_fee():
    a = parse("nayapay_atm")
    assert (a.kind, a.amount, a.fee) == ("atm", 53_500, 3_500)
    assert a.counterparty.kind == CounterpartyKind.service


def test_nayapay_topup_does_not_keep_phone_number():
    a = parse("nayapay_topup")
    assert a.kind == "topup" and a.counterparty.name == "Zong top-up"
    assert "0300" not in repr(a)


def test_nayapay_reversal_links_to_original():
    a = parse("nayapay_sent_then_reversed_2")
    assert (a.kind, a.direction, a.amount) == ("reversal", Direction.credit, 100_000)
    assert a.related_reference == "aaaa0000000000000000006"
    assert a.reference == "M0000000007"


def test_nayapay_refund_uses_refund_time():
    a = parse("nayapay_refund")
    assert (a.kind, a.direction, a.amount) == ("refund", Direction.credit, 1_000)
    assert a.counterparty.name == "MCDONALDS RESTAURANT"


@pytest.mark.parametrize("name", ["nayapay_card_authorization", "nayapay_insufficient_funds", "askari_login"])
def test_non_money_emails_ignored(name):
    assert isinstance(parse(name), Ignored)


@pytest.mark.parametrize("name", ["nayapay_otp", "meezan_otp", "askari_account_opening_credentials"])
def test_secrets_are_flagged_sensitive(name):
    assert isinstance(parse(name), Sensitive)


def test_normal_nayapay_footer_is_not_treated_as_sensitive():
    assert isinstance(parse("nayapay_sent"), ParsedAlert)


# ---------------------------------------------------------------- Askari
def test_askari_raast_transfer():
    a = parse("askari_raast_to_nayapay_self")
    assert (a.institution, a.direction, a.amount) == ("askari", Direction.debit, 50_000)
    assert a.account_last_digits == "6666"
    assert (a.counterparty.name, a.counterparty.institution, a.counterparty.last_digits) == (
        "TEST USER", "NAYAPAY", "7777")
    assert a.reference == "000000000001"
    assert a.occurred_at == t(2026, 11, 7, 22, 42, 8)


def test_askari_internal_transfer():
    # Askari-to-Askari transfers use a different subject and an unmasked "A/C No" (AF-13).
    a = parse("askari_internal_transfer")
    assert (a.institution, a.direction, a.amount) == ("askari", Direction.debit, 150_000)
    assert a.account_last_digits == "6666"
    assert (a.counterparty.name, a.counterparty.last_digits) == ("OTHER PERSON", "8888")
    assert a.reference == "000000000002"
    assert a.occurred_at == t(2026, 11, 20, 21, 5, 55)


# ---------------------------------------------------------------- HBL
def test_hbl_transfer_to_other_bank():
    a = parse("hbl_transfer_other_bank")
    assert isinstance(a, ParsedAlert)
    assert (a.institution, a.kind, a.direction, a.amount) == ("hbl", "sent", Direction.debit, 2_000)
    assert a.account_last_digits == "1803"
    assert (a.counterparty.name, a.counterparty.institution) == ("TEST USER", "NayaPay")
    assert a.reference == "0000000003"
    assert a.occurred_at == t(2026, 11, 23, 13, 33)


def test_hbl_other_subjects_ignored():
    assert isinstance(parse_alert("digital.banking@hbl.com", "HBL Mobile | Login alert", "You logged in."), Ignored)


# ---------------------------------------------------------------- Easypaisa
def test_easypaisa_raast_payment():
    a = parse("easypaisa_raast_sent")
    assert isinstance(a, ParsedAlert)
    assert (a.institution, a.kind, a.direction, a.amount, a.fee) == ("easypaisa", "sent", Direction.debit, 10_000, 0)
    assert a.account_last_digits == "4000"  # last digits of the Easypaisa mobile number
    assert (a.counterparty.name, a.counterparty.institution, a.counterparty.last_digits) == ("TEST PAYEE", "HBL", "9999")
    assert a.reference == "00000000004"
    assert a.occurred_at == t(2026, 11, 23, 22, 21, 10)


def test_easypaisa_statement_is_ignored():
    r = parse_alert("e.statement@telenorbank.pk", "Your Monthly e-Statement", "Please find attached your statement.")
    assert isinstance(r, Ignored)


# ---------------------------------------------------------------- misc
def test_unknown_sender_returns_none():
    assert parse_alert("promo@shop.com", "Sale!", "Rs. 500 off") is None


def test_html_tables_become_parseable_text():
    html = ("<table><tr><td>Amount Sent</td><td>Rs. 3,000</td></tr>"
            "<tr><td>Destination Acc. Title</td><td>Bilal Ahmed</td></tr></table>")
    text = html_to_text(html)
    assert "Amount Sent | Rs. 3,000" in " ".join(text.split())


@pytest.mark.parametrize("sender", ["askari.dobapp@askaribank.com.pk", "dobc@askaribank.com.pk",
                                    "updates@askaribank.com.pk", "communications@info.meezanbank.com",
                                    "no-reply@meezanbank.com.evil.com", "service@nayapay.com.pk", "nayapay@gmail.com"])
def test_only_exact_transaction_senders_are_accepted(sender):
    """Same bank, different address (or look-alike domains) -> not processed at all."""
    _, subject, body = load("nayapay_sent")
    assert parse_alert(sender, subject, body) is None


def test_display_name_sender_format():
    _, subject, body = load("nayapay_sent")
    assert isinstance(parse_alert("NayaPay <service@nayapay.com>", subject, body), ParsedAlert)


@pytest.mark.parametrize("subject", ["Your card is frozen", "Welcome to NayaPay!", "Important update", "Hello"])
def test_unknown_subjects_from_shared_sender_are_ignored(subject):
    _, _, body = load("nayapay_sent")
    assert not isinstance(parse_alert("service@nayapay.com", subject, body), ParsedAlert)
