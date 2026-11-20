"""Askari Bank alert emails (DOC-03).

Seen (askari.inet@askaribank.com.pk): "Raast Fund Transfer" confirmations for transfers the
user made ("Internal Funds Transfer" for Askari-to-Askari), with sender/beneficiary name, bank, masked IBAN and a transaction reference.
Login, password, device-registration and marketing emails are ignored. The account-opening
email contains a plain-text password and is caught as Sensitive before reaching this parser.
"""
import re
from datetime import datetime

from app.models import Direction
from app.parsers.base import (
    PKT, CounterpartyInfo, Ignored, ParsedAlert, ParseError, clean_name, field_value, last_digits, register,
    rs_amount,
)


def _time(date_s: str, time_s: str) -> datetime:
    """Askari prints 24h times with an AM/PM suffix ('22:42:08 PM'); trust the 24h part when > 12."""
    m = re.match(r"(\d{1,2}):(\d{2}):(\d{2})\s*([AP]M)?", time_s.strip(), re.I)
    if not m:
        raise ParseError("Askari alert with unreadable time")
    h, mi, s, ampm = int(m.group(1)), int(m.group(2)), int(m.group(3)), (m.group(4) or "").upper()
    if h <= 12 and ampm == "PM" and h != 12:
        h += 12
    elif h == 12 and ampm == "AM":
        h = 0
    d = datetime.strptime(date_s.strip(), "%d %b %Y")
    return d.replace(hour=h, minute=mi, second=s, tzinfo=PKT)


def _section(text: str, start: str, end: str | None) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i) if end else -1
    return text[i: j if j > 0 else None]


# Transactions come from askari.inet@. Account opening (with a plain-text password) comes from
# askari.dobapp@, documents from dobc@, marketing from updates@: none of those are accepted.
SENDERS = {"askari.inet@askaribank.com.pk"}
# "Raast Fund Transfer" (other banks/wallets) and "Internal Funds Transfer" (Askari to Askari).
SUBJECT_ALLOW = re.compile(r"^(raast |internal |ibft |inter ?bank )?funds? transfer", re.I)


class AskariParser:
    institution = "askari"

    def matches(self, sender: str) -> bool:
        return sender in SENDERS

    def parse(self, sender: str, subject: str, text: str):
        if not SUBJECT_ALLOW.search(subject.strip()):
            return Ignored("subject not on the Askari transaction allow-list")
        amount = rs_amount(field_value(text, "Amount in PKR"))
        date_s, time_s = field_value(text, "Date"), field_value(text, "Time")
        if amount is None or not date_s or not time_s:
            raise ParseError("Askari transfer missing amount or date")
        sender_part = _section(text, "Sender Details", "Beneficiary Details")
        benef_part = _section(text, "Beneficiary Details", None)
        outgoing = re.search(r"carried out by you", text, re.I) is not None
        own, other = (sender_part, benef_part) if outgoing else (benef_part, sender_part)
        cp = CounterpartyInfo(
            name=clean_name(field_value(other, "Name")) or "Unknown",
            institution=clean_name(field_value(other, "Bank")),
            last_digits=last_digits(field_value(other, "RAAST ID/IBAN") or field_value(other, "A/C No")),
        )
        return ParsedAlert(
            source="email:askari", institution=self.institution, kind="sent" if outgoing else "received",
            amount=amount, direction=Direction.debit if outgoing else Direction.credit,
            occurred_at=_time(date_s, time_s),
            account_last_digits=last_digits(field_value(own, "A/C No") or field_value(own, "RAAST ID/IBAN")),
            counterparty=cp, reference=field_value(text, "Transaction Reference"),
            extra={"purpose": field_value(text, "Purpose")},
        )


register(AskariParser())
