"""Offline evaluation of suggestion providers (REQ-SUG-07, SCL SC-01).

Chronological split: transactions are replayed in time order; each one in the test part is predicted
using ONLY the confirmed transactions that came before it (no peeking at the future). Reports:
  accuracy     share of suggestions whose intent and pot both match what the user chose
  intent_acc   share whose intent matches
  coverage     share of test transactions that got any suggestion
  corrections_per_100   test transactions the user still has to fix or sort by hand, per 100
  latency_ms   mean time per suggestion call
"""
import time
from dataclasses import dataclass

from app.models import Pot, Transaction
from app.services.suggest import PayeeBaseline, Suggester, _when


@dataclass
class Report:
    provider: str
    train: int
    test: int
    suggested: int
    correct: int
    intent_correct: int
    latency_ms: float

    @property
    def coverage(self) -> float:
        return self.suggested / self.test if self.test else 0.0

    @property
    def accuracy(self) -> float:
        return self.correct / self.suggested if self.suggested else 0.0

    @property
    def intent_accuracy(self) -> float:
        return self.intent_correct / self.suggested if self.suggested else 0.0

    @property
    def corrections_per_100(self) -> float:
        return 100 * (self.test - self.correct) / self.test if self.test else 0.0

    def row(self) -> str:
        return (f"{self.provider:<16} test={self.test:<5} coverage={self.coverage:6.1%} accuracy={self.accuracy:6.1%} "
                f"intent={self.intent_accuracy:6.1%} corrections/100={self.corrections_per_100:5.1f} "
                f"latency={self.latency_ms:.2f}ms")


def evaluate(labelled: list[Transaction], pots: dict[int, Pot], suggester: Suggester | None = None,
             test_share: float = 0.3) -> Report:
    """`labelled` = the user's confirmed transactions (intent set). Nothing is written anywhere."""
    suggester = suggester or PayeeBaseline()
    rows = sorted((t for t in labelled if t.intent is not None), key=_when)
    cut = int(len(rows) * (1 - test_share))
    suggested = correct = intent_ok = 0
    elapsed = 0.0
    for i in range(cut, len(rows)):
        t = rows[i]
        history = rows[:i][::-1]  # newest first, strictly before t
        start = time.perf_counter()
        try:
            s = suggester.suggest(t, history, pots)
        except Exception:  # noqa: BLE001
            s = None
        elapsed += time.perf_counter() - start
        if s is None:
            continue
        suggested += 1
        intent_ok += s.intent == t.intent
        correct += s.intent == t.intent and s.pot_id == t.pot_id
    n = len(rows) - cut
    return Report(getattr(suggester, "name", "?"), cut, n, suggested, correct, intent_ok,
                  1000 * elapsed / n if n else 0.0)
