"""Adaptive spread floor: reacts to markout adversity, relaxes when benign."""

from mm.agents.adaptive import AdaptiveToxicAS
from mm.agents.toxic_as import TUNED

KW = dict(size=2, **TUNED)


def test_floor_relaxes_to_lo_when_benign_and_rises_when_adverse():
    a = AdaptiveToxicAS(floor_lo=1.0, floor_hi=10.0, adv_scale=3.0, **KW)
    a.var = 0.01  # small delta/2 so the floor binds
    a.mon.markout = 0.0
    _r, half = a._rh(10_000)
    assert a.current_floor == 1.0 and half == 1.0
    a.mon.markout = -3.0  # adv = 1.0
    _r, half = a._rh(10_000)
    assert a.current_floor == 10.0 and half == 10.0
    a.mon.markout = -1.5  # adv = 0.5
    _r, half = a._rh(10_000)
    assert a.current_floor == 5.5 and half == 5.5
    a.mon.markout = 2.0  # profitable markouts: floor stays at lo
    _r, half = a._rh(10_000)
    assert a.current_floor == 1.0


def test_adaptive_floor_never_below_lo_or_above_hi():
    a = AdaptiveToxicAS(floor_lo=2.0, floor_hi=8.0, adv_scale=3.0, **KW)
    a.var = 0.01
    for mo in (-100.0, -3.0, -1.0, 0.0, 5.0):
        a.mon.markout = mo
        a._rh(10_000)
        assert 2.0 <= a.current_floor <= 8.0
