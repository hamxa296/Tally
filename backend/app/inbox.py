"""Reading one email from the shared Tally inbox (SC-05).

Users forward bank alerts from their own Gmail to <inbox>+<token>@gmail.com. This module turns
the raw message into the few facts the pipeline needs, without logging or storing the content:

  token          which user it is for (from Delivered-To / X-Forwarded-To)
  forwarded_for  which inbox forwarded it: Gmail's X-Forwarded-For, else Outlook's
                 X-MS-Exchange-Inbox-Rules-Loop, else an RFC 5322 Resent-From (see forwarder())
  sender         the original From address (Gmail keeps it when it auto-forwards)
  dkim_domains   domains with a passing DKIM signature, from the Authentication-Results header that
                 OUR Gmail added on arrival (the topmost one); headers further down could be forged
  subject, body  decoded text; HTML is preferred because the bank parsers expect the table layout

Gmail's own forwarding-confirmation email is recognised separately so its code can be shown.
"""
import html
import re
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr

GMAIL_CONFIRM_SENDER = "forwarding-noreply@google.com"
_CONFIRM_SUBJECT = re.compile(r"\(#(\d{6,12})\)\s*Gmail Forwarding Confirmation.*?from\s+(\S+@\S+)", re.I)
_HASH_CODE = re.compile(r"\(#\s*(\d{6,12})\s*\)")
_CODE_WORD = re.compile(r"code\D{0,40}?(\d{6,12})\b", re.I)
_CONFIRM_URL = re.compile(r"https://mail\.google\.com/mail/vf-[A-Za-z0-9_\-.~%=&?/+]{10,900}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_DKIM_PASS = re.compile(r"\bdkim=pass\b[^;]*?header\.(?:i=@?|d=)([A-Za-z0-9.-]+)", re.I)


@dataclass
class InboundMail:
    token: str | None
    forwarded_for: str | None
    sender: str
    subject: str
    body: str
    dkim_domains: set[str] = field(default_factory=set)
    auth_results: str = ""
    confirm_code: str | None = None
    confirm_source: str | None = None
    confirm_url: str | None = None

    @property
    def is_gmail_confirmation(self) -> bool:
        return self.sender == GMAIL_CONFIRM_SENDER and (self.confirm_code or self.confirm_url) is not None


def _addr(value: str | None) -> str:
    return parseaddr(value or "")[1].strip().lower()


def extract_token(msg: EmailMessage, inbox_address: str) -> str | None:
    local, _, domain = inbox_address.lower().partition("@")
    pattern = re.compile(rf"^{re.escape(local)}\+([a-z0-9]{{20,32}})@{re.escape(domain)}$")
    # Delivered-To is added by our own mailbox on arrival, so the first one is ours.
    for header in ("Delivered-To", "X-Forwarded-To", "To"):
        for _, address in getaddresses(msg.get_all(header, [])):
            m = pattern.match(address.strip().lower())
            if m:
                return m.group(1)
    return None


def dkim_domains(msg: EmailMessage) -> set[str]:
    """Domains with dkim=pass in the topmost Authentication-Results added by mx.google.com."""
    results = msg.get_all("Authentication-Results", [])
    if not results:
        return set()
    top = " ".join(str(results[0]).split())
    if not top.lower().startswith("mx.google.com"):
        return set()
    return {d.lower().strip(".") for d in _DKIM_PASS.findall(top)}


def top_auth_results(msg: EmailMessage) -> str:
    results = msg.get_all("Authentication-Results", [])
    return " ".join(str(results[0]).split()) if results else ""


def dkim_aligned(sender: str, domains: set[str]) -> bool:
    """True if a passing DKIM signature belongs to the sender's domain (or a subdomain of it)."""
    sender_domain = sender.rpartition("@")[2]
    return any(d == sender_domain or d.endswith("." + sender_domain) or sender_domain.endswith("." + d)
               for d in domains)


def _body(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("html", "plain"))
    if part is None:
        return ""
    try:
        return part.get_content()
    except (LookupError, UnicodeDecodeError):
        payload = part.get_payload(decode=True) or b""
        return payload.decode("utf-8", errors="replace")


def _confirmation(subject: str, body: str, inbox_address: str) -> tuple[str | None, str | None]:
    """Code and requesting address from Gmail's confirmation email, tolerant of wording changes."""
    m = _CONFIRM_SUBJECT.search(subject)
    if m:
        return m.group(1), _addr(m.group(2))
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())
    code = _HASH_CODE.search(subject) or _CODE_WORD.search(text) or _HASH_CODE.search(text)
    inbox_local, _, inbox_domain = inbox_address.lower().partition("@")
    source = None
    for candidate in _EMAIL.findall(subject) + _EMAIL.findall(text):
        a = candidate.lower().strip(".")
        local, _, domain = a.partition("@")
        if domain == inbox_domain and local.split("+")[0] == inbox_local:
            continue  # our own address, not the forwarder
        if a == GMAIL_CONFIRM_SENDER or domain.endswith("google.com"):
            continue
        source = a
        break
    return (code.group(1) if code else None), source


def confirmation_url(body: str) -> str | None:
    """Gmail's one-click confirmation link. Only https://mail.google.com/mail/vf-... is accepted."""
    m = _CONFIRM_URL.search(html.unescape(body))
    return m.group(0).rstrip(".") if m else None


def redacted_shape(text: str) -> str:
    """Wording with addresses and digits masked, for diagnosing an unparsed confirmation."""
    return re.sub(r"\d", "9", _EMAIL.sub("<addr>", text))[:300]


_PROVIDERS = {
    "gmail": {"gmail.com", "googlemail.com"},
    "outlook": {"outlook.com", "hotmail.com", "live.com", "msn.com", "outlook.sa", "hotmail.co.uk"},
    "icloud": {"icloud.com", "me.com", "mac.com"},
}


def provider_of(address: str | None) -> str:
    domain = (address or "").rpartition("@")[2].lower()
    return next((p for p, ds in _PROVIDERS.items() if domain in ds), "other")


def forwarder(msg: EmailMessage) -> str | None:
    """The inbox that forwarded this email to us, or None when it can't be told.

    Gmail auto-forwarding: first address in X-Forwarded-For.
    Outlook / Microsoft 365 rules and forwarding: X-MS-Exchange-Inbox-Rules-Loop names the mailbox.
    Anything that redirects per RFC 5322 (iCloud rules, some clients): Resent-From.
    """
    for header in ("X-Forwarded-For", "X-MS-Exchange-Inbox-Rules-Loop", "Resent-From"):
        value = str(msg.get(header, "") or "").strip()
        if not value:
            continue
        first = _addr(value.split()[0]) if header == "X-Forwarded-For" else _addr(value)
        if "@" in first:
            return first.lower()
    return None


def parse(raw: bytes, inbox_address: str) -> InboundMail:
    msg = message_from_bytes(raw, policy=policy.default)
    sender = _addr(msg.get("From"))
    subject = " ".join(str(msg.get("Subject", "")).split())
    forwarded_for = forwarder(msg)
    mail = InboundMail(
        token=extract_token(msg, inbox_address),
        forwarded_for=forwarded_for,
        sender=sender,
        subject=subject,
        body=_body(msg),
        dkim_domains=dkim_domains(msg),
        auth_results=top_auth_results(msg),
    )
    if sender == GMAIL_CONFIRM_SENDER:
        mail.confirm_code, mail.confirm_source = _confirmation(subject, mail.body, inbox_address)
        mail.confirm_url = confirmation_url(mail.body)
    return mail
