"""Running signed-volume aggregate stays exact vs from-scratch recompute."""

import random

from mm.agents.toxicity import ToxicityMonitor
from mm.types import Side, Trade


def test_running_signed_vol_matches_recompute():
    rng = random.Random(7)
    mon = ToxicityMonitor()
    now = 0
    for _ in range(5000):
        now += rng.randint(0, 20_000)
        mon.on_trade(Trade(now, 10_000, rng.randint(1, 9), rng.choice((Side.BUY, Side.SELL))))
        if rng.random() < 0.5:
            mon.update(now, 10_000)  # triggers window expiry/pruning
        expected = sum(s for _, s in mon.trades)
        assert mon._signed_vol == expected
        assert mon.flow_sign() == ((expected > 0) - (expected < 0))
