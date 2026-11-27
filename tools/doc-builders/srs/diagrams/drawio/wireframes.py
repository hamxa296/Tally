"""Low-fidelity mobile wireframes for SRS 3.1 (grayscale, 360 px class layout)."""
from dio import Diagram

PW, PH = 300, 620                  # phone screen
INK = "strokeColor=#555555;fontColor=#222222;"
BOX = "rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor=#FFFFFF;" + INK
GREY = "rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor=#EEEEEE;" + INK
DARK = "rounded=1;arcSize=20;whiteSpace=wrap;html=1;fillColor=#555555;strokeColor=#555555;fontColor=#FFFFFF;fontStyle=1;"
TXT = "text;html=1;whiteSpace=wrap;strokeColor=none;fillColor=none;verticalAlign=middle;fontColor=#222222;"


class Phone:
    def __init__(self, d, x, y, title, caption, badge=None, nav="Dashboard"):
        self.d, self.x, self.y = d, x, y
        d.vertex("", x - 10, y - 10, PW + 20, PH + 20, "rounded=1;arcSize=6;html=1;fillColor=#F7F7F7;strokeColor=#333333;strokeWidth=2;")
        d.vertex("", x, y, PW, PH, "html=1;fillColor=#FFFFFF;strokeColor=#999999;")
        d.vertex(f"<b>{title}</b>", x, y, PW, 44, "html=1;fillColor=#DDDDDD;strokeColor=#999999;align=left;spacingLeft=14;fontSize=14;")
        if badge:
            d.vertex(badge, x + PW - 40, y + 12, 24, 20, DARK + "arcSize=50;fontSize=10;")
        items = ["Home", "Review", "Pots", "Loans", "You"]
        for i, it in enumerate(items):
            on = it == nav
            d.vertex(it, x + i * PW / 5, y + PH - 40, PW / 5, 40,
                     "html=1;fontSize=10;strokeColor=#999999;" + ("fillColor=#555555;fontColor=#FFFFFF;fontStyle=1;" if on else "fillColor=#F0F0F0;fontColor=#333333;"))
        d.text(f"<b>{caption}</b>", x - 10, y + PH + 18, PW + 20, 20)
        self.cy = y + 56

    def label(self, t, h=20, size=11, bold=False, align="left", gap=4):
        self.d.vertex(f"<b>{t}</b>" if bold else t, self.x + 14, self.cy, PW - 28, h, TXT + f"fontSize={size};align={align};")
        self.cy += h + gap

    def card(self, html, h, style=BOX, gap=8):
        self.d.vertex(html, self.x + 14, self.cy, PW - 28, h, style + "align=left;verticalAlign=top;spacingLeft=8;spacingTop=4;fontSize=11;")
        self.cy += h + gap

    def row(self, left, right, style=BOX, h=34, gap=6):
        self.d.vertex(f"{left}", self.x + 14, self.cy, PW - 28, h, style + "align=left;spacingLeft=10;fontSize=11;")
        self.d.vertex(right, self.x + PW - 150, self.cy, 126, h, TXT + "align=right;fontSize=11;fontStyle=1;")
        self.cy += h + gap

    def field(self, label, value):
        self.label(label, h=16, size=10, gap=2)
        self.d.vertex(value, self.x + 14, self.cy, PW - 28, 30, BOX + "align=left;spacingLeft=10;fontSize=12;")
        self.cy += 38

    def buttons(self, *labels, primary=0, h=34):
        n = len(labels)
        w = (PW - 28 - (n - 1) * 8) / n
        for i, b in enumerate(labels):
            self.d.vertex(b, self.x + 14 + i * (w + 8), self.cy, w, h, (DARK if i == primary else GREY + "fontStyle=1;") + "fontSize=11;")
        self.cy += h + 10

    def bar(self, frac):
        self.d.vertex("", self.x + 24, self.cy - 10, PW - 48, 6, "html=1;fillColor=#EEEEEE;strokeColor=#999999;")
        self.d.vertex("", self.x + 24, self.cy - 10, (PW - 48) * frac, 6, "html=1;fillColor=#777777;strokeColor=#777777;")
        self.cy += 2


def sheet1():
    d = Diagram("Wireframes 1", 1120, 760)
    d.frame("<b>ui</b> Tally Wireframes: Home, Review, Pots", 10, 10, 1100, 740, tab_w=330)
    # WF-01 Home
    p = Phone(d, 50, 70, "Afternoon, Ayesha", "WF-01 Home", nav="Home")
    p.card("<span style='font-size:10px'>Free to spend</span><br><b style='font-size:20px'>PKR 23,990</b><br>"
           "<span style='font-size:10px'>PKR 1,999 a day for 12 days · money comes 9 Dec</span>", 70, GREY)
    p.buttons("+ Cash", "Ask Tally (mic)", "Move", h=30)
    p.row("3 payments to sort", "PKR 2,950  >")
    p.label("Bills due this week", size=10, h=14)
    p.row("Internet · due in 2 days", "PKR 1,500  >")
    p.card("This week: <b>PKR 6,420</b>, mostly Food<br><span style='font-size:10px'>People owe you PKR 2,650 · you owe PKR 800</span>", 44)
    p.label("Pots", bold=True)
    p.row("Hostel fee <i>(protected)</i>", "20,000", h=28, gap=4)
    p.row("Savings <i>(protected)</i>", "12,000", h=28, gap=4)
    p.row("Mess", "7,850", h=28, gap=4)
    # WF-02 Review, one payment at a time
    p = Phone(d, 410, 70, "Review   1 of 3", "WF-02 Review (one at a time)", nav="Review")
    p.card("<div style='text-align:center'><b>Zong Top-up</b><br><b style='font-size:20px'>PKR 500</b><br>"
           "<span style='font-size:10px'>NayaPay ..8765 · yesterday 12:06</span></div>", 70)
    p.card("Tally's pick: <b>Mobile & internet → Fun</b>  [Apply]", 30, GREY)
    p.field("Tell Tally what it was (type or speak)", "e.g. lunch with Ali, split 50/50")
    p.label("Or sort it yourself: what was it?", size=10, h=14)
    p.buttons("Spending", "Transfer", "Loan", "Other", h=26)
    p.label("Which pot paid for it?", size=10, h=14)
    p.buttons("Mess", "Transport", "Fun", h=26, primary=-1)
    p.buttons("Skip", "Choose a pot")
    p.label("Save as rule · Split it · Discard", size=10, h=16, align="center")
    # WF-03 Pots + protected confirmation
    p = Phone(d, 770, 70, "Pots", "WF-03 Move money (protected pot)", nav="Pots")
    p.label("Move money", bold=True, size=12)
    p.field("From", "Savings (protected)  v")
    p.field("To", "Mess  v")
    p.field("Amount", "PKR 2,000")
    p.card("<b>Savings is protected</b><br>You are moving <b>PKR 2,000</b> out.<br>Savings after this: <b>PKR 18,000</b><br>"
           "<span style='font-size:10px'>This needs your confirmation every time.</span>", 84,
           "rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#333333;strokeWidth=2;dashed=1;fontColor=#222222;")
    p.buttons("Cancel", "Confirm move", primary=1)
    p.label("Pot balances", bold=True)
    p.row("Mess", "PKR 12,000", h=28, gap=4)
    p.row("Transport", "PKR 3,000", h=28, gap=4)
    return d


def sheet2():
    d = Diagram("Wireframes 2", 1120, 760)
    d.frame("<b>ui</b> Tally Wireframes: Afford, Reconcile, Forwarding", 10, 10, 1100, 740, tab_w=370)
    # WF-04 Affordability
    p = Phone(d, 50, 70, "Can I afford it?", "WF-04 Check affordability", nav="Home")
    p.field("Amount", "PKR 3,500")
    p.field("From pot", "Mess  v")
    p.buttons("Check")
    p.card("<b style='font-size:14px'>Fits</b><br>Mess now: PKR 12,000<br>Mess after: <b>PKR 8,500</b>", 64)
    p.card("Free outside protected pots<br><b>PKR 28,250</b>", 44, GREY)
    p.label("<i>Preview only. Nothing is moved.</i>", size=10)
    p.label("If it does not fit, pots that could cover it are listed here.", h=30, size=10)
    # WF-05 Reconcile
    p = Phone(d, 410, 70, "Reconcile", "WF-05 Reconcile account", nav="You")
    p.field("Account", "Meezan ..1234  v")
    p.field("Balance shown in your bank app", "PKR 29,750")
    p.field("Shown at", "13 Nov 2026, 14:00")
    p.buttons("Compare")
    p.card("Tally shows: PKR 30,100<br>Bank shows: PKR 29,750<br><b>Difference: PKR -350</b>", 64)
    p.buttons("Record adjustment", "Investigate first")
    p.label("<i>The adjustment goes to Unallocated and is kept in the journal.</i>", h=30, size=10)
    # WF-06 Email forwarding
    p = Phone(d, 770, 70, "Email forwarding", "WF-06 Email forwarding (linked inboxes)", nav="You")
    p.label("Your private Tally address", size=10, h=16, gap=2)
    p.card("<b>tallyapp.inbox+&lt;token&gt;@gmail.com</b>", 30, GREY, gap=4)
    p.buttons("Copy address", h=28)
    p.label("1. In Gmail, create a filter with this search:", size=10, h=28)
    p.card("<span style='font-size:10px;font-family:monospace'>from:(bank alert address)<br>-OTP -PIN -password</span>", 40, GREY, gap=4)
    p.buttons("Copy Meezan filter", h=28)
    p.label("2. Choose Forward to your Tally address.", size=10, h=16)
    p.label("3. Gmail sends a code. It appears here:", size=10, h=16)
    p.card("Linked inboxes: <b>you@gmail.com</b> ✓<br>new: <b>you@outlook.com</b> [Approve] [Block]", 40, gap=10)
    p.card("Tally only keeps transaction alerts. Emails with codes or passwords are thrown away unread.", 46, GREY)
    return d


if __name__ == "__main__":
    sheet1().save("out/11-wireframes-home-review-pots.drawio")
    sheet2().save("out/12-wireframes-afford-reconcile-forwarding.drawio")
