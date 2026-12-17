"""NayaPay alert emails (DOC-02).

All transaction emails (service@nayapay.com) share one layout: a summary row
"<who/what> <type> 12 Nov 2026, 10:10 AM | - Rs. 3,000" ('-' = money out), then
AMOUNT DETAILS, TRANSACTION DETAILS and ADDITIONAL INFORMATION tables.

NayaPay-to-NayaPay transfers use a slimmer card: the summary shows "<name>", "<handle>@nayapay"
and the date on separate lines, AMOUNT DETAILS has Principal Amount / Amount Sent|Received, and there
is no ADDITIONAL INFORMATION table, so the other person's name comes from that card (or the subject).

Handled: sent, received (bank and NayaPay-to-NayaPay), card spend (POS/online, incl. FX fees), retail (Raast QR),
cash withdrawal, mobile top-up, reversal, refund, failed-international-transaction fee.
Ignored: card authorisation, card frozen/unfrozen, failed (insufficient funds / declined),
limit notices. OTP emails are caught as Sensitive before this parser runs.
"""
import re
from datetime import datetime

from app.models import CounterpartyKind, Direction
from app.parsers.base import (
    PKT, CounterpartyInfo, Ignored, ParsedAlert, ParseError, clean_name, field_value, last_digits, register,
    rs_amount,
)

# Exact sender only. NayaPay sends OTPs from this SAME address, so the subject allow-list below
# is what separates transactions from everything else.
SENDERS = {"service@nayapay.com"}

# Allow-list of transaction subjects (deny by default): anything else from NayaPay is ignored.
SUBJECT_ALLOW = re.compile(
    r"^(you sent rs\.|you got rs\.|you spent rs\.|cash withdrawal of rs\.|you topped up|"
    r"transaction (of rs\.|at ).+ reversed|refund for your transaction|"
    r"you paid the failed international transaction fee)", re.I)

IGNORE = [
    (r"have authorized .+ on visa", "card authorisation (not a charge)"),
    (r"card is (frozen|unfrozen)|card caught a chill|back in action", "card frozen/unfrozen"),
    (r"failed because of insufficient funds", "failed payment, no money moved"),
    (r"has been declined", "declined payment"),
    (r"failed international transactions limit", "limit notice"),
]

SUMMARY = re.compile(r"(\d{1,2} \w{3} \d{4}, \d{1,2}:\d{2} [AP]M)\s*\|\s*(-?)\s*Rs\.?\s*([\d,]+(?:\.\d{1,2})?)", re.I)
# NayaPay-to-NayaPay card: name, then wallet handle, then date (each on its own line).
P2P_CARD = re.compile(r"([^\n|]+?)\s*\n\s*([\w.\-]+@nayapay)\s*\n\s*\d{1,2} \w{3} \d{4}, \d{1,2}:\d{2} [AP]M", re.I)
SUBJECT_PARTY = re.compile(r"^you (sent|got) rs\.?\s*[\d,]+(?:\.\d+)?\s+(?:to|from)\s+(.+)$", re.I)
# "Transaction Amount (PKR)" comes first: on foreign card payments "Transaction Amount" is in USD.
PRINCIPAL_LABELS = ["Principal Amount", "Amount Sent", "Amount Received", "Amount Paid", "Transaction Amount (PKR)",
                    "Transaction Amount", "Amount Withdrawn",
                    "Total amount refunded"]


def _dt(s: str) -> datetime:
    return datetime.strptime(s.strip(), "%d %b %Y, %I:%M %p").replace(tzinfo=PKT)


def _p2p_name(m: re.Match | None) -> str | None:
    return clean_name(m.group(1)) if m else None


def _subject_name(subject: str) -> str | None:
    """'You got Rs. 500 from Ali Khan 🎉' -> 'Ali Khan' (emoji and trailing symbols dropped)."""
    m = SUBJECT_PARTY.match(subject.strip())
    if not m:
        return None
    return clean_name(re.sub(r"[^\w.'\- ]+", " ", m.group(2)))


class NayaPayParser:
    institution = "nayapay"

    def matches(self, sender: str) -> bool:
        return sender in SENDERS

    def parse(self, sender: str, subject: str, text: str):
        blob = f"{subject}\n{text}"
        if not SUBJECT_ALLOW.search(subject.strip()):
            return Ignored("subject not on the NayaPay transaction allow-list")
        for pattern, reason in IGNORE:
            if re.search(pattern, blob, re.I):
                return Ignored(reason)
        m = SUMMARY.search(text)
        if not m:
            if re.search(r"Total Amount|Rs\.", text, re.I):
                raise ParseError("Unrecognised NayaPay transaction format")
            return Ignored("not a transaction")
        occurred = _dt(m.group(1))
        total = rs_amount(field_value(text, "Total Amount")) or rs_amount(m.group(3))
        principal = next((rs_amount(v) for lab in PRINCIPAL_LABELS if (v := field_value(text, lab))), total)
        summary_line = text[text.rfind("\n", 0, m.start()) + 1: m.start()].strip(" |")

        low = blob.lower()
        if "reversed" in low or "reversal" in low:
            kind = "reversal"
        elif "refund" in low:
            kind = "refund"
        elif "failed int. transaction fee" in low or "failed international transaction fee" in low:
            kind = "fee"
        elif "cash withdrawal" in low or "you withdrew" in low:
            kind = "atm"
        elif "top-up" in low or "topped up" in low:
            kind = "topup"
        elif field_value(text, "Destination Acc. Title") and not field_value(text, "Source Bank"):
            kind = "sent"
        elif field_value(text, "Source Acc. Title") or "amount received" in low:
            kind = "received"
        elif (sp := SUBJECT_PARTY.match(subject.strip())) and sp.group(1).lower() == "sent":
            kind = "sent"  # NayaPay-to-NayaPay: no account-title fields at all
        elif sp and sp.group(1).lower() == "got":
            kind = "received"
        elif "retail transaction" in low:
            kind = "retail"
        elif field_value(text, "Merchant Details"):
            kind = "card"
        else:
            raise ParseError("NayaPay transaction of unknown type")

        direction = Direction.debit if m.group(2) == "-" else Direction.credit
        if kind in ("reversal", "refund", "received"):
            direction = Direction.credit

        cp = self._counterparty(kind, text, summary_line, subject)
        when = occurred
        if kind == "refund" and (rt := field_value(text, "Refund Transaction Time")):
            when = _dt(rt)
        return ParsedAlert(
            source="email:nayapay", institution=self.institution, kind=kind, amount=total,
            fee=max(0, total - principal) if direction == Direction.debit else 0,
            direction=direction, occurred_at=when, counterparty=cp,
            reference=(field_value(text, "Reversal Transaction ID") or field_value(text, "Refund Transaction ID")
                       or field_value(text, "Transaction ID")),
            related_reference=field_value(text, "Reference Transaction ID"),
            category=field_value(text, "Merchant Category"),
            card_last_digits=last_digits(field_value(text, "Card")),
        )

    @staticmethod
    def _counterparty(kind: str, text: str, summary: str, subject: str = "") -> CounterpartyInfo | None:
        p2p = P2P_CARD.search(text)
        wallet = "NayaPay" if p2p else None
        if kind == "sent":
            return CounterpartyInfo(
                name=(clean_name(field_value(text, "Destination Acc. Title")) or _p2p_name(p2p)
                      or _subject_name(subject) or "Unknown"),
                institution=clean_name(field_value(text, "Destination Bank")) or wallet,
                last_digits=last_digits(field_value(text, "Destination Acc. Number")),
            )
        if kind in ("received", "reversal"):
            fallback = (_p2p_name(p2p) or _subject_name(subject)) if kind == "received" else None
            return CounterpartyInfo(
                name=clean_name(field_value(text, "Source Acc. Title")) or fallback or "Unknown",
                institution=clean_name(field_value(text, "Source Bank")) or (wallet if kind == "received" else None),
                last_digits=last_digits(field_value(text, "Source Acc. Number")
                                        or field_value(text, "Raast ID / IBAN")),
            )
        if kind in ("card", "retail", "refund"):
            name = clean_name(field_value(text, "Merchant Details"))
            return CounterpartyInfo(name=name, kind=CounterpartyKind.merchant) if name else None
        if kind == "atm":
            bank = clean_name(field_value(text, "Bank Name")) or "ATM"
            return CounterpartyInfo(name=f"{bank} ATM", kind=CounterpartyKind.service)
        if kind == "topup":
            op = re.match(r"(.+?)\s+Mobile Top-Up", summary, re.I)
            return CounterpartyInfo(name=f"{op.group(1) if op else 'Mobile'} top-up", kind=CounterpartyKind.service)
        if kind == "fee":
            return CounterpartyInfo(name="NayaPay fees", kind=CounterpartyKind.service, institution="NayaPay")
        return None


register(NayaPayParser())
