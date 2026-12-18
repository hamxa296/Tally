"""Secret detection and redaction: the core of Tally's OTP protection.

Policy: FAIL CLOSED. If an email *might* contain a one-time code, password or PIN, it is
discarded before anything is stored or logged. Missing one real transaction is recoverable
(the user adds it by hand); storing someone's OTP is not.

This module is used at several independent layers (see docs/security/email-privacy.md):
  1. ingestion: discard before parsing          (services/ingest.py, parsers/base.py)
  2. storage:   refuse to write secrets to the DB (db_guard.py, SQLAlchemy before_flush hook)
  3. logging:   scrub secrets from every log line (logging_filter.py)
  4. LLM:       prompts are built from parsed fields only, never raw email text
"""
import html
import re
import unicodedata

# Invisible / formatting characters attackers (or HTML emails) use to split words: "O​T​P".
_INVISIBLE = re.compile(r"[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮"
                        r"⁠-⁤⁦-⁯ㅤ︀-️﻿ﾠ]")
_SEP = r"[\W_]{0,3}"  # tolerate "O.T.P", "O T P", "one-time"

# Exact boilerplate sentences that banks put in EVERY email. Removed before checking so that
# normal alerts aren't discarded. Only exact, known sentences: never a generic "never ask" rule,
# because a real OTP email could hide its code next to such a sentence.
_BOILERPLATE = [
    "nayapay, its employees or agents will never ask you for your password, mpin, otp or debit card pin, "
    "via call, email, sms, web links or social media.",
    "for security purposes, please do not share this sensitive information with anyone.",
    # Footer of every HBL alert (digital.banking@hbl.com).
    "hbl will never ask for your password or any security information through email, sms, phone etc.",
    # NayaPay card alerts describe the terminal, e.g. "...terminal does not have pin entry capability."
    "does not have pin entry capability.",
    "pin entry mode unknown.",
]

def _spaced(word: str) -> str:
    """'pin' -> \\bp[sep]i[sep]n\\b : catches 'P I N', 'Pa ssword', 'p.i.n'."""
    return r"\b" + _SEP.join("[o0]" if c == "o" else re.escape(c) for c in word) + r"\b"


_KEYWORDS = [
    _spaced("otp"),                                                # OTP, O.T.P, 0TP, O T P
    _spaced("password"), _spaced("passcode"), _spaced("mpin"), _spaced("tpin"), _spaced("cvv"),
    _spaced("pin") + r"(?!\s*entry)",
    rf"one{_SEP}time{_SEP}(?:pin|password|passcode|code|pass)",
    rf"(?:verification|security|confirmation|authentication|auth|login|sign{_SEP}in|access){_SEP}code",
    r"\bpass\s?code\b",
    r"\b(?:t|m|e)?pin\b(?!\s*entry)",                             # PIN, MPIN, TPIN, ePIN (not "PIN entry")
    r"\bpass\s?word\b",
    r"\bcvv2?\b|\bcvc\b",
    r"\b2fa\b|two{_SEP}factor".replace("{_SEP}", _SEP),
    r"credentials?",
    # Urdu: او ٹی پی (OTP), پاس ورڈ (password), کوڈ (code)
    r"او\s*ٹی\s*پی", r"پاس\s*ورڈ", r"کوڈ",
]
_KEYWORD_RE = re.compile("|".join(_KEYWORDS), re.I)

# Words that are only suspicious when a 4-8 digit number sits right next to them ("use code 4829 to sign in").
_PROXIMITY_ONLY = [r"\bcode\b", rf"\bsign{_SEP}in\b", r"\btoken\b", r"\bkey\b"]
_NEAR = "|".join(_KEYWORDS + _PROXIMITY_ONLY)
# Strong signal: an explicit code next to a keyword, e.g. "OTP: 482913", "code 4829 to sign in".
_CODE_NEAR_KEYWORD = re.compile(
    rf"(?:{_NEAR})[^\d\n]{{0,40}}\b\d(?:[\s-]?\d){{3,7}}\b"
    rf"|\b\d(?:[\s-]?\d){{3,7}}\b[^\d\n]{{0,25}}(?:{_NEAR})",
    re.I,
)


def canonical(text: str) -> str:
    """Make evasion-resistant: decode entities (twice), NFKC (fullwidth/compat -> ASCII), drop invisibles."""
    t = html.unescape(html.unescape(text or ""))
    t = unicodedata.normalize("NFKC", t)
    t = _INVISIBLE.sub("", t)
    t = re.sub(r"<[^>]{0,500}>", " ", t)  # strip tags so <b>O</b><b>TP</b> -> "O TP"
    t = re.sub(r"\s+", " ", t)
    return t.lower()


# NayaPay card alerts have a "Type of Transaction" field describing how the card was read, e.g.
# "PAN auto entry via ICC read from contactless Interface and PIN". It names PIN as an entry method,
# not a PIN value. Online card payments say "Credential on File (VISA)": the card is saved with the
# merchant, which is Visa's name for a stored card and not a login credential. The field is dropped only when it holds no digits and no other secret word, so a
# code hidden there is still caught.
# Matches both the "| field | value |" text and raw HTML with its tags already turned into spaces.
_ENTRY_MODE = re.compile(r"type of transaction[\s|]*([^|\d]{0,200}?)[\s|]*acquiring bank")
_ENTRY_MODE_FORBIDDEN = re.compile(r"otp|pass|code|mpin|tpin|cvv|credential(?!s? on file\b)|sign ?in|login|key|token")


def _drop_entry_mode(t: str) -> str:
    return _ENTRY_MODE.sub(
        lambda m: m.group(0) if _ENTRY_MODE_FORBIDDEN.search(m.group(1)) else "acquiring bank", t)


def _strip_boilerplate(t: str) -> str:
    for s in _BOILERPLATE:
        t = t.replace(s, " ")
    return _drop_entry_mode(t)


def looks_sensitive(*texts: str) -> bool:
    """True if any text may contain a one-time code, password, PIN or credentials."""
    for raw in texts:
        if not raw:
            continue
        t = _strip_boilerplate(canonical(raw))
        if _KEYWORD_RE.search(t) or _CODE_NEAR_KEYWORD.search(t):
            return True
        # also check with separators removed, for long phrases only (short ones like "otp" would
        # match inside ordinary words such as "hot pot" once spaces are gone)
        squashed = re.sub(r"[\W_]+", "", t)
        if re.search(r"onetime(?:pin|password|passcode|code)|verificationcode|securitycode|passcode", squashed):
            return True
    return False


# ---------------------------------------------------------------- redaction for anything we DO keep
_REDACTIONS = [
    (re.compile(r"\bPK\d{2}[A-Z]{4}[\dX*●]{6,}\b", re.I), "PK●●[IBAN]"),
    (re.compile(r"\b(?:\+92|0)3\d{2}[\s-]?\d{7}\b"), "[PHONE]"),
    (re.compile(r"\b\d{12,19}\b"), "[NUMBER]"),            # card / account numbers
    (re.compile(r"\b[A-Za-z0-9]{20,}\b"), "[ID]"),          # long transaction IDs
    (re.compile(r"\b\d{6,11}\b(?![.,]\d)"), "[NUMBER]"),    # other long numbers, but not amounts
]


def redact(text: str | None) -> str | None:
    """Mask account numbers, phones and IDs in text kept for the review inbox or logs."""
    if text is None:
        return None
    for rx, repl in _REDACTIONS:
        text = rx.sub(repl, text)
    return text


class SensitiveDataBlocked(Exception):
    """Raised by the storage guard when something secret-looking is about to be written."""
