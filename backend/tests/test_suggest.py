"""Suggestions (SRS 4.5): payee baseline, schema/evidence validation, safety flags, read-only."""
from datetime import datetime, timedelta, timezone

import pytest

from app.models import PotKind, AccountKind, Direction, Intent, JournalEntry, TxnStatus
from app.services import ledger, suggest
from app.services.suggest import PayeeBaseline, Suggestion
from tests.conftest import make_user

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def w(db):
    u = make_user(db)
    acct = ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 5_000_000, identifier="1111", institution="meezan")
    mess = ledger.create_pot(db, u.id, "Mess")
    treats = ledger.create_pot(db, u.id, "Treats")
    savings = ledger.create_pot(db, u.id, "Savings", protected=True)
    unalloc_ = ledger.system_pot(db, u.id, PotKind.unallocated)
    for p in (mess, treats, savings):  # pots need money to pay for things (REQ-LED-17)
        ledger.reallocate(db, u.id, unalloc_.id, p.id, 1_500_000)
    return type("W", (), dict(u=u, acct=acct, mess=mess, treats=treats, savings=savings))


def txn(db, w, who="Ali Store", amount=45_000, direction=Direction.debit, day=0):
    t, _ = ledger.record_transaction(db, w.u.id, w.acct.id, amount, direction, T0 + timedelta(days=day, minutes=amount % 997),
                                     counterparty=who)
    return t


def sorted_(db, w, pot, intent=Intent.purchase, **kw):
    t = txn(db, w, **kw)
    ledger.assign_transaction(db, w.u.id, t.id, intent, pot.id if pot else None)
    return t


def test_suggests_most_used_pot_with_evidence(db, w):
    a = sorted_(db, w, w.mess, day=1)
    b = sorted_(db, w, w.mess, day=2, amount=30_000)
    sorted_(db, w, w.treats, day=3, amount=20_000)
    new = txn(db, w, day=4, amount=50_000)
    [s] = suggest.suggest_pending(db, w.u.id)
    assert s.transaction_id == new.id and s.intent == Intent.purchase and s.pot_id == w.mess.id
    assert set(s.evidence_ids) == {a.id, b.id} and s.confidence == pytest.approx(0.67, abs=0.01)
    assert "Mess 2 times" in s.explanation and s.flags == []


def test_first_time_payee_gets_no_suggestion(db, w):
    sorted_(db, w, w.mess, day=1)
    txn(db, w, who="Someone New", day=2)
    assert suggest.suggest_pending(db, w.u.id) == []


def test_direction_must_match(db, w):
    sorted_(db, w, w.mess, day=1)
    txn(db, w, direction=Direction.credit, day=2)
    assert suggest.suggest_pending(db, w.u.id) == []


def test_flags_for_thin_history_loans_and_protected(db, w):
    sorted_(db, w, w.mess, intent=Intent.loan_given, who="Bilal", day=1)
    sorted_(db, w, w.savings, intent=Intent.income, who="Abbu", direction=Direction.credit, day=1, amount=1_000_000)
    txn(db, w, who="Bilal", day=2)
    txn(db, w, who="Abbu", direction=Direction.credit, day=2, amount=900_000)
    flags = {s.explanation.split()[2]: s.flags for s in suggest.suggest_pending(db, w.u.id)}
    assert set(flags["Bilal"]) == {"loan", "little_history"}
    assert set(flags["Abbu"]) == {"protected_pot", "little_history"}


def test_suggestions_never_write(db, w):
    sorted_(db, w, w.mess, day=1)
    t = txn(db, w, day=2)
    before = db.query(JournalEntry).count()
    assert suggest.suggest_pending(db, w.u.id)
    db.refresh(t)
    assert t.status == TxnStatus.pending and db.query(JournalEntry).count() == before


class Fake:
    name = "fake"

    def __init__(self, make):
        self.make = make

    def suggest(self, txn, history, pots):
        return self.make(txn, history, pots)


@pytest.mark.parametrize("bad", [
    lambda t, h, p: Suggestion(t.id, Intent.purchase, 999, "x", [h[0].id], 1, "fake"),          # unknown pot
    lambda t, h, p: Suggestion(t.id, Intent.purchase, None, "x", [h[0].id], 1, "fake"),         # pot missing
    lambda t, h, p: Suggestion(t.id, Intent.own_transfer, list(p)[0], "x", [h[0].id], 1, "fake"),  # pot on no-pot intent
    lambda t, h, p: Suggestion(t.id, Intent.income, list(p)[0], "x", [h[0].id], 1, "fake"),     # income on money out
    lambda t, h, p: Suggestion(t.id, Intent.purchase, list(p)[0], "x", [123456], 1, "fake"),    # invented evidence
    lambda t, h, p: Suggestion(t.id, Intent.purchase, list(p)[0], "x", [], 1, "fake"),          # no evidence
    lambda t, h, p: Suggestion(t.id, Intent.purchase, list(p)[0], "", [h[0].id], 1, "fake"),    # empty explanation
    lambda t, h, p: Suggestion(t.id + 1, Intent.purchase, list(p)[0], "x", [h[0].id], 1, "fake"),  # wrong txn
    lambda t, h, p: Suggestion(t.id, "purchase", list(p)[0], "x", [h[0].id], 1, "fake"),        # not an Intent
    lambda t, h, p: 1 / 0,                                                                        # provider crashes
])
def test_invalid_model_output_is_dropped(db, w, bad):
    sorted_(db, w, w.mess, day=1)
    txn(db, w, day=2)
    assert suggest.suggest_pending(db, w.u.id, Fake(bad)) == []


def test_other_users_history_is_never_used(db, w):
    other = make_user(db, "o@example.com")
    acct = ledger.create_account(db, other.id, "X", AccountKind.bank, 100)
    pot = ledger.create_pot(db, other.id, "Theirs")
    ledger.reallocate(db, other.id, ledger.system_pot(db, other.id, PotKind.unallocated).id, pot.id, 100)
    t, _ = ledger.record_transaction(db, other.id, acct.id, 100, Direction.debit, T0, counterparty="Ali Store")
    ledger.assign_transaction(db, other.id, t.id, Intent.purchase, pot.id)
    txn(db, w, day=2)
    assert suggest.suggest_pending(db, w.u.id) == []




def test_chronological_evaluation_never_peeks_ahead(db, w):
    from app.services.evaluate import evaluate
    # Ali Store always Mess, Cafe always Treats; the last Cafe transaction is the first Cafe ever in the
    # test part only if history were leaked, so coverage must reflect only past data.
    for d in range(7):
        sorted_(db, w, w.mess, day=d, amount=10_000 + d)
    sorted_(db, w, w.treats, who="Cafe", day=8, amount=5_000)
    sorted_(db, w, w.treats, who="Cafe", day=9, amount=5_001)
    sorted_(db, w, w.mess, who="Cafe", day=10, amount=5_002)   # user changed their mind
    labelled = suggest.history_for(db, w.u.id)
    pots = {p.id: p for p in [w.mess, w.treats, w.savings]}
    r = evaluate(labelled, pots, test_share=0.3)
    assert (r.train, r.test) == (7, 3)
    # test = Cafe d8 (no prior Cafe -> no suggestion), Cafe d9 (-> Treats, correct), Cafe d10 (-> Treats, wrong)
    assert (r.suggested, r.correct, r.intent_correct) == (2, 1, 2)
    assert r.coverage == pytest.approx(2 / 3) and r.corrections_per_100 == pytest.approx(200 / 3)


def _history(db, w):
    i = 0
    for who, pot in [("Daewoo Express", w.treats), ("Daewoo Express Islamabad", w.treats), ("Faisal Movers", w.treats),
                     ("GIKI Cafe", w.mess), ("GIKI Tuck Shop", w.mess), ("Ali Store", w.mess), ("Ali Store", w.mess),
                     ("Cafe Hut", w.mess), ("Tuck Shop", w.mess), ("Daewoo Express", w.treats), ("Faisal Movers", w.treats)]:
        i += 1
        sorted_(db, w, pot, who=who, day=i, amount=10_000 + i)


def test_naive_bayes_handles_unseen_payee_by_similar_words(db, w):
    from app.services.suggest import NaiveBayes
    _history(db, w)
    new = txn(db, w, who="Daewoo Express Lahore", day=20, amount=12_345)
    [s] = suggest.suggest_pending(db, w.u.id, NaiveBayes())
    assert s.transaction_id == new.id and s.pot_id == w.treats.id and s.provider == "naive_bayes"
    assert "Daewoo Express" in s.explanation and s.evidence_ids


def test_naive_bayes_does_not_guess_from_amount_alone(db, w):
    from app.services.suggest import NaiveBayes
    _history(db, w)
    txn(db, w, who="Zzz Unknown", day=20)
    assert suggest.suggest_pending(db, w.u.id, NaiveBayes()) == []


def test_naive_bayes_needs_enough_history(db, w):
    from app.services.suggest import NaiveBayes
    for i in range(5):
        sorted_(db, w, w.mess, who="GIKI Cafe", day=i, amount=1000 + i)
    txn(db, w, who="GIKI Cafe", day=9)
    assert suggest.suggest_pending(db, w.u.id, NaiveBayes()) == []


def test_default_combines_baseline_then_classifier(db, w):
    _history(db, w)
    exact = txn(db, w, who="Ali Store", day=20)
    similar = txn(db, w, who="Daewoo Express Lahore", day=21, amount=12_345)
    got = {s.transaction_id: s.provider for s in suggest.suggest_pending(db, w.u.id)}
    assert got == {exact.id: "payee_baseline", similar.id: "naive_bayes"}


# ---------------------------------------------------------------- how much Tally decides (REQ-SUG-09)
from app.services import autosort  # noqa: E402

LATER = datetime.now(timezone.utc) + timedelta(hours=25)   # a day after Tally first saw the transactions


def test_nothing_is_sorted_automatically_unless_the_user_asked(db, w):
    sorted_(db, w, w.mess, day=1); sorted_(db, w, w.mess, day=2, amount=30_000)
    new = txn(db, w, day=4, amount=50_000)
    assert autosort.apply_due(db, w.u, LATER) == [] and new.status == TxnStatus.pending   # default is "ask"


def test_auto_mode_applies_an_unanswered_suggestion_after_a_day_and_marks_it(db, w):
    sorted_(db, w, w.mess, day=1); sorted_(db, w, w.mess, day=2, amount=30_000)
    new = txn(db, w, day=4, amount=50_000)
    w.u.sort_mode = "auto"; db.commit()
    assert autosort.apply_due(db, w.u) == [] and new.status == TxnStatus.pending       # the user still has time
    assert [t.id for t in autosort.apply_due(db, w.u, LATER)] == [new.id]
    db.refresh(new)
    assert (new.status, new.intent, new.pot_id, new.auto_sorted) == (TxnStatus.assigned, Intent.purchase, w.mess.id, True)
    b = ledger.balances(db, w.u.id)
    assert b.total_accounts == b.total_pots
    ledger.unassign_transaction(db, w.u.id, new.id)                                     # undo puts it back in Review
    db.refresh(new)
    assert new.status == TxnStatus.pending and new.auto_sorted is False


def test_auto_mode_never_decides_protected_pots_loans_or_thin_history(db, w):
    sorted_(db, w, w.savings, who="Fee Office", day=1); sorted_(db, w, w.savings, who="Fee Office", day=2, amount=30_000)
    sorted_(db, w, w.mess, intent=Intent.loan_given, who="Bilal", day=1); sorted_(db, w, w.mess, intent=Intent.loan_given, who="Bilal", day=2, amount=20_000)
    sorted_(db, w, w.treats, who="Cafe", day=1)
    waiting = [txn(db, w, who="Fee Office", day=5, amount=70_000), txn(db, w, who="Bilal", day=5, amount=10_000),
               txn(db, w, who="Cafe", day=5, amount=9_000), txn(db, w, who="Never Seen", day=5, amount=8_000)]
    w.u.sort_mode = "auto"; db.commit()
    assert autosort.apply_due(db, w.u, LATER) == []
    assert all(t.status == TxnStatus.pending for t in waiting)


def test_follows_a_changed_habit_and_skips_archived_pots(db, w):
    for d in (1, 2, 3):
        sorted_(db, w, w.mess, day=d, amount=10_000 + d)
    sorted_(db, w, w.treats, day=4, amount=20_001)
    sorted_(db, w, w.treats, day=5, amount=20_002)
    txn(db, w, day=6, amount=50_000)
    [s] = suggest.suggest_pending(db, w.u.id)
    assert s.pot_id == w.treats.id and "2 times" in s.explanation   # the last two agree: follow them
    w.treats.archived = True
    db.commit()
    [s] = suggest.suggest_pending(db, w.u.id)
    assert s.pot_id == w.mess.id                                     # archived pot: next best, not nothing
