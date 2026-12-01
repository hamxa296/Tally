"""Process decomposition chart for the DFDs (SE week 9-10, 'Process Decomposition' slide):
context process, then the Level 1 processes, then the Level 2 processes of 2.0, 3.0, 4.0 and 6.0."""
from dio import Diagram

L1 = [("1.0", "Authenticate user", []),
      ("2.0", "Verify forwarded email", ["Identify user from address token", "Check source inbox", "Verify bank sender"]),
      ("3.0", "Parse and validate alert", ["Select bank parser", "Screen for codes and passwords", "Extract alert fields",
                                          "Match account", "Raise review item"]),
      ("4.0", "Post to ledger", ["Check for duplicate", "Resolve counterparty", "Record transaction",
                                "Post journal entry", "Link reversal or own transfer"]),
      ("5.0", "Apply rules and suggest", []),
      ("6.0", "Review and correct", ["Present next payment", "Assign to pot", "Record loan or repayment",
                                    "Split payment", "Reverse a correction"]),
      ("7.0", "Preview and summarise", []), ("8.0", "Reconcile account", []),
      ("9.0", "Interpret plain-language request", [])]
RH, BH, X0, X1, X2, W0, W1, W2 = 44, 32, 30, 230, 520, 130, 220, 250
PROC = "rounded=0;whiteSpace=wrap;html=1;strokeColor=#000000;fontSize=11;fillColor="
LINE = "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=none;strokeColor=#444444;"

rows = sum(max(1, len(k)) for _, _, k in L1)
H = 70 + rows * RH + 40
d = Diagram("DFD Process Decomposition", X2 + W2 + 40, H + 20)
y, mids = 60, []
for num, name, kids in L1:
    n = max(1, len(kids))
    mid = y + (n * RH) / 2 - BH / 2
    pid = d.vertex(f"{num} {name}", X1, round(mid), W1, BH, PROC + "#E2EFDA;")
    mids.append(pid)
    for i, k in enumerate(kids):
        kid = d.vertex(f"{num[0]}.{i + 1} {k}", X2, y + i * RH + (RH - BH) // 2, W2, BH, PROC + "#FFFFFF;")
        d.edge(pid, kid, LINE + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
    y += n * RH
root = d.vertex("0.0<br>Tally", X0, round((60 + y) / 2 - 28), W0, 56, PROC + "#C6E0B4;fontStyle=1;")
for pid in mids:
    d.edge(root, pid, LINE + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
for x, w, t in ((X0, W0, "Context level"), (X1, W1, "Level 1"), (X2, W2, "Level 2")):
    d.text(f"<b>{t}</b>", x, 20, w, 24)
d.save("out/25-dfd-process-decomposition.drawio")
