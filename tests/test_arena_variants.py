"""Candidate quoting logic vs a fake exchange (no crossing, floors, inventory)."""

from mm.agents.arena_variants import PennyMatchToxicAS, SoftToxToxicAS, TouchImproveToxicAS
from mm.agents.toxic_as import TUNED, ToxicAS
from mm.arena import episode
from mm.engine import Engine
from mm.types import Book, Side

B, S = Side.BUY, Side.SELL


class FakeEx:
    def __init__(self, bids, asks):
        self.bids, self.asks = bids, asks
        self.t = 0
        self.placed = []  # (oid, side, price, size)
        self.cancelled = []
        self._next = 0

    def now(self):
        self.t += 10_000
        return self.t

    def book(self, depth=5):
        return Book(tuple(self.bids[:depth]), tuple(self.asks[:depth]))

    def place_quote(self, side, price, size):
        self._next += 1
        self.placed.append((self._next, side, price, size))
        return self._next

    def cancel(self, oid):
        self.cancelled.append(oid)


def placed_prices(ex, side):
    return [p for (_i, s, p, _z) in ex.placed if s == side]


def test_c1_soft_tox_params():
    a = SoftToxToxicAS(size=2, **TUNED)
    assert (a.pull_thr, a.cooldown, a.widen) == (0.95, 100_000, 2.0)
    assert (a.gamma, a.min_half, a.max_skew) == (TUNED["gamma"], TUNED["min_half"], TUNED["max_skew"])


def test_c2_touch_improve_steps_inside_competitor():
    ex = FakeEx(((9995, 5),), ((10004, 5),))  # mid 9999.5, competitor touch 9995/10004
    a = TouchImproveToxicAS(size=2, **TUNED)
    a.bind(ex)
    a.on_timer()
    assert placed_prices(ex, B) == [9996]   # competitor 9995 + 1, still >=3 from mid
    assert placed_prices(ex, S) == [10003]  # competitor 10004 - 1
    assert placed_prices(ex, B)[0] < placed_prices(ex, S)[0]  # no crossing


def test_c2_respects_floor_toxicity_and_inventory_gates():
    # floor: competitor bid 9998 -> improve to 9999 would be <3 from mid 9999.5, hold desired
    ex = FakeEx(((9998, 5),), ((10001, 5),))
    a = TouchImproveToxicAS(size=2, **TUNED)
    a.bind(ex)
    a.on_timer()
    assert placed_prices(ex, B) == [9994]  # unchanged ToxicAS quote (mid 9999.5, half 5)
    # toxicity gate: score 0.67 (>0.3, below pull threshold 0.85) disables improvement;
    # widening (widen*score*0.3 ~= 0.8) moves desired bid to 9993
    ex2 = FakeEx(((9995, 5),), ((10004, 5),))
    a2 = TouchImproveToxicAS(size=2, **TUNED)
    a2.bind(ex2)
    a2.mon.markout = -1.0
    a2.on_timer()
    assert placed_prices(ex2, B) == [9993]
    # inventory gate: |q| > max_pos/2 disables improvement
    ex3 = FakeEx(((9995, 5),), ((10004, 5),))
    a3 = TouchImproveToxicAS(size=2, **TUNED)
    a3.bind(ex3)
    a3.q = 10
    a3.on_timer()
    assert placed_prices(ex3, B) != [9996]


def test_c3_penny_match_reprices_to_competitor():
    ex = FakeEx(((9995, 5),), ((10005, 5),))
    a = PennyMatchToxicAS(size=2, **TUNED)
    a.bind(ex)
    a.on_timer()
    assert placed_prices(ex, B) == [9995] and placed_prices(ex, S) == [10005]
    first_ids = [i for (i, *_r) in ex.placed]
    # competitor undercuts both sides by exactly one tick; mid stays 10000
    ex.bids = ((9996, 5), (9995, 5))
    ex.asks = ((10004, 5), (10005, 5))
    a.on_timer()
    assert placed_prices(ex, B)[-1] == 9996
    assert placed_prices(ex, S)[-1] == 10004
    assert all(i in ex.cancelled for i in first_ids)  # old quotes cancelled on reprice


def test_c3_holds_when_match_would_break_floor():
    # mid = (9996+10001)/2 = 9998.5; matching competitor bid 9996 is only 2.5 ticks
    # from mid (< 3 floor) -> hold the desired quote instead of matching.
    ex = FakeEx(((9996, 5),), ((10001, 5),))
    a = PennyMatchToxicAS(size=2, **TUNED)
    a.bind(ex)
    a._quote[B] = 1
    a._live[1] = [B, 9995, 2]
    a.quote_pair(9990, 10010, 2, 10, ex.book(1))
    assert placed_prices(ex, B) == [9990]


def test_arena_determinism_same_seed_same_digest():
    _r1, e1 = episode(0, secs=30, penny=True)
    _r2, e2 = episode(0, secs=30, penny=True)
    assert e1.digest() == e2.digest()


def test_engine_jitter_knob_deterministic():
    def run():
        e = Engine(3)
        e.add_agent("x", ToxicAS(size=2, **TUNED), timer_jitter=0.2)
        e.run(5 * 10**6)
        return e.digest()

    assert run() == run()
