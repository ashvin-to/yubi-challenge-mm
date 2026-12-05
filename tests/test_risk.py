import random

from mm.agents.base import Agent
from mm.demo import build
from mm.risk.guard import Limits, RiskGuard
from mm.types import AgentFill, Book, Side

B, S = Side.BUY, Side.SELL


class FakeEx:
    def __init__(self):
        self.t, self.mid, self.n, self.cancelled = 0, 100, 0, []

    def now(self):
        return self.t

    def book(self, depth=1):
        return Book(((self.mid - 1, 1),), ((self.mid + 1, 1),))

    def place_quote(self, side, price, size):
        self.n += 1
        return self.n

    def cancel(self, oid):
        self.cancelled.append(oid)


class Null(Agent):
    pass


def mk(**kw):
    ex = FakeEx()
    g = RiskGuard(Null(), Limits(**kw))
    g.bind(ex)
    return ex, g, g.s.ex


def test_inventory_ceiling_counts_open_orders():
    ex, g, gate = mk(max_inventory=3, max_order_size=2)
    assert gate.place_quote(B, 99, 2) is not None
    assert gate.place_quote(B, 99, 2) is None
    assert g.rejects["inventory"] == 1


def test_size_and_fat_finger():
    ex, g, gate = mk(max_order_size=2, max_price_dev=5)
    assert gate.place_quote(B, 99, 3) is None
    assert gate.place_quote(B, 10, 1) is None
    assert g.rejects["size"] == 1 and g.rejects["fat_finger"] == 1


def test_rate_limit_window():
    ex, g, gate = mk(max_msgs_per_s=3, max_inventory=100)
    assert [gate.place_quote(B, 99, 1) is not None for _ in range(4)] == [True, True, True, False]
    ex.t += 1_100_000
    assert gate.place_quote(B, 99, 1) is not None


def test_kill_switch_is_reduce_only():
    ex, g, gate = mk(max_drawdown=10)
    g.on_fill(AgentFill(0, 1, B, 100, 5))  # long 5 @ 100
    ex.mid = 90  # equity = -500 + 450 = -50, drawdown 50 > 10
    g.on_timer()
    assert g.killed
    assert gate.place_quote(B, 89, 1) is None
    assert gate.place_quote(S, 91, 1) is not None
    assert gate.place_quote(S, 91, 5) is None  # would flip the position


class Spam(Agent):
    def __init__(self):
        super().__init__()
        self.r = random.Random(3)

    def on_timer(self):
        m = self.ex.book(1).mid
        if m is None:
            return
        for _ in range(3):
            self.ex.place_quote(self.r.choice((B, S)), int(m) + self.r.randint(-4, 4),
                                self.r.randint(1, 9))


def test_hard_inventory_bound_under_hostile_strategy():
    e = build(5, Spam(), Limits(max_inventory=10, max_order_size=3, max_drawdown=10**9))
    for t in range(1, 3001):
        e.run(t * 10_000)
        assert abs(e.pos["mm"]) <= 10  # authoritative exchange-side position
