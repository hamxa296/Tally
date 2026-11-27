"""Class diagram (data view), communication diagrams, state diagram."""
from dio import Diagram

ASSOC = "endArrow=none;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
COMPOSE = "endArrow=none;startArrow=diamondThin;startFill=1;startSize=16;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
REALIZE = "endArrow=block;endFill=0;dashed=1;endSize=12;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;"


def class_diagram():
    """B.2a: ledger and ingestion (backend/app/models.py). Planning, loans, labels, inboxes and
    notifications are in class_diagram_planning()."""
    d = Diagram("Class Diagram", 1580, 960)
    d.frame("<b>class</b> Tally Domain Model: Ledger and Alert Parsing", 10, 10, 1560, 940, tab_w=380)
    C = {}
    C["User"] = d.uml_class("User", ["-email", "-passwordHash", "-fullName", "-llmOptIn", "-sortMode",
                                     "-incomeDay", "-securityDiscards"],
                            ["+register()", "+logIn()", "+deleteMyData()"], 60, 60)
    C["Account"] = d.uml_class("Account", ["-name", "-kind", "-institution", "-identifier", "-archived"],
                               ["+balance()", "+reconcile()", "+archive()"], 420, 60)
    C["Pot"] = d.uml_class("Pot", ["-name", "-kind", "-protected", "-archived"],
                           ["+balance()", "+reallocate()", "+protect()"], 60, 420)
    C["Transaction"] = d.uml_class("Transaction", ["-amount", "-fee", "-direction", "-occurredAt", "-source",
                                                   "-externalRef", "-fingerprint", "-category",
                                                   "-status (pending, assigned, discarded)",
                                                   "-intent", "-autoSorted"],
                                   ["+assign()", "+unassign()", "+reassign()", "+split()", "+discard()",
                                    "+restore()"], 780, 60, w=240)
    C["JournalEntry"] = d.uml_class("JournalEntry", ["-operationId", "-kind", "-actor", "-effectiveAt"],
                                    ["+post()", "+reverse()"], 780, 560, w=200)
    C["Posting"] = d.uml_class("Posting", ["-amount (signed)"], [], 420, 600)
    C["Counterparty"] = d.uml_class("Counterparty", ["-displayName", "-kind", "-institution",
                                                     "-accountLastDigits", "-isSelf", "-notes"],
                                    ["+rename()", "+markAsSelf()", "+merge()"], 1160, 60)
    C["ReviewItem"] = d.uml_class("ReviewItem", ["-reason", "-detail (redacted)", "-resolved"],
                                  ["+resolve()"], 60, 800)
    C["Reconciliation"] = d.uml_class("Reconciliation", ["-asOf", "-confirmedBalance", "-recordedBalance"],
                                      ["+adjust()"], 420, 360)
    C["AccountMove"] = d.uml_class("AccountMove", ["-amount", "-doneAt"], ["+markDone()"], 420, 790)
    C["AlertParser"] = d.uml_class("AlertParser", [], ["+matches(sender)", "+parse(subject, body)"],
                                   1180, 560, stereotype="interface")
    xs = [930, 1060, 1190, 1320, 1450]
    for key, name, x in zip(("Meezan", "NayaPay", "Askari", "HBL", "Easypaisa"),
                            ("MeezanParser", "NayaPayParser", "AskariParser", "HBLParser", "EasypaisaParser"), xs):
        C[key] = d.uml_class(name, ["-senders"], ["+parse()"], x, 820, w=115)

    def link(a, b, la, lb, role="", style=ASSOC, oa=(14, -10), ob=(-14, -10), **kw):
        d.edge(C[a], C[b], style, role, labels=[(-1, la, *oa), (1, lb, *ob)], **kw)

    DOWN_A, DOWN_B = (12, 12), (14, -12)
    link("User", "Account", "1", "0..*", "owns")
    link("User", "Pot", "1", "0..*", "owns", oa=DOWN_A, ob=DOWN_B)
    link("User", "ReviewItem", "1", "0..*", "has", style=ASSOC + "exitX=0;exitY=0.85;entryX=0;entryY=0.5;",
         points=[(30, 235), (30, 850)], oa=(-12, -10))
    link("Account", "Transaction", "1", "0..*", "records")
    link("Counterparty", "Transaction", "0..1", "0..*", "party to", oa=(-18, -10), ob=(18, -10))
    link("Account", "Reconciliation", "1", "0..*", "checked by", oa=DOWN_A, ob=DOWN_B)
    link("Transaction", "JournalEntry", "1", "1..*", "posted by", oa=DOWN_A, ob=DOWN_B,
         style=ASSOC + "exitX=0.4;exitY=1;entryX=0.5;entryY=0;")
    link("JournalEntry", "Posting", "1", "2..*", "", style=COMPOSE, oa=(-24, -12), ob=(16, -10))
    link("Account", "Posting", "0..1", "0..*", "",
         style=ASSOC + "exitX=0;exitY=0.85;entryX=0.15;entryY=0;",
         points=[(395, 205), (395, 570), (448, 570)], oa=(-18, -10), ob=(14, -12))
    link("Pot", "Posting", "0..1", "0..*", style=ASSOC + "entryX=0;entryY=0.75;")
    link("Pot", "Account", "0..*", "0..1", "kept in", style=ASSOC + "exitX=1;exitY=0.2;entryX=0.15;entryY=1;",
         points=[(330, 450), (330, 290), (448, 290)], oa=(16, -10), ob=(-14, 14))
    link("Account", "AccountMove", "1", "0..*", "from / to",
         style=ASSOC + "exitX=1;exitY=0.9;entryX=1;entryY=0.5;", points=[(720, 215), (720, 832)],
         oa=(14, 10), ob=(14, -10))
    link("User", "Counterparty", "1", "0..*", "knows", points=[(155, 40), (1255, 40)])
    d.edge(C["Transaction"], C["Transaction"], ASSOC + "exitX=1;exitY=0.72;entryX=1;entryY=0.9;",
           "", points=[(1060, 318), (1060, 360)],
           labels=[(-1, "0..1", 14, -8), (1, "0..*", 14, 8)])
    d.text("paired with /<br>part of (split)", 1066, 324, 100, 32, align="left")
    for p in ("Meezan", "NayaPay", "Askari", "HBL", "Easypaisa"):
        d.edge(C[p], C["AlertParser"], REALIZE + "exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
    d.edge(C["AlertParser"], C["Transaction"], "endArrow=open;dashed=1;html=1;endSize=10;rounded=0;"
                                               "edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
                                               "exitX=0.5;exitY=0;entryX=0.85;entryY=1;",
           "«create»", points=[(1275, 500), (984, 500)])
    return d


def class_diagram_planning():
    """B.2b: planning, loans, labels, linked inboxes and notifications. User, Transaction and Pot are the
    classes of B.2a, shown here with their compartments suppressed."""
    d = Diagram("Class Diagram (planning)", 1580, 1000)
    d.frame("<b>class</b> Tally Domain Model: Planning, Loans, Inboxes and Notifications", 10, 10, 1560, 980,
            tab_w=520)
    C = {}
    ref = lambda name, x, y, w=150: d.box(f"<b>{name}</b>", x, y, w, 40, "")
    C["User"] = ref("User", 640, 120)
    C["Transaction"] = ref("Transaction", 640, 560)
    C["Pot"] = ref("Pot", 1180, 500, w=200)
    C["Rule"] = d.uml_class("Rule", ["-priority", "-enabled", "-counterpartyText", "-direction",
                                     "-minAmount", "-maxAmount", "-intent", "-timesApplied"],
                            ["+matches(txn)", "+apply(txn)"], 330, 120)
    C["Label"] = d.uml_class("Label", ["-name", "-color", "-archived"], ["+rename()", "+archive()"], 330, 380)
    C["Commitment"] = d.uml_class("Commitment", ["-name", "-amount", "-dueDate", "-repeat", "-done"],
                                  ["+markPaid()"], 900, 120)
    C["SpendingLimit"] = d.uml_class("SpendingLimit", ["-period (day, week, month)", "-amount"],
                                     ["+level(spent)"], 1180, 120, w=200)
    C["Person"] = d.uml_class("Person", ["-name", "-pairToken"], ["+link()", "+unlink()"], 40, 600, w=170)
    C["Loan"] = d.uml_class("Loan", ["-direction (lent, borrowed)", "-kind (loan, claim)", "-principal",
                                     "-startedAt", "-dueAt", "-note", "-shared"],
                            ["+outstanding()", "+settle()"], 330, 600, w=210)
    C["LoanPayment"] = d.uml_class("LoanPayment", ["-amount", "-paidAt", "-note"], [], 330, 860, w=210)
    C["AlertLog"] = d.uml_class("AlertLog", ["-receivedAt", "-sender", "-outcome"], [], 900, 540)
    C["Forwarding"] = d.uml_class("Forwarding", ["-token", "-status", "-lastAlertAt"],
                                  ["+address()", "+regenerate()"], 900, 780)
    C["ForwardingSource"] = d.uml_class("ForwardingSource", ["-address", "-provider", "-status",
                                                             "-lastAlertAt"],
                                        ["+approve()", "+block()", "+remove()"], 1180, 780, w=200)
    C["Notification"] = d.uml_class("Notification", ["-kind", "-title", "-link", "-readAt"],
                                    ["+markRead()"], 1410, 300, w=130)
    C["PushSubscription"] = d.uml_class("PushSubscription", ["-endpoint", "-device"], ["+send()"],
                                        1410, 540, w=130)

    def link(a, b, la, lb, role="", style=ASSOC, oa=(14, -10), ob=(-14, -10), **kw):
        d.edge(C[a], C[b], style, role, labels=[(-1, la, *oa), (1, lb, *ob)], **kw)

    # around User
    link("User", "Rule", "1", "0..*", "owns", style=ASSOC + "exitX=0;exitY=0.5;entryX=1;entryY=0.1;",
         oa=(-12, -10), ob=(14, -10))
    link("User", "Commitment", "1", "0..*", "plans", style=ASSOC + "exitX=1;exitY=0.3;entryX=0;entryY=0.08;",
         oa=(12, -10), ob=(-14, -10))
    link("User", "SpendingLimit", "1", "0..*", "", style=ASSOC + "exitX=0.55;exitY=0;entryX=0.5;entryY=0;",
         points=[(722, 72), (1280, 72)], oa=(12, -8), ob=(14, -10))
    link("User", "Notification", "1", "0..*", "", style=ASSOC + "exitX=0.75;exitY=0;entryX=0.5;entryY=0;",
         points=[(752, 86), (1475, 86)], oa=(12, -8), ob=(14, -10))
    link("User", "PushSubscription", "1", "0..10", "", style=ASSOC + "exitX=0.95;exitY=0;entryX=1;entryY=0.5;",
         points=[(782, 58), (1556, 58), (1556, 585)], oa=(12, -8), ob=(14, -10))
    link("User", "Person", "1", "0..*", "knows", style=ASSOC + "exitX=0.15;exitY=0;entryX=0.5;entryY=0;",
         points=[(662, 58), (125, 58)], oa=(-12, -8), ob=(14, -12))
    link("User", "Label", "1", "0..*", "owns", style=ASSOC + "exitX=0.2;exitY=1;entryX=1;entryY=0.3;",
         points=[(670, 412)], oa=(12, 14), ob=(14, -10))
    link("User", "AlertLog", "1", "0..*", "", style=ASSOC + "exitX=1;exitY=0.8;entryX=0.2;entryY=0;",
         points=[(860, 152), (860, 500), (938, 500)], oa=(12, -10), ob=(-12, -12))
    d.text("receives<br>through", 836, 700, 70, 32, align="left")
    link("User", "Forwarding", "1", "0..1", "",
         style=ASSOC + "exitX=1;exitY=1;entryX=0;entryY=0.3;", points=[(830, 160), (830, 815)],
         oa=(12, 12), ob=(-14, -10))
    # planning
    link("Transaction", "Label", "0..*", "0..1", "labelled", style=ASSOC + "exitX=0.2;exitY=0;entryX=0.5;entryY=1;",
         points=[(670, 520), (425, 520)], oa=(-14, -10), ob=(14, 14))
    link("Rule", "Pot", "0..*", "0..1", "sorts into", style=ASSOC + "exitX=1;exitY=0.92;entryX=0.2;entryY=0;",
         points=[(1220, 335)], oa=(14, -10), ob=(-14, -12))
    link("Commitment", "Pot", "0..*", "0..1", "reserved in", style=ASSOC + "exitX=0.8;exitY=1;entryX=0;entryY=0.5;",
         points=[(1052, 520)], oa=(14, 12), ob=(-14, -10))
    link("SpendingLimit", "Pot", "0..*", "0..1", "on", style=ASSOC + "exitX=0.7;exitY=1;entryX=0.7;entryY=0;",
         oa=(14, 12), ob=(14, -12))
    # loans
    link("Person", "Loan", "1", "0..*", "has", style=ASSOC + "exitX=1;exitY=0.3;entryX=0;entryY=0.1;",
         oa=(12, -10), ob=(-14, -10))
    link("Loan", "LoanPayment", "1", "0..*", "", style=COMPOSE + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;",
         oa=(14, 14), ob=(14, -12))
    link("Loan", "Transaction", "0..1", "0..1", "recorded by", style=ASSOC + "exitX=1;exitY=0.05;entryX=0;entryY=0.5;",
         oa=(14, -10), ob=(-16, -10))
    link("LoanPayment", "Transaction", "0..*", "0..1", "paid by",
         style=ASSOC + "exitX=1;exitY=0.5;entryX=0.5;entryY=1;", points=[(715, 905)], oa=(14, -10), ob=(14, 14))
    # inboxes
    link("AlertLog", "Transaction", "0..*", "0..1", "added", style=ASSOC + "exitX=0;exitY=0.4;entryX=1;entryY=0.5;",
         oa=(-14, -10), ob=(14, -10))
    link("Forwarding", "ForwardingSource", "1", "0..*", "linked inboxes",
         style=ASSOC + "exitX=1;exitY=0.3;entryX=0;entryY=0.3;", oa=(12, -10), ob=(-14, 12))
    return d


def comm(name, title, objs, links):
    """objs: name -> (x, y). links: (a, b, [(n, label, direction)]); direction 'ab'/'ba'; a == b for a self link.
    The first message on a link goes above / left of it, the second below / right."""
    d = Diagram(name, 1000, 540)
    d.frame(f"<b>communication</b> {title}", 10, 10, 980, 520, tab_w=360)
    ids = {k: d.box(k, x, y, 150, 40, "fontStyle=1;shadow=1;") for k, (x, y) in objs.items()}
    centre = {k: (x + 75, y + 20) for k, (x, y) in objs.items()}
    ARROW = "endArrow=block;endFill=1;html=1;endSize=7;"
    for a, b, msgs in links:
        if a == b:   # self link: loop under the box, messages to its left
            x, y = objs[a]
            d.edge(None, None, "endArrow=none;html=1;rounded=0;", src_pt=(x + 60, y + 40),
                   tgt_pt=(x + 100, y + 40), points=[(x + 60, y + 72), (x + 100, y + 72)])
            d.edge(None, None, ARROW, src_pt=(x + 46, y + 56), tgt_pt=(x + 46, y + 78))
            for k, (num, label, _) in enumerate(msgs):
                d.text(f"{num} : {label}", x - 200, y + 62 + k * 18, 238, 18, align="right")
            continue
        d.edge(ids[a], ids[b], "endArrow=none;html=1;rounded=0;")
        (ax, ay), (bx, by) = centre[a], centre[b]
        mx, my = (ax + bx) / 2, (ay + by) / 2
        horizontal = abs(bx - ax) >= abs(by - ay)
        for k, (num, label, direction) in enumerate(msgs):
            sgn = 1 if direction == "ab" else -1
            side = -1 if k == 0 else 1
            if horizontal:
                dx = 28 * (1 if bx > ax else -1) * sgn
                yy = my + side * 14
                d.edge(None, None, ARROW, src_pt=(mx - dx, yy), tgt_pt=(mx + dx, yy))
                d.text(f"{num} : {label}", mx - 150, yy - 22 if side < 0 else yy + 4, 300, 18)
            else:
                dy = 22 * (1 if by > ay else -1) * sgn
                xx = mx + side * 14
                d.edge(None, None, ARROW, src_pt=(xx, my - dy), tgt_pt=(xx, my + dy))
                if side < 0:
                    d.text(f"{num} : {label}", xx - 268, my - 9, 260, 18, align="right")
                else:
                    d.text(f"{num} : {label}", xx + 8, my - 9, 260, 18, align="left")
    return d


def comm_affordability():
    objs = {"Student User": (60, 90), "Web Client": (420, 90), "Tally API": (420, 330), "Ledger": (780, 330)}
    links = [
        ("Student User", "Web Client", [(1, "checkAffordability(pot, amount)", "ab"), (6, "displayPreview()", "ba")]),
        ("Web Client", "Tally API", [(2, "previewSpend(pot, amount)", "ab"), (5, "preview (read-only)", "ba")]),
        ("Tally API", "Ledger", [(3, "balances()", "ab"), (4, "currentBalances", "ba")]),
    ]
    return comm("CD-01 Check Affordability", "CD-01 Check Affordability", objs, links)


def comm_reconcile():
    objs = {"Student User": (60, 90), "Web Client": (420, 90), "Tally API": (420, 330), "Ledger": (780, 330)}
    links = [
        ("Student User", "Web Client", [(1, "enterRealBalance(account, amount)", "ab"),
                                        (8, "displayDifference()", "ba")]),
        ("Web Client", "Tally API", [(2, "reconcile(account, balance)", "ab"), (7, "reconciliation", "ba")]),
        ("Tally API", "Ledger", [(3, "recordedBalanceAt(time)", "ab"), (6, "postAdjustment()", "ab")]),
        ("Tally API", "Tally API", [(4, "computeDifference()", None)]),
        ("Ledger", "Ledger", [(5, "checkInvariant()", None)]),
    ]
    return comm("CD-02 Reconcile Account", "CD-02 Reconcile Account", objs, links)


def state_diagram():
    d = Diagram("State Diagram", 1100, 860)
    d.frame("<b>state</b> Transaction Lifecycle", 10, 10, 1080, 840, tab_w=250)
    O = "edgeStyle=orthogonalEdgeStyle;html=1;endArrow=open;endSize=9;rounded=0;labelBackgroundColor=#ffffff;align=left;"
    s0 = d.start(424, 70)
    recv = d.state("Received", 360, 130)
    screen = d.state("Screening", 360, 230)
    parsed = d.state("Parsing", 360, 330)
    pend = d.state("Pending", 360, 460)
    asg = d.state("Assigned to Pot", 360, 600)
    neu = d.state("Neutral", 760, 460)
    rev = d.state("In Review", 80, 400)
    fin = d.final(422, 770)
    d.edge(s0, recv, O)
    d.edge(recv, screen, O, "Email arrives from<br>allowed sender")
    d.edge(screen, parsed, O, "No secret found")
    d.edge(parsed, pend, O + "align=right;labelPosition=left;spacingRight=8;", "Parsed and posted<br>to account")
    d.edge(pend, asg, O + "exitX=0.3;exitY=1;entryX=0.3;entryY=0;align=right;labelPosition=left;spacingRight=8;",
           "Rule applies or<br>user assigns")
    d.edge(asg, pend, O + "exitX=0.7;exitY=0;entryX=0.7;entryY=1;spacingLeft=6;", "Unassigned<br>(reversing entry)")
    d.edge(asg, asg, O + "exitX=1;exitY=0.3;entryX=1;entryY=0.7;", "Reassigned", points=[(560, 611), (560, 625)])
    d.edge(pend, neu, O + "exitX=1;exitY=0.25;entryX=0;entryY=0.25;align=center;verticalAlign=bottom;labelBackgroundColor=none;", "Own-transfer leg paired<br>or reversal linked")
    d.edge(parsed, rev, O + "exitX=0;exitY=0.5;entryX=0.5;entryY=0;", "Unknown format or<br>no matching account")
    d.edge(rev, pend, O + "exitX=0.5;exitY=1;entryX=0;entryY=0.5;", "User fixes", points=[(155, 478)])
    d.edge(screen, fin, O + "exitX=1;exitY=0.5;entryX=1;entryY=0.5;", "Secret suspected /<br>discard, nothing stored",
           points=[(960, 248), (960, 783)])
    d.edge(recv, fin, O + "exitX=0;exitY=0.5;entryX=0;entryY=0.5;", "",
           points=[(40, 148), (40, 783)])
    d.text("Duplicate, login alert or<br>failed payment / ignore", 120, 108, 220, 36, align="left")
    d.edge(rev, fin, O + "exitX=0.25;exitY=1;entryX=0;entryY=0.5;", "Dismissed by user", points=[(118, 783)])
    d.edge(asg, fin, O, "Account deleted")
    d.edge(neu, fin, O + "exitX=0.5;exitY=1;entryX=1;entryY=0.5;", "Account deleted", points=[(835, 783)])
    # SC-25: either side of a transfer sent back to Review takes the other with it; discard and restore
    disc = d.state("Discarded", 640, 330)
    d.edge(neu, pend, O + "exitX=0;exitY=0.8;entryX=1;entryY=0.8;align=center;verticalAlign=top;labelBackgroundColor=none;",
           "Either side sent back to Review<br>(both sides, unlinked)")
    d.edge(pend, disc, O + "exitX=0.8;exitY=0;entryX=0.4;entryY=1;", "", points=[(480, 410), (700, 410)])
    d.text("User discards<br>(money reversed)", 540, 374, 130, 32, align="left")
    d.edge(disc, pend, O + "exitX=0.75;exitY=1;entryX=0.93;entryY=0;", "", points=[(752, 440), (500, 440)])
    d.text("Restored", 760, 420, 70, 18, align="left")
    return d


if __name__ == "__main__":
    class_diagram().save("out/02-class-diagram.drawio")
    class_diagram_planning().save("out/02b-class-diagram-planning.drawio")
    comm_affordability().save("out/06-communication-affordability.drawio")
    comm_reconcile().save("out/07-communication-reconcile.drawio")
    state_diagram().save("out/08-state-transaction.drawio")
