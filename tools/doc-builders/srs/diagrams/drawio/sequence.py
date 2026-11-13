"""Sequence diagrams in the course style: interaction frame, box heads with dotted lifelines,
activation bars, numbered call-style messages ("3 : parse()"), optional alt fragments."""
from dio import Diagram

GAP, STEP, TOP, HEAD_W = 165, 38, 70, 128


def sequence(name, title, parts, msgs, frags=(), widths=None):
    """parts: participant names. msgs: (src, dst, label) or (p, p, label) for a self-call;
    a 4th item 'r' marks a reply. frags: (op, guard, first_msg, last_msg, else_at, else_guard)."""
    n = len(msgs)
    starts = {f[2] for f in frags}
    elses = {f[4] for f in frags if f[4] is not None}
    ends = {f[3] for f in frags}
    ys, y = [], TOP + 50
    for i, m in enumerate(msgs):
        if i in starts:
            y += 26
        if i in elses:
            y += 18
        ys.append(y)
        y += STEP + (18 if m[0] == m[1] else 0) + (22 if i in ends else 0)
    height = y + 50
    width = 60 + len(parts) * GAP
    if any(m[0] == m[1] == parts[-1] for m in msgs):
        width += 120          # room for self-call labels on the last lifeline
    d = Diagram(name, width + 40, height + 40)
    d.frame(f"<b>interaction</b> {title}", 10, 10, width, height, tab_w=max(220, 8 * len(title) + 90))
    x = {}
    for i, p in enumerate(parts):
        cx = 40 + HEAD_W // 2 + i * GAP
        x[p] = cx
        d.lifeline(p, cx - HEAD_W // 2, TOP - 30, HEAD_W, height - TOP + 10)

    # activation intervals: a participant is active from receiving a message until its next send
    spans = {p: [] for p in parts}
    for i, m in enumerate(msgs):
        src, dst, y = m[0], m[1], ys[i]
        nxt = next((ys[j] for j in range(i + 1, n) if msgs[j][0] == dst), y + 14)
        end = y + 32 if src == dst else max(nxt, y + 14) + 8
        spans[dst].append((y - 6, end))
        # a caller stays active until the reply to that call comes back
        if src != dst and not (len(m) > 3 and m[3] == "r"):
            back = next((ys[j] for j in range(i + 1, n) if msgs[j][0] == dst and msgs[j][1] == src
                         and len(msgs[j]) > 3 and msgs[j][3] == "r"), None)
            if back:
                spans[src].append((y - 6, back + 8))
        if not any(a <= y <= b for a, b in spans[src]):
            spans[src].append((y - 10, y + 10))
    for p, iv in spans.items():
        iv.sort()
        merged = []
        for a, b in iv:
            if merged and a <= merged[-1][1] + STEP:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        for a, b in merged:
            d.activation(x[p], a, b)

    for f in frags:
        op, guard, i1, i2, else_at, else_guard = f
        involved = {m[0] for m in msgs[i1:i2 + 1]} | {m[1] for m in msgs[i1:i2 + 1]}
        xs = [x[p] for p in involved]
        fx1, fx2 = min(xs) - 70, max(xs) + 85
        fy1, fy2 = ys[i1] - 44, ys[i2] + 24
        d.vertex(op, fx1, fy1, fx2 - fx1, fy2 - fy1,
                 "shape=umlFrame;whiteSpace=wrap;html=1;width=44;height=20;fillColor=none;fontStyle=1;")
        d.text(f"[{guard}]", fx1 + 48, fy1 + 1, 220, 18, align="left", extra="fontStyle=2;")
        if else_at is not None:
            ey = ys[else_at] - 30
            d.edge(None, None, "endArrow=none;dashed=1;html=1;", src_pt=(fx1, ey), tgt_pt=(fx2, ey))
            d.text(f"[{else_guard}]", fx1 + 6, ey + 1, 220, 18, align="left", extra="fontStyle=2;")

    for i, m in enumerate(msgs):
        s, t, label = m[0], m[1], m[2]
        reply = len(m) > 3 and m[3] == "r"
        text = f"{i + 1} : {label}"
        if s == t:
            d.self_msg(x[s] + 5, ys[i], text)
        else:
            off = 5 if x[t] > x[s] else -5
            d.msg(x[s] + off, x[t] - off, ys[i], text, dashed=reply)
    return d


def sd_ingest():
    parts = ["Bank", "Mail Provider", "Tally Inbox", "Scheduler", "Tally API", "Secret Detector", "Alert Parser", "Ledger"]
    msgs = [
        ("Bank", "Mail Provider", "sendAlertEmail()"),
        ("Mail Provider", "Tally Inbox", "forwardIfFilterMatches()"),
        ("Scheduler", "Tally API", "pollInbox(cronSecret)"),
        ("Tally API", "Tally Inbox", "fetchMessages()"),
        ("Tally Inbox", "Tally API", "rawMessages()", "r"),
        ("Tally API", "Tally API", "checkTokenSenderDkim()"),
        ("Tally API", "Secret Detector", "screen(subject, body)"),
        ("Secret Detector", "Tally API", "secretSuspected()", "r"),
        ("Tally API", "Tally API", "discardAndCount()"),
        ("Secret Detector", "Tally API", "clean()", "r"),
        ("Tally API", "Alert Parser", "parse(sender, body)"),
        ("Alert Parser", "Tally API", "parsedAlert()", "r"),
        ("Tally API", "Ledger", "recordTransaction(alert)"),
        ("Ledger", "Ledger", "resolveCounterparty()"),
        ("Ledger", "Ledger", "pairOwnTransfer()"),
        ("Ledger", "Tally API", "transactionPosted()", "r"),
        ("Tally API", "Tally Inbox", "deleteMessage()"),
        ("Tally API", "Scheduler", "pollSummary()", "r"),
    ]
    frags = [("alt", "secret suspected", 7, 9, 9, "clean")]
    return sequence("SD-01 Ingest Alert Email", "SD-01 Ingest Alert Email", parts, msgs, frags)


def sd_review():
    parts = ["Student User", "Web Client", "Tally API", "Suggestion Model", "Ledger"]
    msgs = [
        ("Student User", "Web Client", "openReviewInbox()"),
        ("Web Client", "Tally API", "getPendingTransactions()"),
        ("Tally API", "Ledger", "fetchPending()"),
        ("Ledger", "Tally API", "pendingList()", "r"),
        ("Tally API", "Suggestion Model", "suggest(parsedFields)"),
        ("Suggestion Model", "Tally API", "proposal()", "r"),
        ("Tally API", "Tally API", "validateProposal()"),
        ("Tally API", "Web Client", "pendingWithSuggestions()", "r"),
        ("Web Client", "Student User", "displayReviewInbox()"),
        ("Student User", "Web Client", "acceptSuggestion()"),
        ("Web Client", "Tally API", "assign(txn, intent, pot)"),
        ("Tally API", "Ledger", "postAssignment()"),
        ("Ledger", "Ledger", "checkInvariant()"),
        ("Ledger", "Tally API", "assigned()", "r"),
        ("Tally API", "Web Client", "updatedBalances()", "r"),
        ("Web Client", "Student User", "displayNewPotBalance()"),
    ]
    return sequence("SD-02 Review and Assign Transaction", "SD-02 Review and Assign Transaction", parts, msgs)


def sd_protected():
    parts = ["Student User", "Web Client", "Tally API", "Ledger"]
    msgs = [
        ("Student User", "Web Client", "requestMove(amount, from, to)"),
        ("Web Client", "Tally API", "reallocate(from, to, amount)"),
        ("Tally API", "Ledger", "reallocate()"),
        ("Ledger", "Ledger", "checkProtected()"),
        ("Ledger", "Tally API", "confirmationRequired(balanceAfter)", "r"),
        ("Tally API", "Web Client", "409 confirmationRequired()", "r"),
        ("Web Client", "Student User", "showConfirmDialog()"),
        ("Student User", "Web Client", "confirm()"),
        ("Web Client", "Tally API", "reallocate(confirm = true)"),
        ("Tally API", "Ledger", "reallocate(confirmed)"),
        ("Ledger", "Ledger", "postReallocation()"),
        ("Ledger", "Tally API", "entryPosted()", "r"),
        ("Tally API", "Web Client", "updatedBalances()", "r"),
        ("Web Client", "Student User", "displayBalances()"),
    ]
    frags = [("opt", "pot is protected", 4, 8, None, None)]
    return sequence("SD-03 Move Money Out of a Protected Pot", "SD-03 Move Money Out of a Protected Pot",
                    parts, msgs, frags)


if __name__ == "__main__":
    sd_ingest().save("out/03-sequence-ingest-alert.drawio")
    sd_review().save("out/04-sequence-review-assign.drawio")
    sd_protected().save("out/05-sequence-protected-pot.drawio")
