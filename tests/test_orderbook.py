import random

from mm.orderbook import OrderBook
from mm.types import Order, Side

B, S = Side.BUY, Side.SELL


def o(i, owner, side, px, sz, tif="GTC"):
    return Order(i, owner, side, px, sz, tif)


def test_price_time_priority():
    b = OrderBook()
    b.submit(o(1, "a", S, 101, 1), 0)
    b.submit(o(2, "b", S, 100, 1), 0)
    b.submit(o(3, "c", S, 100, 1), 0)
    fills, _ = b.submit(o(4, "d", B, 101, 2), 1)
    assert [(f.maker_order_id, f.price) for f in fills] == [(2, 100), (3, 100)]


def test_partial_fill_rests_remainder():
    b = OrderBook()
    b.submit(o(1, "a", S, 100, 2), 0)
    fills, _ = b.submit(o(2, "b", B, 100, 5), 1)
    assert sum(f.size for f in fills) == 2
    assert b.snapshot().bids == ((100, 3),) and b.best_ask() is None


def test_ioc_never_rests():
    b = OrderBook()
    b.submit(o(1, "a", S, 100, 1), 0)
    b.submit(o(2, "b", B, 100, 5, "IOC"), 1)
    assert b.best_bid() is None


def test_self_trade_prevention_cancels_resting():
    b = OrderBook()
    b.submit(o(1, "a", S, 100, 1), 0)
    fills, stp = b.submit(o(2, "a", B, 100, 1), 1)
    assert fills == [] and stp == [1]
    assert b.best_ask() is None and b.best_bid() == 100


def test_cancel():
    b = OrderBook()
    b.submit(o(1, "a", B, 99, 1), 0)
    assert b.cancel(1) and not b.cancel(1) and b.best_bid() is None


def test_book_never_crossed_fuzz():
    rng = random.Random(1)
    b, live = OrderBook(), []
    for i in range(1, 5001):
        if live and rng.random() < 0.3:
            b.cancel(live.pop(rng.randrange(len(live))))
        else:
            b.submit(o(i, f"u{rng.randint(0, 3)}", rng.choice((B, S)),
                       100 + rng.randint(-5, 5), rng.randint(1, 4),
                       rng.choice(("GTC", "IOC"))), i)
            live.append(i)
        bb, ba = b.best_bid(), b.best_ask()
        assert bb is None or ba is None or bb < ba
        if i % 100 == 0:
            b.check_invariants()
