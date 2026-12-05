"""Guard hardening: an exchange returning None must not corrupt guard state."""

from mm.agents.base import Agent
from mm.risk.guard import Limits, RiskGuard
from mm.types import Book, Side

B, S = Side.BUY, Side.SELL


class NoneOnceEx:
    """Fake exchange: first place_quote returns None, subsequent calls succeed."""

    def __init__(self):
        self.t, self.mid, self.calls, self.cancelled = 0, 100, 0, []

    def now(self):
        return self.t

    def book(self, depth=1):
        return Book(((self.mid - 1, 1),), ((self.mid + 1, 1),))

    def place_quote(self, side, price, size):
        self.calls += 1
        return None if self.calls == 1 else 1000 + self.calls

    def cancel(self, oid):
        self.cancelled.append(oid)


class Null(Agent):
    pass


def test_exchange_none_not_recorded_and_rate_window_not_consumed():
    ex = NoneOnceEx()
    g = RiskGuard(Null(), Limits(max_msgs_per_s=1, max_inventory=100))
    g.bind(ex)
    gate = g.s.ex
    # first attempt: exchange returns None after passing all guard checks
    assert gate.place_quote(B, 99, 1) is None
    assert g.rejects["exchange_none"] == 1
    assert g.open == {}  # no open[None] recorded
    # rate window (cap 1/s) was not consumed: the next quote reaches the
    # exchange and succeeds instead of being rate-rejected
    oid = gate.place_quote(B, 99, 1)
    assert oid is not None and ex.calls == 2
    assert g.rejects["rate"] == 0
    assert list(g.open) == [oid]
