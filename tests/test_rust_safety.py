"""Rust FFI safety: invalid/extreme inputs raise Python exceptions, never abort."""

import math

import pytest

pytest.importorskip("mm_rustext")

import mm_rustext  # noqa: E402

from mm.rust_adapters import RustOrderBook  # noqa: E402

I64MAX = 2**63 - 1


def test_submit2_rejects_bad_inputs():
    b = RustOrderBook()
    bad_calls = [
        (1, -1, -1, 100, 1, True, 0),       # negative owner id
        (1, 10**9, -1, 100, 1, True, 0),    # owner id above cap
        (1, 0, 0, 100, 1, True, 0),         # side 0
        (1, 0, 2, 100, 1, True, 0),         # side 2
        (1, 0, -1, 0, 1, True, 0),          # price 0
        (1, 0, -1, -5, 1, True, 0),         # negative price
        (1, 0, -1, 100, 0, True, 0),        # size 0
        (1, 0, -1, 100, -1, True, 0),       # negative size
    ]
    for args in bad_calls:
        with pytest.raises(Exception):
            b._b.submit2(*args)
    assert b.snapshot(5).bids == () and b.snapshot(5).asks == ()  # nothing rested


def test_submit2_i64_extremes_raise_not_abort():
    b = RustOrderBook()
    # one maximal order rests fine
    b._b.submit2(1, 0, -1, I64MAX, I64MAX, True, 0)
    assert b.snapshot(5).asks == ((I64MAX, I64MAX),)
    # a second maximal order at the same price would overflow the level total
    with pytest.raises(Exception):
        b._b.submit2(2, 0, -1, I64MAX, I64MAX, True, 0)
    assert b._b.totals_match()
    # Python ints beyond i64 are rejected by the FFI conversion itself
    with pytest.raises(Exception):
        b._b.submit2(3, 0, -1, 2**70, 1, True, 0)


def test_submit_batch_prevalidates_atomically():
    b = RustOrderBook()
    from mm.types import Order, Side

    ops = [Order(1, "a", Side.SELL, 100, 1), Order(2, "a", Side.SELL, 100, 0)]
    with pytest.raises(Exception):
        b.submit_batch(ops, [0, 0])
    assert b.snapshot(5).asks == ()  # first op was not applied


def test_as_rh_rejects_nonfinite_and_bad_params():
    base = [10_000.0, 0, 4.0, 1.0, 1.5, 1.0, 5.0, 2.0]
    variants = []
    for idx, val in [(0, math.nan), (2, math.nan), (2, math.inf), (3, 0.0), (3, -1.0),
                     (4, 0.0), (4, -1.5), (5, math.inf), (6, math.nan)]:
        v = list(base)
        v[idx] = val
        variants.append(v)
    variants.append(base[:-1] + [math.nan])  # max_skew NaN
    for args in variants:
        with pytest.raises(ValueError):
            mm_rustext.as_rh(*args)


def test_monitor_rejects_invalid_inputs():
    with pytest.raises(Exception):
        mm_rustext.ToxicityMonitor(bucket_vol=0)
    m = mm_rustext.ToxicityMonitor()
    with pytest.raises(Exception):
        m.update(0, math.nan)
    with pytest.raises(Exception):
        m.on_trade(0, -1, 1)
    with pytest.raises(Exception):
        m.on_trade(0, 1, 0)
