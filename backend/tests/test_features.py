"""Each person's own Tally: the parts they picked in the questionnaire, and everything else kept out of sight."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.models import AlertLog, Intent, Notification, PotKind, User
from app.services import features, ledger, mailbox, notify, reports, suggest
from tests.conftest import make_user
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_mailbox import SETTINGS, bank_mail, confirmation, fresh, fwd, me, txns  # noqa: F401
from tests.test_suggest import sorted_, txn, w  # noqa: F401


def pick(client, h, *parts):
    r = client.patch("/auth/me", json={"features": list(parts)}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def only(db, uid, *parts):
    features.save(db, db.get(User, uid), parts)


# --- the choice itself ---------------------------------------------------------------------

def test_a_new_person_has_not_answered_yet_and_sees_everything(client):
    h = signup(client)
    me_ = client.get("/auth/me", headers=h).json()
    assert me_["setup_done"] is False and me_["features"] == list(features.ALL)


def test_loans_only_is_remembered(client):
    h = signup(client)
    out = pick(client, h, "loans")
    assert out["features"] == ["loans"] and out["setup_done"] is True
    assert client.get("/auth/me", headers=h).json()["features"] == ["loans"]
    assert client.get("/home", headers=h).json()["user"]["features"] == ["loans"]
    # another setting saved later doesn't touch the choice
    client.patch("/auth/me", json={"display_name": "Hamza"}, headers=h)
    assert client.get("/auth/me", headers=h).json()["features"] == ["loans"]


def test_parts_that_need_accounts_go_with_them():
    assert features.clean(["bank", "loans", "pots"]) == ["loans"]
    assert features.clean(["bank", "money", "money"]) == ["money", "bank"]


@pytest.mark.parametrize("parts", [[], ["pots"], ["plan", "bank"]])
def test_an_empty_tally_is_refused(client, parts):
    h = signup(client)
    assert client.patch("/auth/me", json={"features": parts}, headers=h).status_code == 400
    assert client.get("/auth/me", headers=h).json()["setup_done"] is False


def test_unknown_parts_are_refused(client):
    assert client.patch("/auth/me", json={"features": ["crypto"]}, headers=signup(client)).status_code == 422


def test_everyone_here_before_the_questionnaire_keeps_everything(tmp_path, monkeypatch):
    """The migration answers for existing people, so nobody loses a screen or is asked anything."""
    import os

    from alembic import command
    from alembic.config import Config

    from app.config import get_settings
    from app.db import make_engine
    from tests.test_migrations import ROOT
    url = f"sqlite:///{tmp_path}/m.db"
    monkeypatch.setenv("TALLY_DATABASE_URL", url)
    get_settings.cache_clear()
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    try:
        command.upgrade(cfg, "c4e1a7d93b52")
        eng = make_engine(url)
        with eng.begin() as c:
            cols = [r[1] for r in c.execute(text("PRAGMA table_info(users)")) if r[3] and r[4] is None and not r[5]]
            fill = {"email": "old@example.com", "password_hash": "x"}
            vals = {k: fill.get(k, "2026-01-01 00:00:00" if k.endswith("_at") else 0) for k in cols} | fill
            c.execute(text(f"INSERT INTO users ({', '.join(vals)}) VALUES ({', '.join(':' + k for k in vals)})"), vals)
        command.upgrade(cfg, "d7f2b8c41e65")
        with eng.connect() as c:
            assert c.execute(text("SELECT features FROM users")).scalar_one() == ",".join(features.ALL)
        eng.dispose()
    finally:
        get_settings.cache_clear()


# --- turning things off never loses anything ------------------------------------------------

def test_off_and_on_again_brings_everything_back(client):
    h = signup(client)
    setup_workspace(client, h)
    before = {k: client.get(k, headers=h).json() for k in ("/accounts", "/pots", "/summary", "/transactions")}
    pick(client, h, "loans")
    pick(client, h, *features.ALL)
    assert {k: client.get(k, headers=h).json() for k in before} == before


# --- without pots ---------------------------------------------------------------------------

def test_without_pots_home_shows_one_balance(client):
    h = signup(client)
    setup_workspace(client, h)   # PKR 35,000.50, 20,000 of it in a protected pot
    assert client.get("/summary", headers=h).json()["available"] == "15000.50"
    pick(client, h, "money")
    s = client.get("/summary", headers=h).json()
    assert (s["available"], s["combined_balance"], s["reserved"]) == ("35000.50", "35000.50", "0.00")


def test_without_pots_a_payment_is_sorted_with_no_pot_named(client):
    h = signup(client)
    a = client.post("/accounts", json={"name": "Cash", "kind": "cash", "opening_balance": "100"}, headers=h).json()
    pick(client, h, "money")
    # More than "Not in a pot" could cover: with no pots there is nothing to refuse it for.
    t = client.post("/transactions", json={"account_id": a["id"], "direction": "debit", "amount": "250",
                                           "occurred_at": "2026-12-01T10:00:00Z"}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase"}, headers=h)
    assert r.status_code == 200, r.text
    assert client.post(f"/transactions/{t['id']}/reassign", json={"intent": "other"}, headers=h).status_code == 200
    assert client.post(f"/transactions/{t['id']}/unassign", headers=h).status_code == 200
    # with pots on, the pot is still asked for
    pick(client, h, "money", "pots")
    assert client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase"}, headers=h).status_code == 400


def test_without_pots_transfers_ask_for_no_pot_move(db, user):
    from app.models import AccountKind, Direction
    a = ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 500_000)
    b = ledger.create_account(db, user.id, "NayaPay", AccountKind.wallet, 100_000)
    ledger.create_pot(db, user.id, "Food", False, a.id)
    ledger.create_pot(db, user.id, "Trips", False, b.id)
    only(db, user.id, "money")
    out = txn_in(db, user.id, a.id, Direction.debit)
    inc = txn_in(db, user.id, b.id, Direction.credit)
    ledger.link_as_transfer(db, user.id, out.id, inc.id)
    db.refresh(out)
    assert out.pot_move_pending is False
    assert ledger.balances(db, user.id).total_accounts == ledger.balances(db, user.id).total_pots


def txn_in(db, uid, account_id, direction, amount=50_000):
    t, _ = ledger.record_transaction(db, uid, account_id, amount, direction, datetime(2026, 12, 1, tzinfo=timezone.utc))
    return t


def test_without_pots_a_suggestion_says_what_not_where(db, w):
    for i in range(3):
        sorted_(db, w, w.mess, day=i)
    t = txn(db, w, day=5)
    only(db, w.u.id, "money")
    [s] = suggest.suggest_pending(db, w.u.id)
    unalloc = ledger.system_pot(db, w.u.id, PotKind.unallocated)
    assert (s.transaction_id, s.intent, s.pot_id) == (t.id, Intent.purchase, unalloc.id)
    assert s.explanation == "You marked Ali Store as spending before." and s.flags == []


def test_without_pots_no_limit_on_a_pot_is_shown_or_warned_about(client):
    h = signup(client)
    _, _, _, everyday = setup_workspace(client, h)
    client.put("/limits", json={"pot_id": everyday["id"], "period": "month", "amount": "100"}, headers=h)
    client.put("/limits", json={"period": "month", "amount": "900"}, headers=h)
    assert len(client.get("/limits", headers=h).json()) == 2
    pick(client, h, "money", "plan")
    [x] = client.get("/limits", headers=h).json()
    assert x["pot_id"] is None


# --- without loans --------------------------------------------------------------------------

def test_without_loans_none_is_suggested(db, w):
    from app.models import Direction, LoanDirection
    from app.services import loans
    loans.create_loan(db, w.u.id, direction=LoanDirection.lent, person="Ali Khan", principal=45_000,
                      started_at=datetime(2026, 10, 1, tzinfo=timezone.utc))
    t = txn(db, w, who="ALI KHAN", direction=Direction.credit)
    assert [s.provider for s in suggest.suggest_pending(db, w.u.id)] == ["loans"]
    only(db, w.u.id, "money", "pots")
    assert suggest.suggest_pending(db, w.u.id) == [] and t.id


# --- without bank alerts --------------------------------------------------------------------

def test_without_bank_alerts_a_forwarded_email_is_not_read_or_recorded(db, me, fwd):  # noqa: F811
    only(db, me.id, "loans", "money", "pots", "plan")
    n = txns(db, me.id)
    assert mailbox.handle(db, bank_mail(fwd.token), SETTINGS) == "paused"
    assert mailbox.handle(db, confirmation(fwd.token, source="other@gmail.com"), SETTINGS) == "paused"
    assert txns(db, me.id) == n and len(mailbox.sources(db, me.id)) == 1
    assert [x.outcome for x in db.scalars(select(AlertLog).where(AlertLog.user_id == me.id))] == ["paused"] * 2
    only(db, me.id, *features.ALL)
    assert mailbox.handle(db, bank_mail(fwd.token), SETTINGS) == "posted"


# --- notifications --------------------------------------------------------------------------

def test_no_notification_about_a_part_that_is_off(db, user):
    from app.models import Commitment
    db.add(Commitment(user_id=user.id, name="Mess", amount=500_000, due_date=date.today() + timedelta(days=1)))
    db.commit()
    only(db, user.id, "loans")
    assert notify.notify(db, user.id, "limit", "Over", link="/plan") is None
    notify.tick(db)
    assert db.scalars(select(Notification).where(Notification.user_id == user.id)).all() == []
    assert notify.notify(db, user.id, "friend", "Ali added a loan", link="/loans") is not None


def test_older_notifications_for_a_hidden_part_stop_counting(client, db):
    h = signup(client)
    uid = client.get("/auth/me", headers=h).json()["id"]
    notify.notify(db, uid, "limit", "Over your Food limit", link="/plan")
    notify.notify(db, uid, "friend", "Ali added a loan", link="/loans")
    db.commit()
    assert client.get("/notifications", headers=h).json()["unread"] == 2
    pick(client, h, "loans")
    out = client.get("/notifications", headers=h).json()
    assert out["unread"] == 1 and [n["title"] for n in out["items"]] == ["Ali added a loan"]
    assert client.get("/home", headers=h).json()["unread"] == 1


def test_push_switches_match_the_parts_and_hidden_choices_survive(client):
    h = signup(client)
    client.patch("/notifications/settings", json={"push_off": ["limit", "friend"]}, headers=h)
    pick(client, h, "loans")
    kinds = {k["kind"]: k for k in client.get("/notifications/settings", headers=h).json()["kinds"]}
    assert set(kinds) == {"friend", "due"} and kinds["due"]["label"] == "Loans due"
    client.patch("/notifications/settings", json={"push_off": []}, headers=h)
    pick(client, h, *features.ALL)
    kinds = {k["kind"]: k["push"] for k in client.get("/notifications/settings", headers=h).json()["kinds"]}
    assert kinds["friend"] is True and kinds["limit"] is False and len(kinds) == len(notify.KINDS)


# --- home -----------------------------------------------------------------------------------

def test_loans_only_home_has_nothing_to_review_and_no_bills(client):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    client.post("/transactions", json={"account_id": a["id"], "direction": "debit", "amount": "250",
                                       "occurred_at": "2026-12-01T10:00:00Z"}, headers=h)
    client.post("/commitments", json={"name": "Mess", "amount": "500", "due_date": str(date.today())}, headers=h)
    client.post("/loans", json={"direction": "lent", "person": "Ali", "amount": "700"}, headers=h)
    home = client.get("/home", headers=h).json()
    assert home["to_review"] == 1 and len(home["bills"]) == 1
    pick(client, h, "loans")
    home = client.get("/home", headers=h).json()
    assert home["to_review"] == 0 and home["bills"] == [] and home["limits"] == []
    assert home["loans"]["owed_to_me"] == "700.00"


def test_reports_free_now_follows_the_choice(db, user):
    from app.models import AccountKind
    ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 300_000)
    p = ledger.create_pot(db, user.id, "Savings", True)
    ledger.reallocate(db, user.id, ledger.system_pot(db, user.id, PotKind.unallocated).id, p.id, 200_000)
    assert reports.free_to_spend(db, user.id) == 100_000
    only(db, user.id, "money")
    assert reports.free_to_spend(db, user.id) == 300_000
    assert make_user(db, "b@example.com").features is None
