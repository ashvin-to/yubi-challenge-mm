import pytest

from mm.agents.fixed_spread import FixedSpread
from mm.engine import Engine
from mm.orderbook import OrderBook
from mm.risk.guard import Limits, RiskGuard
from mm.types import Order, Side

B, S = Side.BUY, Side.SELL


def test_agent_is_silent_on_empty_book():
    e = Engine(0)
    g = RiskGuard(FixedSpread(), Limits())
    e.add_agent("mm", g)
    e.run(1_000_000)
    assert not e.book.index and not g.open


def test_one_sided_book_no_quotes():
    e = Engine(0)
    e.add_agent("mm", RiskGuard(FixedSpread(), Limits()))
    e.book.submit(Order(e.next_id(), "x", B, 9_990, 1), 0)
    e.run(1_000_000)
    assert all(o.owner != "mm" for o in e.book.index.values())


def test_bad_orders_rejected():
    b = OrderBook()
    for sz, px in ((0, 100), (-1, 100), (1, 0)):
        with pytest.raises(ValueError):
            b.submit(Order(1, "a", B, px, sz), 0)


def test_cancel_unknown_and_foreign_orders():
    e = Engine(0)
    e.book.submit(Order(1, "alice", B, 99, 1), 0)
    e.cancel(1, "mallory")  # not the owner: order stays
    assert 1 in e.book.index
    e.cancel(12345, "alice")  # unknown id: no crash
    e.cancel(1, "alice")
    assert 1 not in e.book.index


def test_marketable_ioc_against_empty_side_is_noop():
    b = OrderBook()
    fills, _ = b.submit(Order(1, "a", B, 10**9, 5, "IOC"), 0)
    assert fills == [] and not b.index
