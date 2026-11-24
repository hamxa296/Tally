"""Easypaisa (Telenor Microfinance Bank) alert emails.

Seen (e.statement@telenorbank.pk, 23 Nov 2026): "Money Transfer via Raast Payment", a "Transaction
Successful" page with Transaction Type, Transaction ID, Date & Time (23-Nov-2026 22:21:10), the
receiver's masked Raast ID/IBAN and Account Title, Sender Name and Sender Number (the user's
Easypaisa mobile number, which is the account number), then Transfer amount, Fee and Total.
Only outgoing transfers have been seen so far; anything else from this sender (it is also the
monthly e-statement address) is ignored until a sample shows its layout.
"""
import re
from datetime import datetime

from app.models import Direction
from app.parsers.base import (
    PKT, CounterpartyInfo, Ignored, ParsedAlert, ParseError, clean_name, field_value, last_digits, register,
    rs_amount,
)

SENDERS = {"e.statement@telenorbank.pk"}
SUBJECT_ALLOW = re.compile(r"\b(money transfer|raast payment|funds? transfer)\b", re.I)
SUCCESS = re.compile(r"transaction successful", re.I)
# Bank code inside a masked IBAN (PK**HABB****...) -> name shown for the payee.
IBAN_BANKS = {"HABB": "HBL", "MEZN": "Meezan Bank", "ASCM": "Askari Bank", "NAYA": "NayaPay", "UNIL": "UBL",
              "MUCB": "MCB", "ABPA": "Allied Bank", "BAHL": "Bank Al Habib", "ALFH": "Bank Alfalah",
              "SCBL": "Standard Chartered", "TMFB": "Easypaisa", "JSBL": "JS Bank", "SADA": "SadaPay"}


def _when(value: str | None) -> datetime:
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return datetime.strptime((value or "").strip(), fmt).replace(tzinfo=PKT)
        except ValueError:
            pass
    raise ParseError("Easypaisa alert with unreadable date")


class EasypaisaParser:
    institution = "easypaisa"

    def matches(self, sender: str) -> bool:
        return sender in SENDERS

    def parse(self, sender: str, subject: str, text: str):
        if not SUBJECT_ALLOW.search(subject or "") or not SUCCESS.search(text):
            return Ignored("not an Easypaisa transfer confirmation")
        amount = rs_amount(field_value(text, "Transfer amount"))
        total = rs_amount(field_value(text, "Total")) or amount
        fee = rs_amount(field_value(text, "Fee")) or 0
        if amount is None:
            raise ParseError("Easypaisa transfer missing amount")
        iban = field_value(text, "Raast ID/IBAN") or ""
        code = re.search(r"PK\W*\d*\W*([A-Z]{4})", iban.upper())
        cp = CounterpartyInfo(
            name=clean_name(field_value(text, "Account Title")) or "Unknown",
            institution=IBAN_BANKS.get(code.group(1)) if code else None,
            last_digits=last_digits(iban),
        )
        return ParsedAlert(
            source="email:easypaisa", institution=self.institution, kind="sent",
            amount=total, fee=fee, direction=Direction.debit, occurred_at=_when(field_value(text, "Date & Time")),
            account_last_digits=last_digits(field_value(text, "Sender Number")),
            counterparty=cp, reference=field_value(text, "Transaction ID"),
            extra={"type": field_value(text, "Transaction Type")},
        )


register(EasypaisaParser())
