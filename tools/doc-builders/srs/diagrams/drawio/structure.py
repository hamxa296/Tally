"""Class diagram (data view), communication diagrams, state diagram."""
from dio import Diagram

ASSOC = "endArrow=none;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
COMPOSE = "endArrow=none;startArrow=diamondThin;startFill=1;startSize=16;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
REALIZE = "endArrow=block;endFill=0;dashed=1;endSize=12;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;"


def class_diagram():
    d = Diagram("Class Diagram", 1500, 900)
    d.frame("<b>class</b> Tally Domain Model", 10, 10, 1480, 880, tab_w=230)
    C = {}
    C["User"] = d.uml_class("User", ["-email", "-passwordHash", "-fullName", "-llmOptIn", "-securityDiscards"],
                            ["+register()", "+logIn()", "+deleteMyData()"], 60, 60)
    C["Account"] = d.uml_class("Account", ["-name", "-kind", "-institution", "-identifier", "-archived"],
                               ["+balance()", "+reconcile()", "+archive()"], 420, 60)
    C["Pot"] = d.uml_class("Pot", ["-name", "-kind", "-protected", "-archived"],
                           ["+balance()", "+reallocate()", "+protect()"], 60, 420)
    C["Transaction"] = d.uml_class("Transaction", ["-amount", "-fee", "-direction", "-occurredAt", "-source",
                                                   "-externalRef", "-fingerprint", "-category", "-status",
                                                   "-intent"],
                                   ["+assign()", "+unassign()", "+reassign()"], 780, 60, w=200)
    C["JournalEntry"] = d.uml_class("JournalEntry", ["-operationId", "-kind", "-actor", "-effectiveAt"],
                                    ["+post()", "+reverse()"], 780, 520, w=200)
    C["Posting"] = d.uml_class("Posting", ["-amount (signed)"], [], 420, 560)
    C["Counterparty"] = d.uml_class("Counterparty", ["-displayName", "-kind", "-institution",
                                                     "-accountLastDigits", "-isSelf", "-notes"],
                                    ["+rename()", "+markAsSelf()", "+merge()"], 1160, 60)
    C["ReviewItem"] = d.uml_class("ReviewItem", ["-reason", "-detail (redacted)", "-resolved"],
                                  ["+resolve()"], 60, 760)
    C["Reconciliation"] = d.uml_class("Reconciliation", ["-asOf", "-confirmedBalance", "-recordedBalance"],
                                      ["+adjust()"], 420, 340)
    C["AlertParser"] = d.uml_class("AlertParser", [], ["+matches(sender)", "+parse(subject, body)"],
                                   1160, 560, stereotype="interface")
    C["Meezan"] = d.uml_class("MeezanParser", ["-senders"], ["+parse(subject, body)"], 1040, 800, w=150)
    C["NayaPay"] = d.uml_class("NayaPayParser", ["-senders"], ["+parse(subject, body)"], 1200, 800, w=150)
    C["Askari"] = d.uml_class("AskariParser", ["-senders"], ["+parse(subject, body)"], 1360, 800, w=120)

    def link(a, b, la, lb, role="", style=ASSOC, oa=(14, -10), ob=(-14, -10), **kw):
        d.edge(C[a], C[b], style, role, labels=[(-1, la, *oa), (1, lb, *ob)], **kw)

    DOWN_A, DOWN_B = (12, 12), (14, -12)
    link("User", "Account", "1", "0..*", "owns")
    link("User", "Pot", "1", "0..*", "owns", oa=DOWN_A, ob=DOWN_B)
    link("User", "ReviewItem", "1", "0..*", "has", style=ASSOC + "exitX=0;exitY=0.85;entryX=0;entryY=0.5;",
         points=[(30, 205), (30, 820)], oa=(-12, -10))
    link("Account", "Transaction", "1", "0..*", "records")
    link("Counterparty", "Transaction", "0..1", "0..*", "party to", oa=(-18, -10), ob=(18, -10))
    link("Account", "Reconciliation", "1", "0..*", "checked by", oa=DOWN_A, ob=DOWN_B)
    link("Transaction", "JournalEntry", "1", "1..*", "posted by", oa=DOWN_A, ob=DOWN_B)
    link("JournalEntry", "Posting", "1", "2..*", "", style=COMPOSE, oa=(-24, -12), ob=(16, -10))
    link("Account", "Posting", "0..1", "0..*", "",
         style=ASSOC + "exitX=0;exitY=0.85;entryX=0.15;entryY=0;",
         points=[(395, 205), (395, 530), (448, 530)], oa=(-18, -10), ob=(14, -12))
    link("Pot", "Posting", "0..1", "0..*", style=ASSOC + "entryX=0;entryY=0.75;")
    link("User", "Counterparty", "1", "0..*", "knows", points=[(155, 40), (1255, 40)])
    d.edge(C["Transaction"], C["Transaction"], ASSOC + "exitX=1;exitY=0.8;entryX=1;entryY=0.95;", "paired with",
           points=[(1010, 260), (1010, 297)], labels=[(-1, "0..1", 14, -8), (1, "0..1", 14, 8)])
    for p in ("Meezan", "NayaPay", "Askari"):
        d.edge(C[p], C["AlertParser"], REALIZE + "exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
    d.edge(C["AlertParser"], C["Transaction"], "endArrow=open;dashed=1;html=1;endSize=10;rounded=0;"
                                               "edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
                                               "exitX=0.5;exitY=0;entryX=0.8;entryY=1;",
           "«create»", points=[(1255, 450), (940, 450)])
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
    d.edge(parsed, pend, O, "Parsed and posted<br>to account")
    d.edge(pend, asg, O + "exitX=0.3;exitY=1;entryX=0.3;entryY=0;align=right;labelPosition=left;spacingRight=8;",
           "Rule applies or<br>user assigns")
    d.edge(asg, pend, O + "exitX=0.7;exitY=0;entryX=0.7;entryY=1;spacingLeft=6;", "Unassigned<br>(reversing entry)")
    d.edge(asg, asg, O + "exitX=1;exitY=0.3;entryX=1;entryY=0.7;", "Reassigned", points=[(560, 611), (560, 625)])
    d.edge(pend, neu, O + "align=center;verticalAlign=bottom;labelBackgroundColor=none;", "Own-transfer leg paired<br>or reversal linked")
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
    return d


if __name__ == "__main__":
    class_diagram().save("out/02-class-diagram.drawio")
    comm_affordability().save("out/06-communication-affordability.drawio")
    comm_reconcile().save("out/07-communication-reconcile.drawio")
    state_diagram().save("out/08-state-transaction.drawio")
