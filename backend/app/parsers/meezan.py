"""Meezan Bank alert emails (DOC-01).

Formats seen (no-reply@meezanbank.com):
- "PKR 3,584.00 sent from your account xxx1111 ... Beneficiary Account Title: : T.USER ... Fee: Rs.3.00"
  Subject "Debit Transaction Alert", sometimes no subject at all.
- "PKR 35,000.00 received to your account xxx1111 ... Beneficiary Account : A.KHAN AC# RAAST PYMT PK46ASCM..."
  Subject "Credit Transaction Alert". The "Beneficiary" field actually holds the SENDER.
- "PKR 1,300.00 has been debited at 18:18 on 21-Oct-2026." Subject "Transaction Alert" (no counterparty).
- Login alerts: ignored.
Meezan gives no transaction ID and minute-level times, so duplicates rely on content.
"""
import re
from datetime import datetime

from app.models import Direction
from app.parsers.base import (
    PKT, CounterpartyInfo, Ignored, ParsedAlert, ParseError, clean_name, field_value, last_digits, register,
    rs_amount,
)

# Exact sender only. Meezan sends "OTP Alert" emails from this SAME address; the subject
# allow-list (plus the OTP detector that runs first) keeps them out. Some debit alerts arrive
# with NO subject, so an empty subject is allowed but must still match a transaction sentence.
SENDERS = {"no-reply@meezanbank.com"}
SUBJECT_ALLOW = {"debit transaction alert", "credit transaction alert", "transaction alert", ""}

IBAN_BANKS = {"ASCM": "Askari Bank", "MEZN": "Meezan Bank", "NAYA": "NayaPay", "SADA": "SadaPay",
              "HABB": "HBL", "UNIL": "UBL", "JCMA": "JazzCash", "TMFB": "Easypaisa", "ALFH": "Bank Alfalah"}


def _when(text: str) -> datetime:
    d = field_value(text, "Transaction Date")
    t = field_value(text, "Transaction Time")
    if d and t:
        return datetime.strptime(f"{d} {t}", "%d-%b-%Y %H:%M").replace(tzinfo=PKT)
    m = re.search(r"debited at (\d{1,2}:\d{2}) on (\d{1,2}-\w{3}-\d{4})", text, re.I)
    if m:
        return datetime.strptime(f"{m.group(2)} {m.group(1)}", "%d-%b-%Y %H:%M").replace(tzinfo=PKT)
    raise ParseError("Meezan alert without a readable date/time")


def _counterparty(raw: str | None) -> CounterpartyInfo | None:
    """'T.USER' / 'TEST USER ASKARI-xxxBANK' / 'A.KHAN AC# RAAST PYMT PK00ASCM00000'."""
    if not raw:
        return None
    institution, digits = None, None
    iban = re.search(r"PK\d{2}([A-Z]{4})(\d*)", raw)
    if iban:
        institution = IBAN_BANKS.get(iban.group(1), iban.group(1))
        digits = iban.group(2)[-4:] or None
    name = re.split(r"\bAC#|\bRAAST\b|\bPK\d{2}[A-Z]{4}", raw)[0]
    bank = re.search(r"\b([A-Z]+)-x+BANK\b", name)
    if bank:
        institution = institution or bank.group(1).title() + " Bank"
        name = name[: bank.start()]
    name = clean_name(name)
    return CounterpartyInfo(name=name, institution=institution, last_digits=digits) if name else None


class MeezanParser:
    institution = "meezan"

    def matches(self, sender: str) -> bool:
        return sender in SENDERS

    def parse(self, sender: str, subject: str, text: str):
        if re.search(r"logged on|login alert", f"{subject} {text}", re.I):
            return Ignored("login alert")
        if subject.strip().lower() not in SUBJECT_ALLOW:
            return Ignored("subject not on the Meezan transaction allow-list")
        sent = re.search(r"PKR\s*([\d,]+\.\d{2})\s+sent from your account\s+(\S+)", text, re.I)
        recv = re.search(r"PKR\s*([\d,]+\.\d{2})\s+received to your account\s+(\S+)", text, re.I)
        debited = re.search(r"PKR\s*([\d,]+\.\d{2})\s+has been debited", text, re.I)
        if not (sent or recv or debited):
            if re.search(r"\bPKR\b|\bRs\.?", text):
                raise ParseError("Unrecognised Meezan transaction format")
            return Ignored("not a transaction")

        if sent or recv:
            m = sent or recv
            amount, account = rs_amount(m.group(1)), last_digits(m.group(2))
            cp_raw = field_value(text, "Beneficiary Account Title") or field_value(text, "Beneficiary Account")
            fee = rs_amount(field_value(text, "Fee")) or 0
            direction = Direction.debit if sent else Direction.credit
            total = amount + fee if sent else amount
            return ParsedAlert(
                source="email:meezan", institution=self.institution, kind="sent" if sent else "received",
                amount=total, fee=fee if sent else 0, direction=direction, occurred_at=_when(text),
                account_last_digits=account, counterparty=_counterparty(cp_raw),
            )
        return ParsedAlert(
            source="email:meezan", institution=self.institution, kind="debit",
            amount=rs_amount(debited.group(1)), direction=Direction.debit, occurred_at=_when(text),
        )


register(MeezanParser())
