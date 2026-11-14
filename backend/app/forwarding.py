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
        "query": 'from:(service@nayapay.com) subject:("You sent Rs" OR "You got Rs" OR "You spent Rs" OR '
                 '"Cash withdrawal" OR "topped up" OR reversed OR "Refund for your transaction" OR '
                 '"transaction fee") -subject:OTP -subject:password -subject:PIN -subject:code -subject:verification',
    },
    "meezan": {
        "from": "no-reply@meezanbank.com",
        "query": 'from:(no-reply@meezanbank.com) ("sent from your account" OR "received to your account" OR '
                 '"has been debited") -OTP -"One Time Password" -subject:password -subject:PIN -subject:code',
    },
    "askari": {
        "from": "askari.inet@askaribank.com.pk",
        "query": 'from:(askari.inet@askaribank.com.pk) subject:("Raast Fund Transfer" OR "Funds Transfer") '
                 '-OTP -password -PIN',
    },
}

STEPS = [
    "In Gmail, paste the query into the search bar and check the results: only transaction alerts should appear, "
    "and no OTP, login or password emails.",
    "Click 'Show search options', then 'Create filter'.",
    "Tick 'Forward it to' and choose your Tally address (Gmail asks you to confirm it once).",
    "Repeat for each bank you added to Tally.",
]
