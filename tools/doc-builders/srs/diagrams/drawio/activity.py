"""Activity diagrams with swimlanes (course style: act frame, rounded actions, [guards])."""
from dio import Diagram

LANE_W, TOP = 400, 50
AW = 170          # action width


def setup(name, title, lanes, height):
    d = Diagram(name, 40 + LANE_W * len(lanes), height + 70)
    d.frame(f"<b>act</b> {title}", 10, 10, 20 + LANE_W * len(lanes), height + 50, tab_w=300)
    for i, lane in enumerate(lanes):
        d.lane(lane, 20 + i * LANE_W, TOP, LANE_W, height)
    return d


def main_x(lane):           # main column centre in a lane
    return 20 + lane * LANE_W + 275


def side_x(lane):           # side column centre (left part of the lane)
    return 20 + lane * LANE_W + 90


def act(d, label, lane, y, side=False, w=None):
    w = w or (125 if side else AW)
    cx = side_x(lane) if side else main_x(lane)
    return d.action(label, cx - w / 2, y, w, 44)


def dec(d, label, lane, y, side=False):
    cx = side_x(lane) if side else main_x(lane)
    return d.decision(cx - 17, y, label)


def fork_bar(d, lane, y):
    """Bar spanning side and main columns; returns (id, exit fraction for side col, for main col)."""
    x0, x1 = side_x(lane) - 80, main_x(lane) + 80
    w = x1 - x0
    return d.bar(x0, y, w), round((side_x(lane) - x0) / w, 3), round((main_x(lane) - x0) / w, 3)


def end(d, lane, y, side=False, dx=0):
    cx = (side_x(lane) if side else main_x(lane)) + dx
    return d.final(cx - 13, y)


def ingest():
    d = setup("AD-01 Ingest Alert Email", "AD-01 Ingest Alert Email",
              ["Inbox Poller", "Tally API", "Ledger"], 1210)
    W, A, L = 0, 1, 2
    s = d.start(main_x(W) - 11, 90)
    a1 = act(d, "Fetch forwarded<br>email (IMAP)", W, 130)
    d1 = dec(d, "Token known, inbox<br>approved, sender<br>and DKIM valid?", W, 215)
    drop = act(d, "Delete email, store nothing<br>(new inbox: ask user<br>to approve it)", W, 280, side=True, w=170)
    f1 = end(d, W, 360, side=True)
    a2 = act(d, "Pass message to<br>ingestion pipeline", W, 280)
    a3 = act(d, "Check 1 MB<br>size limit", A, 370)
    a4 = act(d, "Canonicalise text and<br>screen for OTP / password", A, 450, w=190)
    d2 = dec(d, "Secret<br>suspected?", A, 535)
    disc = act(d, "Discard body,<br>count discard only", A, 530, side=True, w=140)
    f2 = end(d, A, 605, side=True)
    a5 = act(d, "Pick parser by<br>exact sender", A, 600)
    d3 = dec(d, "Format and<br>account known?", A, 685)
    rev = act(d, "Create review item<br>(redacted detail)", A, 680, side=True, w=140)
    f3 = end(d, A, 755, side=True)
    d4 = dec(d, "Duplicate<br>fingerprint?", A, 765)
    f4 = end(d, A, 769, dx=90)
    post = act(d, "Post journal entry:<br>account + Pending pot", L, 840)
    fork, fs, fm = fork_bar(d, A, 930)
    pair = act(d, "Check own-transfer<br>pairing", A, 965, side=True, w=140)
    revl = act(d, "Check reversal<br>link", A, 965, w=140)
    join, _, _ = fork_bar(d, A, 1050)
    d5 = dec(d, "Rule<br>matches?", A, 1100)
    move = act(d, "Reallocate Pending<br>to the rule's pot", L, 1085)
    f5 = end(d, L, 1200)
    f6 = end(d, A, 1200)

    d.flow(s, a1)
    d.flow(a1, d1)
    d.flow(d1, drop, "[No]", exit=(0, 0.5), entry=(0.5, 0))
    d.flow(drop, f1)
    d.flow(d1, a2, "[Yes]")
    d.flow(a2, a3, exit=(1, 0.5), entry=(0.5, 0))
    d.flow(a3, a4)
    d.flow(a4, d2)
    d.flow(d2, disc, "[Yes]", exit=(0, 0.5), entry=(1, 0.5))
    d.flow(disc, f2)
    d.flow(d2, a5, "[No]")
    d.flow(a5, d3)
    d.flow(d3, rev, "[No]", exit=(0, 0.5), entry=(1, 0.5))
    d.flow(rev, f3)
    d.flow(d3, d4, "[Yes]")
    d.flow(d4, f4, "[Yes] ignore", exit=(1, 0.5), entry=(0, 0.5))
    d.flow(d4, post, "[No]", exit=(0.5, 1), entry=(0, 0.5), points=[(main_x(A), 862)])
    d.flow(post, fork, exit=(0.5, 1), entry=(1, 0.5), points=[(main_x(L), 933)])
    d.flow(fork, pair, exit=(fs, 1), entry=(0.5, 0))
    d.flow(fork, revl, exit=(fm, 1), entry=(0.5, 0))
    d.flow(pair, join, exit=(0.5, 1), entry=(fs, 0))
    d.flow(revl, join, exit=(0.5, 1), entry=(fm, 0))
    d.flow(join, d5, exit=(fm, 1), entry=(0.5, 0))
    d.flow(d5, move, "[Yes]", exit=(1, 0.5), entry=(0, 0.5))
    d.flow(move, f5)
    d.flow(d5, f6, "[No] stays<br>in Pending")
    return d


def pairing():
    d = setup("AD-02 Pair Own Transfer", "AD-02 Pair Own Transfer",
              ["Student User", "Tally API", "Ledger"], 970)
    U, A, L = 0, 1, 2
    s = d.start(main_x(A) - 11, 90)
    a1 = act(d, "New transaction<br>posted as Pending", A, 130)
    a2 = act(d, "Search opposite legs<br>within 30 minutes", A, 210)
    d1 = dec(d, "Same principal and<br>counterparty is self?", A, 305)
    norm = act(d, "Keep as normal<br>spend / income", A, 300, side=True, w=140)
    f1 = end(d, A, 375, side=True)
    d2 = dec(d, "Exactly one<br>candidate?", A, 445)
    amb = act(d, "Raise review item:<br>ambiguous transfer", A, 440, side=True, w=140)
    pick = act(d, "Pick the matching<br>leg or dismiss", U, 440)
    d3 = dec(d, "Leg<br>picked?", U, 560)
    f2 = end(d, U, 650)
    merge = d.decision(main_x(A) - 17, 560)
    fork, fs, fm = fork_bar(d, L, 650)
    l1 = act(d, "Link both legs<br>(paired with)", L, 690, side=True, w=140)
    l2 = act(d, "Mark both legs Neutral<br>(no pot change)", L, 690)
    join, _, _ = fork_bar(d, L, 780)
    d4 = dec(d, "Fee<br>charged?", L, 835)
    fee = act(d, "Post fee as spend<br>to Pending", L, 830, side=True, w=140)
    f3 = end(d, L, 960)

    d.flow(s, a1)
    d.flow(a1, a2)
    d.flow(a2, d1)
    d.flow(d1, norm, "[No]", exit=(0, 0.5), entry=(1, 0.5))
    d.flow(norm, f1)
    d.flow(d1, d2, "[Yes]")
    d.flow(d2, amb, "[No]", exit=(0, 0.5), entry=(1, 0.5))
    d.flow(amb, pick, exit=(0, 0.5), entry=(1, 0.5))
    d.flow(pick, d3)
    d.flow(d3, f2, "[No] dismiss")
    d.flow(d3, merge, "[Yes]", exit=(1, 0.5), entry=(0, 0.5))
    d.flow(d2, merge, "[Yes]")
    d.flow(merge, fork, exit=(0.5, 1), entry=(fm, 0), points=[(main_x(A), 620), (main_x(L), 620)])
    d.flow(fork, l1, exit=(fs, 1), entry=(0.5, 0))
    d.flow(fork, l2, exit=(fm, 1), entry=(0.5, 0))
    d.flow(l1, join, exit=(0.5, 1), entry=(fs, 0))
    d.flow(l2, join, exit=(0.5, 1), entry=(fm, 0))
    d.flow(join, d4, exit=(fm, 1), entry=(0.5, 0))
    d.flow(d4, fee, "[Yes]", exit=(0, 0.5), entry=(1, 0.5))
    d.flow(fee, f3, exit=(0.5, 1), entry=(0, 0.5))
    d.flow(d4, f3, "[No]")
    return d


if __name__ == "__main__":
    ingest().save("out/09-activity-ingest.drawio")
    pairing().save("out/10-activity-pair-transfer.drawio")
