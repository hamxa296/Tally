"""Gmail filters the user pastes so ONLY transaction alerts are forwarded to Tally (layer 0).

NayaPay and Meezan send OTPs from the same address as transaction alerts, so these filters
match on subject/content, not just sender, and exclude security words. Tally still re-checks
everything it receives; the filter is the first of several layers, not the only one.

NayaPay puts "OTP" in the footer of every email, so its filter excludes by SUBJECT only.
Meezan has some debit alerts with an empty subject, so its filter matches on body phrases.
Exclusions are one negated term each (-subject:OTP), never "-subject:(A OR B)": when Gmail turns a search into a
filter it folds that group into the Subject field without its brackets, which flips it into an
OR that matches OTP emails instead of excluding them.
"""
FILTERS = {
    "nayapay": {
        "from": "service@nayapay.com",
        "subject": '"You sent Rs" OR "You got Rs" OR "You spent Rs" OR "Cash withdrawal" OR "topped up" OR reversed OR '
                   '"Refund for your transaction" OR "transaction fee" -OTP -password -PIN -code -verification',
        "query": 'from:(service@nayapay.com) subject:("You sent Rs" OR "You got Rs" OR "You spent Rs" OR '
                 '"Cash withdrawal" OR "topped up" OR reversed OR "Refund for your transaction" OR '
                 '"transaction fee") -subject:OTP -subject:password -subject:PIN -subject:code -subject:verification',
    },
    "meezan": {
        "from": "no-reply@meezanbank.com",
        "subject": "-password -PIN -code",
        "has": '"sent from your account" OR "received to your account" OR "has been debited"',
        "not": 'OTP OR "One Time Password"',
        "query": 'from:(no-reply@meezanbank.com) ("sent from your account" OR "received to your account" OR '
                 '"has been debited") -OTP -"One Time Password" -subject:password -subject:PIN -subject:code',
    },
    "askari": {
        "from": "askari.inet@askaribank.com.pk",
        "subject": '"Raast Fund Transfer" OR "Funds Transfer"',
        "not": "OTP OR password OR PIN",
        "query": 'from:(askari.inet@askaribank.com.pk) subject:("Raast Fund Transfer" OR "Funds Transfer") '
                 '-OTP -password -PIN',
    },
    "hbl": {
        # The footer of every alert says "HBL will never ask for your password", so security words
        # are excluded from the SUBJECT only (a body -password would drop every real alert).
        "from": "digital.banking@hbl.com",
        "subject": "Transfer -OTP -password -PIN",
        "has": '"funds transfer was successful"',
        "query": 'from:(digital.banking@hbl.com) subject:Transfer "funds transfer was successful" '
                 '-subject:OTP -subject:password -subject:PIN',
    },
    "easypaisa": {
        # Same sender as the monthly e-statement (which may carry a PDF password hint), so only
        # "Transaction Successful" pages pass and statements are excluded by subject.
        "from": "e.statement@telenorbank.pk",
        "subject": "-statement -OTP -password -PIN",
        "has": '"Transaction Successful"',
        "query": 'from:(e.statement@telenorbank.pk) "Transaction Successful" -subject:statement '
                 '-subject:OTP -subject:password -subject:PIN',
    },
}

STEPS = [
    "In Gmail, paste the query into the search bar and check the results: only transaction alerts should appear, "
    "and no OTP, login or password emails.",
    "Click 'Show search options', then 'Create filter'.",
    "Tick 'Forward it to' and choose your Tally address (Gmail asks you to confirm it once).",
    "Repeat for each bank you added to Tally.",
]


def import_xml(banks: list[str], forward_to: str) -> str:
    """One Gmail "Import filters" file that creates every bank's filter at once.

    The fields are exactly what Gmail itself stores when the queries above are saved as filters
    (checked against live filters, 14 Nov 2026), so importing gives the same filters as the manual
    steps. Gmail only keeps the forward action for an address that is already verified, so the
    file is offered after the confirmation step.
    """
    from xml.sax.saxutils import quoteattr
    props = {"from": "from", "subject": "subject", "has": "hasTheWord", "not": "doesNotHaveTheWord"}
    entries = []
    for b in banks:
        f = FILTERS[b]
        rows = "".join(f"<apps:property name='{props[k]}' value={quoteattr(f[k])}/>" for k in props if f.get(k))
        entries.append("<entry><category term='filter'></category><title>Mail Filter</title><content></content>"
                       f"{rows}<apps:property name='forwardTo' value={quoteattr(forward_to)}/></entry>")
    return ("<?xml version='1.0' encoding='UTF-8'?><feed xmlns='http://www.w3.org/2005/Atom' "
            "xmlns:apps='http://schemas.google.com/apps/2006'><title>Mail Filters</title>" + "".join(entries) + "</feed>")
