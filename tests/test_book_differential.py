"""Differential test: OrderBook vs naive reference, identical observable behavior."""

import random

from mm.orderbook import OrderBook
from mm.types import Order, Side
from tests.reference_book import ReferenceBook

OWNERS = ("u0", "u1", "u2", "u3")
SEEDS = range(5)
OPS_PER_SEED = 20_000


def run_seed(seed):
    rng = random.Random(10_000 + seed)
    book, ref = OrderBook(), ReferenceBook()
    submitted = []

    def fresh(order_id, owner, side, price, size, tif):
        return (Order(order_id, owner, side, price, size, tif),
                Order(order_id, owner, side, price, size, tif))

    for i in range(1, OPS_PER_SEED + 1):
        if submitted and rng.random() < 0.35:
            # cancel: mostly submitted ids (live, filled, or already cancelled),
            # sometimes a genuinely unknown id
            if rng.random() < 0.3:
                oid = rng.randint(1, i + 1000)
            else:
                oid = rng.choice(submitted)
            got = book.cancel(oid)
            want = ref.cancel(oid)
            assert got == want, f"seed {seed} op {i}: cancel({oid}) book={got} ref={want}"
        else:
            owner = rng.choice(OWNERS)
            side = rng.choice((Side.BUY, Side.SELL))
            price = rng.randint(98, 102)  # narrow band: levels collide constantly
            size = rng.randint(1, 6)
            tif = "IOC" if rng.random() < 0.3 else "GTC"
            oid = i
            submitted.append(oid)
            o_book, o_ref = fresh(oid, owner, side, price, size, tif)
            fills_b, stp_b = book.submit(o_book, i)
            fills_r, stp_r = ref.submit(o_ref, i)
            assert fills_b == fills_r, (
                f"seed {seed} op {i}: fills differ\n book={fills_b}\n ref ={fills_r}")
            assert stp_b == stp_r, f"seed {seed} op {i}: stp book={stp_b} ref={stp_r}"
        snap_b, snap_r = book.snapshot(5), ref.snapshot(5)
        assert snap_b == snap_r, (
            f"seed {seed} op {i}: snapshot differs\n book={snap_b}\n ref ={snap_r}")
        if i % 100 == 0:
            book.check_invariants()
    book.check_invariants()


def test_orderbook_matches_reference_5x20000():
    for seed in SEEDS:
        run_seed(seed)
