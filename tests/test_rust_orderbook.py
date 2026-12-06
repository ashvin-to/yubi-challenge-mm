"""Rust OrderBook must match Python OrderBook on identical op streams."""

import random

import pytest

pytest.importorskip("mm_rustext")

from mm.agents.toxic_as import TUNED, ToxicAS  # noqa: E402
from mm.orderbook import OrderBook  # noqa: E402
from mm.rust_adapters import RustOrderBook  # noqa: E402
from mm.scenarios import build_scenario  # noqa: E402
from mm.types import Order, Side  # noqa: E402

B, S = Side.BUY, Side.SELL
OWNERS = ("u0", "u1", "u2", "u3")


def test_rust_orderbook_matches_python():
    for seed in range(3):
        rng = random.Random(20_000 + seed)
        py, ru = OrderBook(), RustOrderBook()
        submitted = []
        for i in range(1, 5001):
            if submitted and rng.random() < 0.35:
                oid = rng.randint(1, i + 100) if rng.random() < 0.3 else rng.choice(submitted)
                assert py.cancel(oid) == ru.cancel(oid), f"seed {seed} op {i} cancel({oid})"
            else:
                fields = (i, rng.choice(OWNERS), rng.choice((B, S)),
                          rng.randint(98, 102), rng.randint(1, 6),
                          "IOC" if rng.random() < 0.3 else "GTC")
                submitted.append(i)
                fp, sp = py.submit(Order(*fields), i)
                fr, sr = ru.submit(Order(*fields), i)
                assert fp == fr, f"seed {seed} op {i} fills: {fp} vs {fr}"
                assert sp == sr, f"seed {seed} op {i} stp: {sp} vs {sr}"
            assert py.snapshot(5) == ru.snapshot(5), f"seed {seed} op {i} snapshot"
            assert py.best_bid() == ru.best_bid() and py.best_ask() == ru.best_ask()
            if i % 100 == 0:
                py.check_invariants()
                ru.check_invariants()


def test_rust_orderbook_batch_matches_sequential():
    rng = random.Random(99)
    fields = [(i, rng.choice(OWNERS), rng.choice((B, S)), rng.randint(98, 102),
               rng.randint(1, 6), "IOC" if rng.random() < 0.3 else "GTC")
              for i in range(1, 3001)]
    seq, bat = RustOrderBook(), RustOrderBook()
    seq_out = [seq.submit(Order(*f), i) for i, f in enumerate(fields, 1)]
    bat_out = bat.submit_batch([Order(*f) for f in fields], list(range(1, len(fields) + 1)))
    assert bat_out == seq_out
    assert seq.snapshot(5) == bat.snapshot(5)


def test_rust_book_matches_reference_100k():
    from tests.reference_book import ReferenceBook

    for seed in range(5):
        rng = random.Random(10_000 + seed)
        ru, ref = RustOrderBook(), ReferenceBook()
        submitted = []
        for i in range(1, 20_001):
            if submitted and rng.random() < 0.35:
                oid = rng.randint(1, i + 1000) if rng.random() < 0.3 else rng.choice(submitted)
                assert ru.cancel(oid) == ref.cancel(oid), f"seed {seed} op {i} cancel({oid})"
            else:
                fields = (i, rng.choice(OWNERS), rng.choice((B, S)), rng.randint(98, 102),
                          rng.randint(1, 6), "IOC" if rng.random() < 0.3 else "GTC")
                submitted.append(i)
                fr, sr = ru.submit(Order(*fields), i)
                fread, sread = ref.submit(Order(*fields), i)
                assert fr == fread, f"seed {seed} op {i} fills"
                assert sr == sread, f"seed {seed} op {i} stp"
            assert ru.snapshot(5) == ref.snapshot(5), f"seed {seed} op {i} snapshot"
            if i % 100 == 0:
                ru.check_invariants()


def test_rust_orderbook_inside_engine():
    e = build_scenario(0, ToxicAS(size=2, **TUNED), "adversarial")
    e.book = RustOrderBook()
    e.run(60 * 10**6)
    assert len(e.fills) > 0
    assert sum(e.pos.values()) == 0
    assert sum(e.cash.values()) == 0
    e.book.check_invariants()
