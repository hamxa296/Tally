"""Sequence diagrams in the course style: interaction frame, box heads with dotted lifelines,
activation bars, numbered messages ("3 : parse()"), optional alt/opt fragments.

Message kinds (4th tuple item), drawn in standard UML notation and explained in a legend:
  's' (default) synchronous call: solid line, filled arrowhead; the caller waits for the return
  'a' asynchronous message: solid line, open arrowhead; the sender carries on without waiting
  'r' return: dashed line, open arrowhead, labelled with the value that comes back
  'c' «create»: the new object's head is drawn where the message arrives (SE week 9-10 notation)

Lifelines follow the week 9-10 lecture: [instance]:Class with its role in brackets
(Boundary, Control, Entity, Active Object), and human actors drawn as stick figures."""
from dio import Diagram

GAP, STEP, TOP, HEAD_W = 165, 38, 70, 128


def sequence(name, title, parts, msgs, frags=(), widths=None, legend=True, actors=()):
    """parts: participant names. msgs: (src, dst, label) or (p, p, label) for a self-call;
    a 4th item 'r' marks a reply. frags: (op, guard, first_msg, last_msg, else_at, else_guard)."""
    n = len(msgs)
    starts = {f[2] for f in frags}
    elses = {f[4] for f in frags if f[4] is not None}
    ends = {f[3] for f in frags}
    ys, y = [], TOP + 50
    for i, m in enumerate(msgs):
        y += sum(26 + (f[6] if len(f) > 6 else 0) for f in frags if f[2] == i)
        if len(m) > 3 and m[3] == "c":
            y += 20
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
    created = {m[1]: ys[i] for i, m in enumerate(msgs) if len(m) > 3 and m[3] == "c"}
    for i, p in enumerate(parts):
        cx = 40 + HEAD_W // 2 + i * GAP
        x[p] = cx
        label = p.replace(" (", "<br>(")
        if p in actors:
            d.vertex(p, cx - 15, TOP - 30, 30, height - TOP + 10,
                     "shape=umlLifeline;participant=umlActor;perimeter=lifelinePerimeter;whiteSpace=nowrap;html=1;"
                     "container=0;collapsible=0;recursiveResize=0;verticalAlign=top;spacingTop=40;outlineConnect=0;"
                     "size=40;fontStyle=1;fillColor=#ffffff;strokeColor=#000000;")
        else:
            top = created[p] - 20 if p in created else TOP - 30
            d.lifeline(label, cx - HEAD_W // 2, top, HEAD_W, height - top - 20)

    # activation intervals: a participant is active from receiving a message until its next send
    spans = {p: [] for p in parts}
    for i, m in enumerate(msgs):
        src, dst, y = m[0], m[1], ys[i]
        if len(m) > 3 and m[3] == "c":
            continue  # the new object's head sits on the message; no activation needed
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
        op, guard, i1, i2, else_at, else_guard = f[:6]
        pad = f[6] if len(f) > 6 else 0
        involved = {m[0] for m in msgs[i1:i2 + 1]} | {m[1] for m in msgs[i1:i2 + 1]}
        xs = [x[p] for p in involved]
        fx1, fx2 = min(xs) - 70 - pad, max(xs) + 85 + pad
        fy1, fy2 = ys[i1] - 44 - pad, ys[i2] + 24 + pad // 2
        if any(m[0] == m[1] and x[m[0]] >= max(xs) for m in msgs[i1:i2 + 1]):
            fx2 += 190  # keep self-call labels inside the frame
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
        if kind == "c":
            d.msg(x[s] + 5, x[t] - HEAD_W // 2, ys[i], f"{i + 1} : «create»", kind="a")
        elif s == t:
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
    B, MP, IN, SC = "Bank", ":MailProvider", ":TallyInbox (Boundary)", ":Scheduler (Active Object)"
    MB, AP, LG, TX = ":Mailbox (Control)", ":AlertParser (Control)", ":Ledger (Control)", "txn:Transaction (Entity)"
    parts = [B, MP, IN, SC, MB, AP, LG, TX]
    msgs = [
        (B, MP, "sendAlertEmail(alert)", "a"),
        (MP, IN, "forward(alert)", "a"),
        (SC, MB, "poll(cronSecret)"),
        (MB, IN, "fetchMessages()"),
        (IN, MB, "emails : RawEmail[]", "r"),
        (MB, MB, "checkToken(token) : Forwarding"),
        (MB, MB, "checkInbox(forwardedFor) : status"),
        (MB, MB, "holdForApproval(inbox); notifyUser()"),
        (MB, MB, "verifySender(sender, dkim) : bool"),
        (MB, AP, "parse(sender, subject, body)"),
        (AP, MB, "Sensitive", "r"),
        (MB, MB, "discardAndCount()"),
        (AP, MB, "alert : ParsedAlert", "r"),
        (MB, LG, "postAlert(alert)"),
        (LG, LG, "matchAccount(alert) : Account"),
        (LG, TX, "(account, amount, direction)", "c"),
        (LG, LG, "pairOwnTransfer(txn)"),
        (LG, MB, "txn : Transaction", "r"),
        (MB, IN, "deleteMessage(uid)", "a"),
        (MB, SC, "summary : PollResult", "r"),
    ]
    frags = [("loop", "for each fetched email", 5, 18, None, None, 26),
             ("alt", "new inbox / not yet approved", 7, 8, 8, "inbox approved"),
             ("alt", "one-time code or password found", 10, 12, 12, "clean alert")]
    return sequence("SD-01 Ingest Alert Email", "SD-01 Ingest Alert Email (asynchronous)", parts, msgs, frags,
                    actors=(B,))


def sd_review():
    """Synchronous process: the user waits on every step."""
    U, UI, RC = "Student", ":ReviewPage (Boundary)", ":ReviewController (Control)"
    SG, LG = ":Suggester (Control)", ":Ledger (Control)"
    parts = [U, UI, RC, SG, LG]
    msgs = [
        (U, UI, "openReview()"),
        (UI, RC, "getReview()"),
        (RC, LG, "fetchPending(userId)"),
        (LG, RC, "pending : Transaction[]", "r"),
        (RC, SG, "suggest(txn)"),
        (SG, RC, "suggestion : Suggestion", "r"),
        (RC, UI, "items : ReviewItem[]", "r"),
        (UI, U, "next payment to review", "r"),
        (U, UI, "acceptSuggestion(potId)"),
        (UI, RC, "assign(txnId, intent, potId)"),
        (RC, LG, "assignTransaction(txn, potId)"),
        (LG, LG, "checkPotsCover(pot, amount) : bool"),
        (LG, LG, "checkInvariant() : bool"),
        (LG, RC, "txn : Transaction", "r"),
        (RC, UI, "balances : Balances", "r"),
        (UI, U, "updated pot balance", "r"),
    ]
    frags = [("loop", "for each pending transaction", 4, 5, None, None)]
    return sequence("SD-02 Review and Assign Transaction", "SD-02 Review and Assign Transaction (synchronous)",
                    parts, msgs, frags, actors=(U,))


def sd_protected():
    """Synchronous process with an opt fragment for the confirmation round trip."""
    U, UI, MC, LG = "Student", ":PotsPage (Boundary)", ":MoneyController (Control)", ":Ledger (Control)"
    JE = "entry:JournalEntry (Entity)"
    parts = [U, UI, MC, LG, JE]
    msgs = [
        (U, UI, "requestMove(amount, from, to)"),
        (UI, MC, "reallocate(from, to, amount)"),
        (MC, LG, "reallocate(from, to, amount)"),
        (LG, LG, "isProtected(from) : bool"),
        (LG, MC, "result = CONFIRM_REQUIRED, balanceAfter", "r"),
        (MC, UI, "409 Conflict : ConfirmRequired", "r"),
        (UI, U, "confirmation dialog", "r"),
        (U, UI, "confirm()"),
        (UI, MC, "reallocate(from, to, amount, confirm=true)"),
        (MC, LG, "reallocate(confirmed)"),
        (LG, JE, "(reallocation, from, to, amount)", "c"),
        (LG, MC, "entry : JournalEntry", "r"),
        (MC, UI, "balances : Balances", "r"),
        (UI, U, "updated balances", "r"),
    ]
    frags = [("opt", "pot is protected", 4, 8, None, None)]
    return sequence("SD-03 Move Money Out of a Protected Pot",
                    "SD-03 Move Money Out of a Protected Pot (synchronous)", parts, msgs, frags, actors=(U,))


def sd_loan_sync():
    """Mixed: recording the repayment is synchronous for user A; reaching user B is asynchronous."""
    A, UA, LC, PS = "User A", "a:LoansPage (Boundary)", ":LoansController (Control)", ":PeerSync (Control)"
    UB, B = "b:LoansPage (Boundary)", "User B"
    parts = [A, UA, LC, PS, UB, B]
    msgs = [
        (A, UA, "recordRepayment(loan, amount)"),
        (UA, LC, "createPayment(loanId, amount, account)"),
        (LC, LC, "postRepayment() : LoanPayment"),
        (LC, PS, "push(userA)", "a"),
        (LC, UA, "201 Created : payment, review = waiting", "r"),
        (UA, A, "Waiting for B to confirm", "r"),
        (PS, PS, "mirrorPayment(review = confirm)"),
        (B, UB, "openLoans()"),
        (UB, LC, "getLoans()"),
        (LC, UB, "loans : Loan[] (1 to review)", "r"),
        (UB, B, "To review: A paid you", "r"),
        (B, UB, "confirm()"),
        (UB, LC, "confirmPayment(paymentId)"),
        (LC, PS, "push(userB)", "a"),
        (LC, UB, "payment : LoanPayment (confirmed)", "r"),
        (PS, PS, "markConfirmed(A's payment)"),
    ]
    return sequence("SD-04 Repayment Reaches a Paired Friend",
                    "SD-04 Repayment Reaches a Paired Friend (synchronous + asynchronous)", parts, msgs,
                    actors=(A, B))


if __name__ == "__main__":
    sd_ingest().save("out/03-sequence-ingest-alert.drawio")
    sd_review().save("out/04-sequence-review-assign.drawio")
    sd_protected().save("out/05-sequence-protected-pot.drawio")
    sd_loan_sync().save("out/13-sequence-loan-sync.drawio")
