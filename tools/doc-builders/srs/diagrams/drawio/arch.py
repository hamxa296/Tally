"""SRS v3.0 additions: ER diagram, high-level architecture, component diagram, deployment diagram,
and the linked-inbox state machine. Taken from backend/app/models.py, backend/app/routers,
backend/app/services, frontend/src and docs/05-deployment."""
from xml.sax.saxutils import escape
from dio import Diagram, FILL

ER = "edgeStyle=orthogonalEdgeStyle;html=1;rounded=0;labelBackgroundColor=#ffffff;endFill=0;startFill=0;endSize=12;startSize=12;"
ONE_MANY = ER + "startArrow=ERmandOne;endArrow=ERzeroToMany;"
ZERO1_MANY = ER + "startArrow=ERzeroToOne;endArrow=ERzeroToMany;"
DEP = "endArrow=open;endSize=10;dashed=1;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
LINK = "endArrow=open;endSize=9;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"
PATH = "endArrow=none;html=1;rounded=0;edgeStyle=orthogonalEdgeStyle;labelBackgroundColor=#ffffff;"


def entity(d, name, rows, x, y, w=190):
    head, h = 26, 16
    cid = d.vertex(f"<b>{escape(name)}</b>", x, y, w, head + len(rows) * h + 8,
                   f"swimlane;fontStyle=0;align=center;verticalAlign=top;startSize={head};collapsible=0;html=1;"
                   f"fillColor={FILL};strokeColor=#000000;swimlaneFillColor=#ffffff;container=1;")
    d.vertex("<br>".join(escape(r) for r in rows), 0, head, w, len(rows) * h + 8,
             "text;strokeColor=none;fillColor=none;align=left;verticalAlign=top;spacingLeft=6;spacingTop=2;html=1;",
             parent=cid)
    return cid


def erd():
    d = Diagram("ER Diagram", 1640, 1180)
    d.frame("<b>ER</b> Tally database (main tables, Crow's Foot notation)", 10, 10, 1620, 1160, tab_w=420)
    E = {}
    E["users"] = entity(d, "users", ["PK id", "email (unique)", "password_hash", "full_name", "llm_opt_in", "sort_mode"], 700, 60)
    E["accounts"] = entity(d, "accounts", ["PK id", "FK user_id", "name", "kind", "institution", "identifier"], 330, 60)
    E["pots"] = entity(d, "pots", ["PK id", "FK user_id", "FK account_id (home, null)", "name", "kind", "protected"], 330, 330)
    E["transactions"] = entity(d, "transactions", ["PK id", "FK user_id", "FK account_id", "FK pot_id (null)",
                                                   "FK counterparty_id (null)", "FK label_id (null)", "FK related_txn_id (null)",
                                                   "FK parent_id (split, null)", "amount, fee (paisa)", "direction",
                                                   "status", "intent", "occurred_at"], 700, 330, w=220)
    E["journal_entries"] = entity(d, "journal_entries", ["PK id", "FK user_id", "FK transaction_id (null)",
                                                         "FK reverses_id (null)", "operation_id", "kind", "actor"], 330, 640, w=210)
    E["postings"] = entity(d, "postings", ["PK id", "FK entry_id", "FK account_id (null)", "FK pot_id (null)",
                                           "amount (signed)"], 40, 640)
    E["counterparties"] = entity(d, "counterparties", ["PK id", "FK user_id", "FK label_id (null)", "display_name", "is_self"], 1080, 330)
    E["labels"] = entity(d, "labels", ["PK id", "FK user_id", "name", "color"], 1080, 60)
    E["rules"] = entity(d, "rules", ["PK id", "FK user_id", "FK pot_id (null)", "FK counterparty_id (null)",
                                     "priority", "intent"], 40, 330)
    E["people"] = entity(d, "people", ["PK id", "FK user_id", "FK peer_person_id (null)", "name"], 1400, 60, w=210)
    E["loans"] = entity(d, "loans", ["PK id", "FK user_id", "FK person_id", "FK transaction_id (null)",
                                     "FK pot_id (null)", "direction", "kind", "principal"], 1400, 600, w=210)
    E["loan_payments"] = entity(d, "loan_payments", ["PK id", "FK loan_id", "FK transaction_id (null)", "amount", "paid_at"], 1400, 900, w=210)
    E["commitments"] = entity(d, "commitments", ["PK id", "FK user_id", "FK pot_id (null)", "name", "amount", "due_date"], 40, 60)
    E["forwarding_source"] = entity(d, "forwarding_source", ["PK id", "FK user_id", "address", "provider", "status"], 40, 900, w=210)
    E["notifications"] = entity(d, "notifications", ["PK id", "FK user_id", "kind", "title", "link", "read_at"], 330, 900)
    E["alert_log"] = entity(d, "alert_log", ["PK id", "FK user_id", "FK transaction_id (null)", "sender", "outcome"], 700, 900, w=220)

    def rel(a, b, style, label="", **kw):
        d.edge(E[a], E[b], style, label, **kw)
    rel("users", "accounts", ONE_MANY + "exitX=0;exitY=0.5;entryX=1;entryY=0.5;", "has")
    rel("users", "labels", ONE_MANY + "exitX=1;exitY=0.3;entryX=0;entryY=0.5;", "has")
    rel("users", "commitments", ONE_MANY + "exitX=0.25;exitY=0;entryX=0.5;entryY=0;", "plans", points=[(747, 40), (135, 40)])
    rel("users", "people", ONE_MANY + "exitX=0.85;exitY=0;entryX=0.5;entryY=0;", "knows", points=[(861, 30), (1505, 30)])
    rel("users", "transactions", ONE_MANY + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", "owns")
    rel("users", "forwarding_source", ONE_MANY + "exitX=0;exitY=0.95;entryX=0.5;entryY=0;", "links", points=[(620, 182), (620, 860), (135, 860)])
    rel("accounts", "pots", ZERO1_MANY + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", "home of")
    rel("accounts", "transactions", ONE_MANY + "exitX=1;exitY=0.8;entryX=0;entryY=0.1;", "records", points=[(600, 175), (600, 364)])
    rel("pots", "transactions", ZERO1_MANY + "exitX=1;exitY=0.5;entryX=0;entryY=0.45;", "funds")
    rel("pots", "rules", ZERO1_MANY + "exitX=0;exitY=0.5;entryX=1;entryY=0.5;", "target of")
    rel("transactions", "journal_entries", ZERO1_MANY + "exitX=0.2;exitY=1;entryX=1;entryY=0.3;", "posted by", points=[(744, 690)])
    rel("journal_entries", "postings", ONE_MANY + "exitX=0;exitY=0.5;entryX=1;entryY=0.5;", "lines")
    rel("pots", "postings", ZERO1_MANY + "exitX=0.25;exitY=1;entryX=0.5;entryY=0;", "", points=[(377, 600), (135, 600)])
    rel("counterparties", "transactions", ZERO1_MANY + "exitX=0;exitY=0.4;entryX=1;entryY=0.2;", "paid / paid by")
    rel("labels", "transactions", ZERO1_MANY + "exitX=0.2;exitY=1;entryX=1;entryY=0.05;", "labels", points=[(1118, 300), (960, 300), (960, 346)])
    rel("people", "loans", ONE_MANY + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", "has")
    rel("loans", "loan_payments", ONE_MANY + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", "repaid by")
    rel("transactions", "loans", ZERO1_MANY + "exitX=1;exitY=0.8;entryX=0;entryY=0.3;", "records", points=[(1040, 552), (1040, 661)])
    rel("users", "notifications", ONE_MANY + "exitX=0;exitY=0.8;entryX=0.5;entryY=0;", "receives", points=[(650, 165), (650, 880), (425, 880)])
    rel("transactions", "alert_log", ZERO1_MANY + "exitX=0.7;exitY=1;entryX=0.7;entryY=0;", "added by")
    d.text("Also in the database (Appendix B.1): counterparty_aliases, review_items, reconciliations, spending_limits, "
           "account_moves, forwarding, gmail_link, processed_mail, password_resets, push_subscriptions. "
           "Every table except gmail_link and processed_mail belongs to one user (FK user_id).",
           40, 1100, 1100, 40, align="left")
    return d


def architecture():
    d = Diagram("High-Level Architecture", 1500, 960)
    d.frame("<b>architecture</b> Tally: layered client-server", 10, 10, 1480, 940, tab_w=330)
    tier = lambda t, x, y, w, h: d.vertex(t, x, y, w, h, "rounded=0;whiteSpace=wrap;html=1;fillColor=none;strokeColor=#000000;"
                                                          "dashed=1;verticalAlign=top;align=left;spacingLeft=8;fontStyle=1;")
    blk = lambda t, x, y, w=220, h=60, fill=FILL: d.vertex(t, x, y, w, h, f"rounded=1;arcSize=12;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#000000;")
    L = lambda t, x, y, w=150: d.text(t, x, y, w, 18, align="left")
    tier("Client tier (phone or browser)", 40, 60, 700, 250)
    ui = blk("<b>React app (PWA)</b><br>pages: Home, Review, Pots, Loans, You, Ask Tally", 60, 95, 660, 60)
    cache = blk("<b>Saved data per account</b><br>screens open at once (REQ-PWA-02)", 60, 215, 260, 66)
    sw = blk("<b>Service worker</b><br>install, push, app badge", 460, 215, 260, 66)
    tier("Application tier (FastAPI on Vercel serverless functions)", 40, 360, 700, 360)
    api = blk("<b>Presentation: routers</b><br>auth · transactions · money · budget · loans · rules · insights<br>assistant · notifications · inbox · gmail push · moves", 60, 400, 660, 60)
    svc = blk("<b>Business logic: services</b><br>ledger · ingest · mailbox · suggest · rules · budget · loans · peers<br>labels · reports · notify · assistant · describe", 60, 490, 660, 60)
    par = blk("<b>Alert parsers</b><br>Meezan · NayaPay · Askari · HBL · Easypaisa", 60, 580, 320, 60)
    orm = blk("<b>Data access</b><br>SQLAlchemy models, Alembic migrations, guard", 400, 580, 320, 60)
    blk("<b>Cross-cutting</b>: JWT auth, rate limits, secret screening, log scrubbing", 60, 655, 660, 44, fill="#ffffff")
    tier("Data tier", 40, 770, 700, 140)
    db = d.vertex("<b>PostgreSQL 16 (Neon)</b><br>journal and postings, integer paisa", 240, 800, 300, 90,
                  "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;size=12;fillColor=#FCF3E3;strokeColor=#000000;")
    tier("External services", 1060, 60, 410, 850)
    gid = blk("<b>Google sign-in</b> (OAuth)", 1080, 100, 370, 50)
    push = blk("<b>Web Push services</b> (Apple, Google, Mozilla)", 1080, 220, 370, 50)
    bank = blk("<b>Banks and wallets</b><br>alert emails to the user's inbox, which forwards them", 1080, 320, 370, 54, fill="#ffffff")
    gm = blk("<b>Gmail inbox</b> tallyapp.inbox<br>receives forwarded bank alerts", 1080, 430, 370, 54)
    ps = blk("<b>Google Cloud Pub/Sub</b>: push on new mail", 1080, 540, 370, 44)
    cron = blk("<b>cron-job.org</b>: calls the poller every 5 minutes", 1080, 640, 370, 44)
    groq = blk("<b>Groq</b> (gpt-oss-120b, backup gpt-oss-20b)<br>Ask Tally and the describe box only", 1080, 750, 370, 54)
    d.edge(ui, cache, LINK + "exitX=0.2;exitY=1;entryX=0.5;entryY=0;")
    L("read / write", 196, 180)
    d.edge(ui, api, LINK + "exitX=0.55;exitY=1;entryX=0.55;entryY=0;")
    L("HTTPS / JSON<br>(/api, bearer token)", 400, 300, 150)
    d.edge(ui, gid, LINK + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;", points=[(900, 125)])
    L("sign in with Google", 900, 104)
    d.edge(push, sw, LINK + "exitX=0;exitY=0.5;entryX=1;entryY=0.5;", points=[(900, 245), (900, 248)])
    L("push message", 920, 224)
    d.edge(api, svc, LINK)
    d.edge(svc, par, LINK + "exitX=0.25;exitY=1;entryX=0.5;entryY=0;")
    d.edge(svc, orm, LINK + "exitX=0.75;exitY=1;entryX=0.5;entryY=0;")
    d.edge(orm, db, LINK + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", points=[(560, 745), (390, 745)])
    L("SQL over TLS (pooled)", 400, 726)
    d.edge(bank, gm, LINK, "forwarded email")
    d.edge(gm, ps, LINK + "exitX=0.85;exitY=1;entryX=0.85;entryY=0;", "watch")
    d.edge(svc, push, LINK + "exitX=1;exitY=0.2;entryX=0;entryY=0.75;", points=[(790, 502), (790, 258)])
    L("Web Push (VAPID)", 935, 262)
    d.edge(svc, gm, LINK + "exitX=1;exitY=0.4;entryX=0;entryY=0.5;", points=[(820, 514), (820, 457)])
    L("IMAP: read, delete", 935, 438)
    d.edge(ps, api, LINK + "exitX=0;exitY=0.5;entryX=1;entryY=0.3;", points=[(850, 562), (850, 418)])
    L("HTTPS push (signed)", 935, 543)
    d.edge(cron, api, LINK + "exitX=0;exitY=0.5;entryX=1;entryY=0.7;", points=[(880, 662), (880, 442)])
    L("HTTPS POST + secret", 935, 643)
    d.edge(svc, groq, LINK + "exitX=1;exitY=0.8;entryX=0;entryY=0.5;", points=[(910, 538), (910, 777)])
    L("HTTPS (AI help on only)", 925, 758)
    return d


def component():
    d = Diagram("Component Diagram", 1560, 960)
    d.frame("<b>cmp</b> Tally: components and interfaces", 10, 10, 1540, 940, tab_w=300)
    def comp(t, x, y, w=145, h=64, sub=""):
        lab = f"«component»<br><b>{t}</b>" + (f"<br><span style='font-weight:normal;font-size:10px'>{sub}</span>" if sub else "")
        return d.vertex(lab, x, y, w, h, "shape=component;align=left;spacingLeft=30;whiteSpace=wrap;html=1;"
                                         f"fillColor={FILL};strokeColor=#000000;")
    group = lambda t, x, y, w, h: d.vertex(f"«subsystem»<br><b>{t}</b>", x, y, w, h,
                                           "rounded=0;whiteSpace=wrap;html=1;fillColor=none;strokeColor=#000000;verticalAlign=top;")
    ext = lambda t, x, y, w=150: d.vertex(f"«external»<br><b>{t}</b>", x, y, w, 54,
                                          "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#000000;dashed=1;")
    L = lambda t, x, y, w=110: d.text(t, x, y, w, 16, align="left", extra="fontSize=10;")
    # web app
    group("Web app (frontend/src)", 30, 50, 470, 590)
    screens = comp("Screens", 60, 110, 410, sub="Home, Review, Pots, Loans, You")
    ask = comp("Ask Tally sheet", 60, 230, 185)
    bell = comp("Notifications bell", 285, 230, 185)
    client = comp("API client", 60, 370, 185, sub="api/client.ts")
    sw = comp("Service worker", 285, 370, 185, sub="sw.js, lib/pwa.ts")
    cache = comp("Saved-data cache", 285, 510, 185, sub="per account")
    d.edge(ask, client, DEP + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
    d.edge(screens, client, DEP + "exitX=0.48;exitY=1;entryX=0.92;entryY=0;", points=[(265, 200), (265, 350), (230, 350)])
    d.edge(bell, client, DEP + "exitX=0.2;exitY=1;entryX=1;entryY=0.3;", points=[(322, 330), (270, 330), (270, 389)])
    d.edge(sw, bell, DEP + "exitX=0.6;exitY=0;entryX=0.6;entryY=1;")
    L("badge, push", 400, 330)
    d.edge(screens, cache, DEP + "exitX=1;exitY=0.8;entryX=1;entryY=0.5;", points=[(485, 161), (485, 542)])
    L("read / write", 410, 470)
    # API
    group("Tally API (backend/app)", 560, 50, 960, 640)
    routers = comp("API routers (FastAPI)", 580, 100, 920, 56, sub="auth, transactions, money, budget, loans, rules, insights, assistant, notifications, inbox, gmail push, moves")
    ball = d.vertex("", 548, 120, 16, 16, "ellipse;html=1;fillColor=#ffffff;strokeColor=#000000;")
    d.edge(ball, routers, PATH + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
    d.text("REST API<br>(/api)", 488, 150, 60, 30, extra="fontSize=10;")
    d.edge(client, ball, DEP + "exitX=0.5;exitY=1;entryX=0.5;entryY=1;", points=[(152, 460), (528, 460), (528, 200), (556, 200)])
    L("uses", 470, 444, 40)
    xs = [580, 735, 890, 1045, 1200, 1355]
    names = [("Auth", "routers/auth, security"), ("Review and suggestions", "suggest, rules, describe"),
             ("Loans and friends", "loans, peers"), ("Budget and affordability", "budget, bills"),
             ("Labels and reports", "labels, reports, exports"), ("Assistant", "services/assistant")]
    B = {}
    for x, (n, sub) in zip(xs, names):
        B[n] = comp(n, x, 230, 145, 70, sub=sub)
        d.edge(routers, B[n], DEP + f"exitX={(x + 72 - 580) / 920:.3f};exitY=1;entryX=0.5;entryY=0;")
    ing = comp("Alert ingestion", 580, 390, 130, 70, sub="mailbox, inbox, ingest")
    ledger = comp("Ledger", 755, 390, 580, 64, sub="services/ledger, moves: journal entries, postings, balances")
    notif = comp("Notifications", 1355, 390, 145, 70, sub="services/notify (bell, push)")
    for n in ("Review and suggestions", "Loans and friends", "Budget and affordability", "Labels and reports"):
        d.edge(B[n], ledger, DEP + "exitX=0.5;exitY=1;entryX=" + {"Review and suggestions": "0.09", "Loans and friends": "0.355",
               "Budget and affordability": "0.62", "Labels and reports": "0.89"}[n] + ";entryY=0;")
    d.edge(B["Assistant"], ledger, DEP + "exitX=0.2;exitY=1;entryX=0.985;entryY=0;", points=[(1384, 340), (1326, 340)])
    L("same services as the forms", 1360, 315, 150)
    d.edge(routers, ing, DEP + "exitX=0.01;exitY=1;entryX=0.05;entryY=0;", points=[(589, 356)])
    d.edge(ing, ledger, DEP + "exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
    L("post()", 712, 404, 40)
    pars = comp("Alert parsers", 580, 500, 130, 64, sub="parsers/*: AlertParser")
    scr = comp("Secret screening", 580, 600, 130, 64, sub="sensitive, logging_filter")
    d.edge(ing, pars, DEP + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
    d.edge(ing, scr, DEP + "exitX=0.92;exitY=1;entryX=0.92;entryY=0;", points=[(700, 480), (725, 480), (725, 600), (700, 600)])
    pers = comp("Persistence", 755, 520, 580, 64, sub="models, db, db_guard, Alembic migrations")
    d.edge(ledger, pers, DEP + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
    d.edge(notif, pers, DEP + "exitX=0.3;exitY=1;entryX=1;entryY=0.5;", points=[(1398, 552)])
    # external interfaces
    gm = ext("Gmail (IMAP, Pub/Sub)", 580, 760, 140)
    pg = ext("PostgreSQL (Neon)", 970, 760)
    gq = ext("Groq API", 1180, 760)
    wp = ext("Web Push service", 1355, 760, 145)
    d.edge(ing, gm, DEP + "exitX=0;exitY=0.5;entryX=0;entryY=0.5;", points=[(570, 425), (570, 787)])
    L("IMAP, push", 500, 700, 70)
    d.edge(pers, pg, DEP + "exitX=0.45;exitY=1;entryX=0.5;entryY=0;")
    L("SQLAlchemy", 1050, 680)
    d.edge(notif, wp, DEP + "exitX=0.8;exitY=1;entryX=0.5;entryY=0;", points=[(1471, 700), (1427, 700)])
    L("VAPID", 1440, 720, 50)
    d.edge(B["Assistant"], gq, DEP + "exitX=1;exitY=0.5;entryX=0.5;entryY=1;", points=[(1530, 265), (1530, 850), (1255, 850)])
    L("chat completions", 1380, 852, 120)
    return d


def deployment():
    d = Diagram("Deployment Diagram", 1500, 920)
    d.frame("<b>deployment</b> Tally as deployed (free tiers)", 10, 10, 1480, 900, tab_w=330)
    node = lambda t, x, y, w, h: d.vertex(t, x, y, w, h, "shape=cube;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;"
                                                          "darkOpacity=0.05;darkOpacity2=0.1;size=14;verticalAlign=top;"
                                                          f"fillColor={FILL};strokeColor=#000000;")
    art = lambda t, x, y, w=220: d.vertex(f"«artifact»<br>{t}", x, y, w, 46,
                                          "shape=note;size=12;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#000000;")
    L = lambda t, x, y, w=150: d.text(t, x, y, w, 18, align="left")
    phone = node("«device»<br><b>Phone or computer</b>", 40, 70, 330, 300)
    node("«execution environment»<br><b>Browser / installed PWA</b>", 60, 140, 290, 210)
    art("React bundle (Vite build)", 90, 210)
    art("sw.js, manifest.webmanifest", 90, 280)
    gh = node("«node»<br><b>GitHub</b>", 40, 600, 330, 200)
    art("repository hamxa296/Tally", 80, 660, 250)
    art("Actions CI (tests, end-to-end)", 80, 720, 250)
    web = node("«node»<br><b>Vercel: tally-web</b><br>static hosting + CDN", 520, 70, 320, 220)
    art("index.html, assets/*", 570, 170)
    d.text("rewrites /api/* to tally-api", 530, 230, 300, 30)
    apin = node("«node»<br><b>Vercel: tally-api</b><br>Python serverless functions, region bom1", 520, 380, 320, 270)
    node("«execution environment»<br><b>Python 3.12 runtime</b>", 540, 460, 280, 170)
    art("FastAPI app (app/main.py)", 570, 530)
    art("Alembic migrations (run at build)", 570, 580)
    dbn = node("«node»<br><b>Neon: PostgreSQL 16</b>", 520, 720, 320, 140)
    art("tally database", 570, 790)
    gg = node("«node»<br><b>Google</b>", 960, 60, 300, 300)
    art("Gmail inbox tallyapp.inbox", 1000, 140)
    art("Pub/Sub topic tally-inbox", 1000, 210)
    art("OAuth client (sign-in)", 1000, 280)
    gq = node("«node»<br><b>Groq cloud</b><br>LLM API", 960, 410, 300, 90)
    wp = node("«node»<br><b>Web Push services</b><br>Apple, Google, Mozilla", 960, 545, 300, 90)
    cj = node("«node»<br><b>cron-job.org</b><br>scheduler", 960, 690, 300, 90)
    d.edge(phone, web, PATH + "exitX=1;exitY=0.3;entryX=0;entryY=0.4;")
    L("HTTPS", 420, 136, 60)
    d.edge(phone, apin, PATH + "exitX=0.7;exitY=1;entryX=0;entryY=0.3;", points=[(271, 461)])
    L("HTTPS /api (via rewrite)", 290, 440, 170)
    d.edge(web, apin, PATH + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
    L("rewrite", 686, 325, 60)
    d.edge(apin, dbn, PATH + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
    L("TCP/TLS 5432 (pooled)", 686, 680, 160)
    d.edge(apin, gg, PATH + "exitX=1;exitY=0.12;entryX=0;entryY=0.85;", points=[(900, 412), (900, 315)])
    L("IMAP/TLS 993; HTTPS push", 860, 362, 100)
    d.edge(apin, gq, PATH + "exitX=1;exitY=0.3;entryX=0;entryY=0.5;", points=[(900, 461), (900, 455)])
    L("HTTPS", 905, 436, 50)
    d.edge(apin, wp, PATH + "exitX=1;exitY=0.75;entryX=0;entryY=0.5;", points=[(900, 582), (900, 590)])
    L("HTTPS (VAPID)", 860, 598, 100)
    d.edge(cj, apin, PATH + "exitX=0;exitY=0.5;entryX=1;entryY=0.93;", points=[(880, 735), (880, 631)])
    L("HTTPS POST every 5 minutes", 860, 740, 100)
    d.edge(wp, phone, PATH + "exitX=1;exitY=0.5;entryX=0;entryY=0.9;", points=[(1300, 590), (1300, 885), (25, 885), (25, 340)])
    L("push (to the service worker)", 1100, 866, 200)
    d.edge(gh, web, PATH + "exitX=1;exitY=0.15;entryX=0;entryY=0.75;", points=[(450, 630), (450, 235)])
    d.edge(gh, apin, PATH + "exitX=1;exitY=0.15;entryX=0;entryY=0.9;", points=[(450, 630), (450, 623)])
    L("deploy on push to main", 380, 605, 160)
    return d


def state_inbox():
    d = Diagram("State Diagram (linked inbox)", 1100, 760)
    d.frame("<b>state</b> Linked Inbox (ForwardingSource) Lifecycle", 10, 10, 1080, 740, tab_w=330)
    O = "edgeStyle=orthogonalEdgeStyle;html=1;endArrow=open;endSize=9;rounded=0;labelBackgroundColor=#ffffff;align=left;"
    s1 = d.start(180, 70)
    s2 = d.start(780, 70)
    conf = d.state("Confirming", 115, 170)
    appr = d.state("Awaiting approval", 715, 170, w=160)
    act = d.state("Active", 415, 380)
    blk = d.state("Blocked", 715, 380)
    fin = d.final(477, 660)
    d.edge(s1, conf, O, "Gmail confirmation email<br>arrives, DKIM verified")
    d.edge(s2, appr, O, "Unknown inbox forwards<br>an alert / user is notified")
    d.edge(conf, act, O + "exitX=0.5;exitY=1;entryX=0;entryY=0.5;", "First verified bank alert<br>from this inbox", points=[(190, 398)])
    d.edge(appr, act, O + "exitX=0.25;exitY=1;entryX=1;entryY=0.25;", "User approves", points=[(755, 300), (600, 300), (600, 389)])
    d.edge(appr, blk, O + "exitX=0.75;exitY=1;entryX=0.75;entryY=0;", "User blocks")
    d.edge(act, blk, O + "exitX=1;exitY=0.75;entryX=0;entryY=0.75;align=center;verticalAlign=top;", "User blocks")
    d.edge(blk, act, O + "exitX=0;exitY=0.25;entryX=1;entryY=0.5;align=center;verticalAlign=bottom;", "User approves", points=[(650, 389), (650, 398)])
    d.edge(act, act, O, "Alert arrives / posted,<br>lastAlertAt updated", points=[(530, 470), (560, 470), (560, 380)])
    d.edge(blk, blk, O, "Mail from it / refused<br>without asking again", points=[(790, 470), (830, 470), (830, 416)])
    d.edge(appr, appr, O, "More mail / held,<br>not used", points=[(930, 188), (930, 140), (840, 140)])
    d.edge(act, fin, O + "exitX=0.5;exitY=1;entryX=0.5;entryY=0;", "User removes the inbox")
    d.edge(blk, fin, O + "exitX=0.5;exitY=1;entryX=1;entryY=0.5;", "User removes", points=[(790, 673)])
    d.edge(conf, fin, O + "exitX=0.3;exitY=1;entryX=0;entryY=0.5;", "User removes", points=[(160, 673)])
    d.text("Removing an inbox that keeps forwarding brings it back as Awaiting approval (REQ-ING-16, REQ-ING-17).", 40, 700, 700, 24, align="left")
    return d


if __name__ == "__main__":
    for fn, name in ((erd, "16-er-diagram"), (architecture, "17-architecture"), (component, "18-component-diagram"),
                     (deployment, "19-deployment-diagram"), (state_inbox, "20-state-linked-inbox")):
        fn().save(f"out/{name}.drawio")
