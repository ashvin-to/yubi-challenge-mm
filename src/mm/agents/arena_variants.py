"""Arena-defense candidates (opt-in subclasses; ToxicAS/ASAgent defaults unchanged).

C1 SoftToxToxicAS, C2 TouchImproveToxicAS, C3 PennyMatchToxicAS override only
quoting parameters / quote_pair adjustment. C4 (jitter) is plain ToxicAS plus
the Engine timer_jitter knob, wired in arena experiments — no class needed.
RandomQuoteAgent is the test-pool opponent from ARENA_PROTOCOL.md.
"""

import random

from ..types import Side
from .base import Agent
from .toxic_as import TUNED, ToxicAS

FLOOR_TICKS = 3  # minimum half-spread distance from mid for C2/C3 adjustments


class SoftToxToxicAS(ToxicAS):
    """C1: gentler toxicity response (pull higher threshold, shorter cooldown, less widening)."""

    def __init__(self, size=2, **kw):
        params = {**TUNED, **kw}
        for k in ("pull_thr", "cooldown_us", "widen"):
            params.pop(k, None)
        super().__init__(size=size, pull_thr=0.95, cooldown_us=100_000, widen=2.0, **params)


def _own_price(agent, side):
    oid = agent._quote.get(side)
    entry = agent._live.get(oid) if oid is not None else None
    return entry[1] if entry else None


def _competitor_touch(agent, book5, side):
    """Best bid/ask price excluding the level at our own resting quote."""
    levels = book5.bids if side == Side.BUY else book5.asks
    own = _own_price(agent, side)
    for price, _size in levels:
        if own is not None and price == own:
            continue
        return price
    return None


class TouchImproveToxicAS(ToxicAS):
    """C2: when calm and low-inventory, step one tick inside the competitor touch."""

    def quote_pair(self, bid, ask, size, max_pos, book):
        if self.mon.score() < 0.3 and abs(self.q) <= max_pos / 2:
            b5 = self.ex.book(5)
            m = b5.mid
            if m is not None:
                comp_bid = _competitor_touch(self, b5, Side.BUY)
                if comp_bid is not None:
                    imp = comp_bid + 1
                    if imp > bid and imp <= m - FLOOR_TICKS:
                        bid = imp
                comp_ask = _competitor_touch(self, b5, Side.SELL)
                if comp_ask is not None:
                    imp = comp_ask - 1
                    if imp < ask and imp >= m + FLOOR_TICKS:
                        ask = imp
        return super().quote_pair(bid, ask, size, max_pos, book)


class PennyMatchToxicAS(ToxicAS):
    """C3: if a competitor undercuts our resting quote by one tick, reprice to match it."""

    def quote_pair(self, bid, ask, size, max_pos, book):
        b5 = self.ex.book(5)
        m = b5.mid
        if m is not None:
            own_bid = _own_price(self, Side.BUY)
            comp_bid = _competitor_touch(self, b5, Side.BUY)
            if (own_bid is not None and comp_bid == own_bid + 1
                    and m - comp_bid >= FLOOR_TICKS and comp_bid > bid):
                bid = comp_bid
            own_ask = _own_price(self, Side.SELL)
            comp_ask = _competitor_touch(self, b5, Side.SELL)
            if (own_ask is not None and comp_ask == own_ask - 1
                    and comp_ask - m >= FLOOR_TICKS and comp_ask < ask):
                ask = comp_ask
        return super().quote_pair(bid, ask, size, max_pos, book)


class RandomQuoteAgent(Agent):
    """Test-pool opponent: seeded random quotes near mid (behind its own RiskGuard)."""

    def __init__(self, seed=12345):
        super().__init__()
        self.r = random.Random(seed)

    def on_timer(self):
        m = self.ex.book(1).mid
        if m is None:
            return
        for _ in range(3):
            side = self.r.choice((Side.BUY, Side.SELL))
            self.ex.place_quote(side, int(m) + self.r.randint(-4, 4), self.r.randint(1, 9))
