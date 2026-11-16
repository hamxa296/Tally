"""Loans kept in step between two paired Tally users (REQ-P2P-01..06)."""
from tests.test_api import client, signup  # noqa: F401  (client is a fixture)


def _loans(client, h):
    return client.get("/loans", headers=h).json()["loans"]


def _pair(client, a, b, name="Hassan"):
    loan = client.post("/loans", json={"direction": "lent", "person": name, "amount": "5000", "note": "burger"}, headers=a).json()
    tok = client.post(f"/people/{loan['person_id']}/invite", headers=a).json()["token"]
    seen = client.get(f"/pair/{tok}", headers=b).json()
    assert seen["owner_name"] == "hamza" and seen["own"] is False
    r = client.post(f"/pair/{tok}", json={}, headers=b)
    assert r.status_code == 200 and r.json()["linked"] and r.json()["name"] == "hamza"
    return loan, tok


def test_pair_once_then_loans_and_repayments_flow_both_ways(client):
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    loan, tok = _pair(client, a, b)
    # the loan Hamza had already recorded arrives on Hassan's side for review
    [mine] = _loans(client, b)
    assert mine["direction"] == "borrowed" and mine["amount"] == "5000.00" and mine["review"] == "confirm"
    assert mine["person"] == "hamza" and mine["linked"] and mine["note"] == "burger"
    assert client.post(f"/loans/{mine['id']}/review", json={"action": "confirm"}, headers=b).json()["review"] is None
    # the link is used up; pairing again is refused
    assert client.post(f"/pair/{tok}", json={}, headers=b).status_code == 400
    # no pairing per loan: a new loan just appears on the other side
    client.post("/loans", json={"direction": "lent", "person": "hamza", "amount": "1000"}, headers=b)  # Hassan lent Hamza 1,000
    theirs = [l for l in _loans(client, a) if l["direction"] == "borrowed"]
    assert len(theirs) == 1 and theirs[0]["review"] == "confirm" and theirs[0]["person"] == "Hassan"
    people = {p["name"]: p for p in client.get("/people", headers=a).json()}
    assert people["Hassan"]["net"] == "4000.00" and people["Hassan"]["linked"]
    # Hassan repays: Hamza's loan updates and Hamza is asked to confirm the repayment
    client.post(f"/loans/{mine['id']}/payments", json={"amount": "2000", "note": "half"}, headers=b)
    hl = next(l for l in _loans(client, a) if l["id"] == loan["id"])
    assert hl["paid"] == "2000.00" and hl["payments"][0]["review"] == "confirm" and hl["payments"][0]["note"] == "half"
    pid = hl["payments"][0]["id"]
    r = client.post(f"/loans/{loan['id']}/review", json={"action": "confirm", "payment_id": pid}, headers=a)
    assert r.json()["payments"][0]["review"] is None


def test_proposals_are_accepted_or_kept_by_the_other_side(client):
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    loan, _ = _pair(client, a, b)
    [mine] = _loans(client, b)
    r = client.post(f"/loans/{mine['id']}/review", json={"action": "propose", "amount": "4000"}, headers=b)
    assert r.json()["review"] == "waiting" and r.json()["proposed_amount"] == "4000.00"
    hl = _loans(client, a)[0]
    assert hl["review"] == "proposal" and "4,000" in hl["review_note"]
    client.post(f"/loans/{loan['id']}/review", json={"action": "keep"}, headers=a)
    assert _loans(client, a)[0]["review"] is None
    again = _loans(client, b)[0]
    assert again["review"] == "confirm" and "kept PKR 5,000" in again["review_note"]
    client.post(f"/loans/{mine['id']}/review", json={"action": "propose", "amount": "4000"}, headers=b)
    client.post(f"/loans/{loan['id']}/review", json={"action": "accept"}, headers=a)
    assert _loans(client, a)[0]["amount"] == "4000.00" and _loans(client, b)[0]["amount"] == "4000.00"
    assert _loans(client, b)[0]["review"] is None
    # a repayment proposal works the same way
    client.post(f"/loans/{loan['id']}/payments", json={"amount": "1000"}, headers=a)
    pay = _loans(client, b)[0]["payments"][0]
    client.post(f"/loans/{mine['id']}/review", json={"action": "propose", "amount": "800", "payment_id": pay["id"]}, headers=b)
    hp = _loans(client, a)[0]["payments"][0]
    assert hp["review"] == "proposal" and hp["proposed_amount"] == "800.00"
    client.post(f"/loans/{loan['id']}/review", json={"action": "accept", "payment_id": hp["id"]}, headers=a)
    assert _loans(client, a)[0]["paid"] == "800.00" and _loans(client, b)[0]["paid"] == "800.00"


def test_edits_and_deletes_reach_the_other_side(client):
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    loan, _ = _pair(client, a, b)
    mine = _loans(client, b)[0]
    client.post(f"/loans/{mine['id']}/review", json={"action": "confirm"}, headers=b)
    client.patch(f"/loans/{loan['id']}", json={"amount": "6000"}, headers=a)
    m = _loans(client, b)[0]
    assert m["amount"] == "6000.00" and m["review"] == "confirm" and "changed the amount" in m["review_note"]
    client.post(f"/loans/{loan['id']}/payments", json={"amount": "500"}, headers=a)
    hp = _loans(client, a)[0]["payments"][0]
    client.delete(f"/loans/{loan['id']}/payments/{hp['id']}", headers=a)
    assert _loans(client, b)[0]["payments"] == []
    client.delete(f"/loans/{loan['id']}", headers=a)
    m = _loans(client, b)[0]
    assert m["review"] == "notice" and not m["linked"] and "deleted this loan" in m["review_note"]
    client.post(f"/loans/{m['id']}/review", json={"action": "ok"}, headers=b)
    assert _loans(client, b)[0]["review"] is None
    # a removed copy tells the side that made it
    client.post("/loans", json={"direction": "lent", "person": "Hassan", "amount": "300"}, headers=a)
    new = next(l for l in _loans(client, b) if l["amount"] == "300.00")
    assert client.post(f"/loans/{new['id']}/review", json={"action": "remove"}, headers=b).status_code == 200
    mine_a = next(l for l in _loans(client, a) if l["amount"] == "300.00")
    assert mine_a["review"] == "notice" and "isn't right" in mine_a["review_note"]


def test_pairing_guards_and_unlink(client):
    a, b, c = signup(client, "hamza@example.com"), signup(client, "hassan@example.com"), signup(client, "c@example.com")
    loan = client.post("/loans", json={"direction": "lent", "person": "Hassan", "amount": "5000"}, headers=a).json()
    tok = client.post(f"/people/{loan['person_id']}/invite", headers=a).json()["token"]
    assert client.get(f"/pair/{tok}", headers=a).json()["own"] is True
    assert client.post(f"/pair/{tok}", json={}, headers=a).status_code == 400
    assert client.get("/pair/nope", headers=b).status_code == 400
    # Hassan already has a "Hamza" with an old loan: he picks it, and that loan goes to Hamza too
    old = client.post("/loans", json={"direction": "lent", "person": "Hamza A", "amount": "200"}, headers=b).json()
    assert client.post(f"/pair/{tok}", json={"person_id": old["person_id"]}, headers=b).json()["name"] == "Hamza A"
    assert {l["amount"] for l in _loans(client, a)} == {"5000.00", "200.00"}
    # a second link between the same two people is refused
    other = client.post("/loans", json={"direction": "lent", "person": "Hassan2", "amount": "1"}, headers=a).json()
    t2 = client.post(f"/people/{other['person_id']}/invite", headers=a).json()["token"]
    assert client.post(f"/pair/{t2}", json={}, headers=b).status_code == 400
    assert client.post(f"/pair/{t2}", json={}, headers=c).status_code == 200
    # a linked person can't be merged away or have loans moved off them
    assert client.post(f"/people/{loan['person_id']}/merge", json={"into_id": other["person_id"]}, headers=a).status_code == 400
    assert client.patch(f"/loans/{loan['id']}", json={"person": "Ali"}, headers=a).status_code == 400
    # unlink: each keeps their copy, the other is told, and new loans stay put
    r = client.post(f"/people/{loan['person_id']}/unpair", headers=a)
    assert r.status_code == 200 and not r.json()["linked"]
    hb = [l for l in _loans(client, b) if l["direction"] == "borrowed"][0]
    assert hb["review"] == "notice" and "unlinked" in hb["review_note"] and not hb["linked"]
    n = len(_loans(client, b))
    client.post("/loans", json={"direction": "lent", "person": "Hassan", "amount": "50"}, headers=a)
    assert len(_loans(client, b)) == n


def test_deleting_an_account_leaves_the_other_side_its_copy(client):
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    _pair(client, a, b)
    r = client.request("DELETE", "/auth/me", json={"confirm": "DELETE"}, headers=a)
    assert r.status_code in (200, 204), r.text
    m = _loans(client, b)[0]
    assert m["review"] == "notice" and "closed their Tally" in m["review_note"]


def test_settling_up_closes_both_loans_and_the_other_side_is_asked(client):
    """REQ-LON-14 with REQ-P2P-03: paying the net clears both loans, and a linked friend sees both repayments."""
    from tests.test_api import setup_workspace
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    acct, _, _, everyday = setup_workspace(client, a)
    owe = client.post("/loans", json={"direction": "borrowed", "person": "Hassan Raza", "amount": "170"}, headers=a).json()
    client.post("/loans", json={"direction": "lent", "person": "Hassan Raza", "amount": "70"}, headers=a)
    tok = client.post(f"/people/{owe['person_id']}/invite", headers=a).json()["token"]
    client.post(f"/pair/{tok}", json={}, headers=b)
    for l in _loans(client, b):
        client.post(f"/loans/{l['id']}/review", json={"action": "confirm"}, headers=b)

    t = client.post("/transactions", json={"account_id": acct["id"], "amount": "100", "direction": "debit",
                                           "occurred_at": "2026-11-16T16:52:00Z", "counterparty": "Hassan Raza Shaikh"}, headers=a).json()
    tid = t["transaction"]["id"]
    s = next(x for x in client.get("/suggestions", headers=a).json() if x["transaction_id"] == tid)
    assert s["loan_action"] == "settle" and s["person_id"] == owe["person_id"]
    r = client.post(f"/transactions/{tid}/loan", json={"action": "settle", "pot_id": everyday["id"], "person_id": s["person_id"]}, headers=a)
    assert r.status_code == 200, r.text
    assert all(l["settled"] for l in _loans(client, a))
    theirs = _loans(client, b)
    assert all(l["settled"] for l in theirs) and len(theirs) == 2
    assert all(p["review"] == "confirm" for l in theirs for p in l["payments"])   # Hassan is asked about both
    pays = [p for l in theirs for p in l["payments"]]
    assert len({p["settlement_group"] for p in pays}) == 1 and pays[0]["settlement_group"]   # as one settle-up
    assert {p["settlement_cash"] for p in pays} == {"100.00"}                              # Hassan received 100
    mine = [p for l in _loans(client, a) for p in l["payments"]]
    assert {p["settlement_cash"] for p in mine} == {"-100.00"}
    for l in theirs:
        for p in l["payments"]:
            client.post(f"/loans/{l['id']}/review", json={"action": "confirm", "payment_id": p["id"]}, headers=b)
    assert not any(p["review"] for l in _loans(client, b) for p in l["payments"])
