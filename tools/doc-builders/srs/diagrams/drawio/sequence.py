"""Sequence diagrams in the course style: interaction frame, box heads with dotted lifelines,
activation bars, numbered messages ("3 : parse()"), optional alt/opt fragments.

Message kinds (4th tuple item), drawn in standard UML notation and explained in a legend:
  's' (default) synchronous call: solid line, filled arrowhead; the caller waits for the return
  'a' asynchronous message: solid line, open arrowhead; the sender carries on without waiting
  'r' return: dashed line, open arrowhead, labelled with the value that comes back"""
from dio import Diagram

GAP, STEP, TOP, HEAD_W = 165, 38, 70, 128


def sequence(name, title, parts, msgs, frags=(), widths=None, legend=True):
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
    height = y + 50 + (64 if legend else 0)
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
        if src != dst and len(m) > 3 and m[3] == "a":
            pass  # asynchronous: the sender does not wait, so it stays active only briefly
        elif src != dst and not (len(m) > 3 and m[3] == "r"):
            back = next((ys[j] for j in range(i + 1, n) if msgs[j][0] == dst and msgs[j][1] == src
                         and len(msgs[j]) > 3 and msgs[j][3] == "r"), None)
            if back:
                spans[src].append((y - 6, back + 8))
                # the callee stays active until it sends that reply, so its bar is one piece
                spans[dst].append((y - 6, back + 8))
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
        kind = m[3] if len(m) > 3 else "s"
        text = f"{i + 1} : {label}"
        if s == t:
            d.self_msg(x[s] + 5, ys[i], text)
        else:
            off = 5 if x[t] > x[s] else -5
            d.msg(x[s] + off, x[t] - off, ys[i], text, kind=kind)
    if legend:
        lx, ly = 30, height - 50
        d.vertex("", lx - 10, ly - 14, 760, 52, "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#999999;")
        for k, (kind, label) in enumerate([("s", "synchronous call (caller waits)"),
                                           ("a", "asynchronous message (no wait)"),
                                           ("r", "return value")]):
            x0 = lx + k * 250
            d.msg(x0, x0 + 50, ly + 8, "", kind=kind)
            d.text(label, x0 + 56, ly - 2, 190, 20, align="left", extra="fontSize=11;")
    return d



def sd_ingest():
    """Asynchronous process: nobody waits on a bank alert; the scheduler picks it up later."""
    parts = ["Bank", "Mail Provider", "Tally Inbox", "Scheduler", "Tally API", "Secret Detector", "Alert Parser", "Ledger"]
    msgs = [
        ("Bank", "Mail Provider", "sendAlertEmail(alert)", "a"),
        ("Mail Provider", "Tally Inbox", "forward(alert)", "a"),
        ("Scheduler", "Tally API", "pollInbox(cronSecret)"),
        ("Tally API", "Tally Inbox", "fetchMessages()"),
        ("Tally Inbox", "Tally API", "emails : RawEmail[]", "r"),
        ("Tally API", "Tally API", "checkToken(token) : Forwarding"),
        ("Tally API", "Tally API", "checkInbox(forwardedFor) : status"),
        ("Tally API", "Tally API", "holdForApproval(inbox); notifyUser()"),
        ("Tally API", "Tally API", "verifySender(sender, dkim) : bool"),
        ("Tally API", "Secret Detector", "screen(subject, body)"),
        ("Secret Detector", "Tally API", "verdict = SECRET", "r"),
        ("Tally API", "Tally API", "discardAndCount()"),
        ("Secret Detector", "Tally API", "verdict = CLEAN", "r"),
        ("Tally API", "Alert Parser", "parse(sender, subject, body)"),
        ("Alert Parser", "Tally API", "alert : ParsedAlert", "r"),
        ("Tally API", "Ledger", "recordTransaction(alert)"),
        ("Ledger", "Ledger", "pairOwnTransfer(txn) : Transaction"),
        ("Ledger", "Tally API", "txn : Transaction", "r"),
        ("Tally API", "Tally Inbox", "deleteMessage(uid)", "a"),
        ("Tally API", "Scheduler", "summary : PollResult", "r"),
    ]
    frags = [("alt", "new inbox / not yet approved", 7, 8, 8, "inbox approved"),
             ("alt", "secret suspected", 10, 12, 12, "clean")]
    return sequence("SD-01 Ingest Alert Email", "SD-01 Ingest Alert Email (asynchronous)", parts, msgs, frags)


def sd_review():
    """Synchronous process: the user waits on every step."""
    parts = ["Student User", "Web Client", "Tally API", "Suggestion Model", "Ledger"]
    msgs = [
        ("Student User", "Web Client", "openReview()"),
        ("Web Client", "Tally API", "getReview()"),
        ("Tally API", "Ledger", "fetchPending(userId)"),
        ("Ledger", "Tally API", "pending : Transaction[]", "r"),
        ("Tally API", "Suggestion Model", "suggest(txn)"),
        ("Suggestion Model", "Tally API", "suggestion : Suggestion", "r"),
        ("Tally API", "Web Client", "items : ReviewItem[]", "r"),
        ("Web Client", "Student User", "review list", "r"),
        ("Student User", "Web Client", "acceptSuggestion(potId)"),
        ("Web Client", "Tally API", "assign(txnId, intent, potId)"),
        ("Tally API", "Ledger", "assignTransaction(txn, potId)"),
        ("Ledger", "Ledger", "checkPotsCover(pot, amount) : bool"),
        ("Ledger", "Ledger", "checkInvariant() : bool"),
        ("Ledger", "Tally API", "txn : Transaction", "r"),
        ("Tally API", "Web Client", "balances : Balances", "r"),
        ("Web Client", "Student User", "updated pot balance", "r"),
    ]
    return sequence("SD-02 Review and Assign Transaction", "SD-02 Review and Assign Transaction (synchronous)",
                    parts, msgs)


def sd_protected():
    """Synchronous process with an opt fragment for the confirmation round trip."""
    parts = ["Student User", "Web Client", "Tally API", "Ledger"]
    msgs = [
        ("Student User", "Web Client", "requestMove(amount, from, to)"),
        ("Web Client", "Tally API", "reallocate(from, to, amount)"),
        ("Tally API", "Ledger", "reallocate(from, to, amount)"),
        ("Ledger", "Ledger", "isProtected(from) : bool"),
        ("Ledger", "Tally API", "result = CONFIRM_REQUIRED, balanceAfter", "r"),
        ("Tally API", "Web Client", "409 Conflict : ConfirmRequired", "r"),
        ("Web Client", "Student User", "confirmation dialog", "r"),
        ("Student User", "Web Client", "confirm()"),
        ("Web Client", "Tally API", "reallocate(from, to, amount, confirm=true)"),
        ("Tally API", "Ledger", "reallocate(confirmed)"),
        ("Ledger", "Ledger", "postReallocation() : JournalEntry"),
        ("Ledger", "Tally API", "entry : JournalEntry", "r"),
        ("Tally API", "Web Client", "balances : Balances", "r"),
        ("Web Client", "Student User", "updated balances", "r"),
    ]
    frags = [("opt", "pot is protected", 4, 8, None, None)]
    return sequence("SD-03 Move Money Out of a Protected Pot",
                    "SD-03 Move Money Out of a Protected Pot (synchronous)", parts, msgs, frags)


def sd_loan_sync():
    """Mixed: recording the repayment is synchronous for Hamza; reaching Hassan is asynchronous."""
    parts = ["User A", "Web Client A", "Tally API", "Peer Sync", "Web Client B", "User B"]
    msgs = [
        ("User A", "Web Client A", "recordRepayment(loan, amount)"),
        ("Web Client A", "Tally API", "createPayment(loanId, amount, account)"),
        ("Tally API", "Tally API", "postRepayment() : LoanPayment"),
        ("Tally API", "Peer Sync", "push(userA)", "a"),
        ("Tally API", "Web Client A", "201 Created : payment, review = waiting", "r"),
        ("Web Client A", "User A", "Waiting for B to confirm", "r"),
        ("Peer Sync", "Peer Sync", "mirrorPayment(review = confirm)"),
        ("User B", "Web Client B", "openLoans()"),
        ("Web Client B", "Tally API", "getLoans()"),
        ("Tally API", "Web Client B", "loans : Loan[] (1 to review)", "r"),
        ("Web Client B", "User B", "To review: A paid you", "r"),
        ("User B", "Web Client B", "confirm()"),
        ("Web Client B", "Tally API", "confirmPayment(paymentId)"),
        ("Tally API", "Peer Sync", "push(userB)", "a"),
        ("Tally API", "Web Client B", "payment : LoanPayment (confirmed)", "r"),
        ("Peer Sync", "Peer Sync", "markConfirmed(A's payment)"),
    ]
    return sequence("SD-04 Repayment Reaches a Paired Friend",
                    "SD-04 Repayment Reaches a Paired Friend (synchronous + asynchronous)", parts, msgs)


if __name__ == "__main__":
    sd_ingest().save("out/03-sequence-ingest-alert.drawio")
    sd_review().save("out/04-sequence-review-assign.drawio")
    sd_protected().save("out/05-sequence-protected-pot.drawio")
    sd_loan_sync().save("out/13-sequence-loan-sync.drawio")
