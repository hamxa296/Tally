"""HBL alert emails (HBL Mobile / Konnect).

Seen (digital.banking@hbl.com, 23 Nov 2026): "HBL Mobile | Transfer to Other Bank" confirmations for
transfers the user made, a table with Amount, Receiver Account Title, Receiver Bank Name, the user's
masked account ("*1803"), "Date and Time" (23-Nov-2026 13:33), Channel and Transaction ID.
Only outgoing transfers have been seen so far; anything else from HBL is ignored until a sample
shows its layout. The footer says "HBL will never ask for your password", so filters must not
exclude "password" from the body, only from the subject.
"""
import re
from datetime import datetime

from app.models import Direction
from app.parsers.base import (
    PKT, CounterpartyInfo, Ignored, ParsedAlert, ParseError, clean_name, field_value, last_digits, register,
    rs_amount,
)

SENDERS = {"digital.banking@hbl.com"}
SUBJECT_ALLOW = re.compile(r"\btransfer\b", re.I)
SUCCESS = re.compile(r"funds transfer was successful", re.I)


def _when(value: str | None) -> datetime:
    for fmt in ("%d-%b-%Y %H:%M", "%d-%b-%Y %H:%M:%S"):
        try:
            return datetime.strptime((value or "").strip(), fmt).replace(tzinfo=PKT)
        except ValueError:
            pass
    raise ParseError("HBL alert with unreadable date")


class HblParser:
    institution = "hbl"

    def matches(self, sender: str) -> bool:
        return sender in SENDERS

    def parse(self, sender: str, subject: str, text: str):
        if not SUBJECT_ALLOW.search(subject or "") or not SUCCESS.search(text):
            return Ignored("not an HBL transfer confirmation")
        amount = rs_amount(field_value(text, "Amount"))
        if amount is None:
            raise ParseError("HBL transfer missing amount")
        cp = CounterpartyInfo(
            name=clean_name(field_value(text, "Receiver Account Title")) or "Unknown",
            institution=clean_name(field_value(text, "Receiver Bank Name")),
            last_digits=last_digits(field_value(text, "Receiver Acc.No/IBAN") or field_value(text, "Receiver IBAN")),
        )
        return ParsedAlert(
            source="email:hbl", institution=self.institution, kind="sent",
            amount=amount, direction=Direction.debit, occurred_at=_when(field_value(text, "Date and Time")),
            account_last_digits=last_digits(field_value(text, "From Acc.No/IBAN")),
            counterparty=cp, reference=field_value(text, "Transaction ID"),
            extra={"channel": field_value(text, "Channel")},
        )


register(HblParser())
