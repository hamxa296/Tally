"""Alert parser interface (NFR-QUA-05: one module per source behind a common interface).

Each parser classifies an email as:
- a transaction  -> ParsedAlert
- not money-related (login alert, card frozen, failed payment...) -> Ignored
- containing secrets (OTP, password) -> Sensitive: must be discarded, never stored

Parsers work on normalised text where table cells are separated by "|", which is what
both Gmail's plain-text rendering and our html_to_text() produce.
"""
import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from typing import Protocol
from zoneinfo import ZoneInfo

from app.models import CounterpartyKind, Direction
from app.money import to_paisa
from app.sensitive import looks_sensitive

PKT = ZoneInfo("Asia/Karachi")  # every supported bank prints local time


class ParseError(ValueError):
    """The email is from a known bank and looks like a transaction, but required fields are missing."""


@dataclass(frozen=True)
class Ignored:
    reason: str


@dataclass(frozen=True)
class Sensitive:
    """Contains an OTP, password or similar. Discard immediately (SRS NFR-SEC)."""
    reason: str


@dataclass(frozen=True)
class CounterpartyInfo:
    name: str
    kind: CounterpartyKind = CounterpartyKind.person
    institution: str | None = None
    last_digits: str | None = None


@dataclass(frozen=True)
class ParsedAlert:
    source: str                         # e.g. "email:nayapay"
    institution: str                    # meezan / nayapay / askari: matched to Account.institution
    kind: str                           # sent, received, card, retail, atm, topup, reversal, refund, fee, debit
    amount: int                         # paisa, total that left/entered the account (fees included)
    direction: Direction
    occurred_at: datetime
    account_last_digits: str | None = None   # the user's own account, when the alert shows it
    counterparty: CounterpartyInfo | None = None
    fee: int = 0
    reference: str | None = None             # bank transaction ID, used for duplicate detection
    related_reference: str | None = None     # for reversals: the original transaction's ID
    category: str | None = None              # merchant category when given
    card_last_digits: str | None = None
    extra: dict = field(default_factory=dict)


ParseResult = ParsedAlert | Ignored | Sensitive


class AlertParser(Protocol):
    institution: str

    def matches(self, sender: str) -> bool: ...

    def parse(self, sender: str, subject: str, text: str) -> ParseResult: ...


# ------------------------------------------------------------------ text helpers
class _TableText(HTMLParser):
    """Minimal HTML -> text: cells become '| value |', rows/blocks become new lines."""

    BLOCK = {"tr", "p", "div", "br", "li", "table", "h1", "h2", "h3"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self._skip += 1
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def html_to_text(raw: str) -> str:
    p = _TableText()
    p.feed(raw)
    return "".join(p.out)


def normalize(text: str) -> str:
    """Unescape entities, unify masks (●, *, x) and whitespace."""
    if "<td" in text.lower() or "<table" in text.lower():
        text = html_to_text(text)
    text = html.unescape(text).replace(" ", " ").replace("‌", "").replace("͏", "")
    text = re.sub(r"[ \t]+", " ", text)
    return "\n".join(line.strip() for line in text.splitlines())


def field_value(text: str, label: str) -> str | None:
    """Value in a '| Label | Value |' row, or 'Label : Value' line."""
    lab = re.escape(label)
    m = re.search(rf"{lab}\s*:?\s*\|\s*([^|\n]+?)\s*(?:\||$)", text, re.M | re.I)
    if not m:
        m = re.search(rf"{lab}\s*:(?:\s*:)?\s*([^|\n]+?)\s*(?:\||$)", text, re.M | re.I)
    return m.group(1).strip() if m and m.group(1).strip() else None


def rs_amount(value: str | None) -> int | None:
    """'Rs. 3,584.08' / 'PKR 3,070.00' / '500.00' -> paisa."""
    if not value:
        return None
    m = re.search(r"(?:Rs\.?|PKR)?\s*([\d,]+(?:\.\d{1,2})?)", value, re.I)
    return to_paisa(m.group(1).replace(",", "")) if m else None


def last_digits(value: str | None) -> str | None:
    """'●●●●2222', 'xxx1111', 'PK**NAYA****7777', 'Meezan-1111' -> '2222' etc."""
    if not value:
        return None
    m = re.search(r"(\d{3,6})\s*$", value.strip())
    return m.group(1)[-4:] if m else None


def clean_name(value: str | None) -> str | None:
    if not value:
        return None
    value = re.sub(r"\s+", " ", value).strip(" :|-")
    return value or None


# ------------------------------------------------------------------ registry
_PARSERS: list[AlertParser] = []


def register(parser: AlertParser) -> AlertParser:
    _PARSERS.append(parser)
    return parser


def sender_address(sender: str) -> str:
    """'NayaPay <service@nayapay.com>' -> 'service@nayapay.com'."""
    m = re.search(r"<([^>]+)>", sender or "")
    return (m.group(1) if m else sender or "").strip().lower()


def parser_for(sender: str) -> AlertParser | None:
    sender = sender_address(sender)
    return next((p for p in _PARSERS if p.matches(sender)), None)


def parse_alert(sender: str, subject: str, body: str) -> ParseResult | None:
    """None = not from a supported bank. Otherwise a ParsedAlert, Ignored or Sensitive.

    Raises ParseError when a supported bank's transaction email can't be read fully,
    so the caller can route it to review instead of guessing (REQ-IMP-05).
    """
    # Layer 1: check the RAW input (before our own normalisation could hide anything) and the
    # normalised text. Either hit -> discard.
    if looks_sensitive(subject or "", body or "", sender or ""):
        return Sensitive("may contain a one-time code, password or PIN")
    text = normalize(body or "")
    subject = normalize(subject or "")
    if looks_sensitive(subject, text):
        return Sensitive("may contain a one-time code, password or PIN")
    parser = parser_for(sender or "")
    if parser is None:
        return None
    return parser.parse(sender_address(sender), subject, text)
