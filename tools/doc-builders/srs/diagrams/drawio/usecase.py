from dio import Diagram

INC = "endArrow=open;dashed=1;html=1;endSize=10;rounded=0;labelBackgroundColor=#ffffff;"
ASSOC = "endArrow=none;html=1;rounded=0;"


def build():
    import math
    d = Diagram("Use Case Model", 1340, 1300)
    d.frame("uc Tally Use Case Model", 10, 10, 1310, 1270, tab_w=210)
    d.vertex("<b>Tally</b>", 190, 40, 960, 1220, "rounded=0;whiteSpace=wrap;html=1;fillColor=none;verticalAlign=top;"
                                                   "strokeColor=#000000;spacingTop=4;")
    ax, ay = 60, 620          # actor top-left; its centre is about (75, 650)
    student = d.actor("Student User", ax, ay)
    mail = d.actor("Mail Provider", 1230, 230)
    model = d.actor("Suggestion Model", 1230, 560)
    llm = d.actor("Language Model", 1230, 1050)

    # left column: goals the student starts
    col_a = ["Register Account", "Log In", "Manage Accounts", "Manage Pots", "Set Up Email Forwarding",
             "Review Transactions", "Assign Transaction", "Correct Assignment", "Move Money Between Pots",
             "Check Affordability", "Reconcile Account", "Label Counterparty", "Manage Loans", "Ask Tally",
             "Delete My Data"]
    a, pos = {}, {}
    n, R, step = len(col_a), 600, 76
    for i, name in enumerate(col_a):
        dy = (i - (n - 1) / 2) * step                    # even vertical spacing,
        cx, cy = 75 + math.sqrt(R * R - dy * dy), 650 + dy  # x on an arc so no line crosses another oval
        pos[name] = (cx, cy)
        a[name] = d.usecase(name, round(cx - 85), round(cy - 28))
        d.edge(student, a[name], ASSOC)

    # right column: system-driven and supporting use cases
    def near(base, dx=300, dy=0):
        cx, cy = pos[base]
        return round(cx + dx - 85), round(cy + dy - 28)
    b = {
        "Screen for Secrets": d.usecase("Screen for Secrets", 760, 70),
        "Ingest Alert Email": d.usecase("Ingest Alert Email", 960, 170),
        "Parse Alert": d.usecase("Parse Alert", 760, 260),
        "Pair Own Transfer": d.usecase("Pair Own Transfer", 960, 285),
        "Suggest Category": d.usecase("Suggest Category", *near("Review Transactions", 330, -10)),
        "Save Categorisation Rule": d.usecase("Save Categorisation Rule", *near("Assign Transaction", 330, 50)),
        "Confirm Protected Pot": d.usecase("Confirm Protected Pot", *near("Move Money Between Pots", 320, 30)),
        "Merge Counterparties": d.usecase("Merge Counterparties", *near("Label Counterparty", 300, 40)),
        "Discard Transaction": d.usecase("Discard Transaction", *near("Review Transactions", 330, -100)),
    }
    d.edge(mail, b["Ingest Alert Email"], ASSOC)
    d.edge(model, b["Suggest Category"], ASSOC)
    d.edge(llm, a["Ask Tally"], ASSOC)

    # «include»: base -> included
    d.edge(b["Ingest Alert Email"], b["Screen for Secrets"], INC, "«include»")
    d.edge(b["Ingest Alert Email"], b["Parse Alert"], INC, "«include»")
    d.edge(a["Review Transactions"], b["Suggest Category"], INC, "«include»")
    # «extend»: extension -> base
    d.edge(b["Pair Own Transfer"], b["Ingest Alert Email"], INC, "«extend»")
    d.edge(b["Save Categorisation Rule"], a["Assign Transaction"], INC, "«extend»")
    d.edge(b["Confirm Protected Pot"], a["Move Money Between Pots"], INC, "«extend»")
    d.edge(b["Merge Counterparties"], a["Label Counterparty"], INC, "«extend»")
    d.edge(b["Discard Transaction"], a["Review Transactions"], INC, "«extend»")
    return d


if __name__ == "__main__":
    build().save("out/01-use-case-diagram.drawio")
