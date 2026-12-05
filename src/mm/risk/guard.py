from collections import Counter, deque
from dataclasses import dataclass

from ..agents.base import Agent
from ..exchange.adapter import ExchangeAdapter
from ..types import Side


@dataclass(frozen=True)
class Limits:
    max_inventory: int = 20
    max_order_size: int = 5
    max_msgs_per_s: int = 200
    max_price_dev: int = 50  # fat-finger band around mid, in ticks
    max_drawdown: int = 5_000  # in tick*units
    max_book_age_us: int | None = None  # stale-book rejection; None = disabled (sim exchanges have no book_age_us)


class _Gate(ExchangeAdapter):
    """What the strategy sees instead of the raw exchange."""

    def __init__(self, g):
        self._g = g

    def now(self):
        return self._g.ex.now()

    def book(self, depth=5):
        return self._g.ex.book(depth)

    def place_quote(self, side, price, size):
        return self._g._place(side, price, size)

    def cancel(self, oid):
        self._g.ex.cancel(oid)  # cancels are never blocked


class RiskGuard(Agent):
    """
    Independent of strategy. Invariants:
      I1 |position| <= max_inventory ALWAYS (counts every unacked open order, so in-flight cancels can't leak)
      I2 size <= max_order_size, I3 price within fat-finger band, I4 placements/sec <= cap
      I5 after drawdown breach: cancel all, reduce-only quoting that can never flip position
    """

    def __init__(self, strategy, limits=Limits()):
        super().__init__()
        self.s, self.lim = strategy, limits
        self.pos = self.cash = 0
        self.peak = 0.0
        self.open = {}  # oid -> [side, remaining]
        self.killed = False
        self.rejects = Counter()
        self._msgs = deque()

    def bind(self, ex):
        self.ex = ex
        self.s.bind(_Gate(self))

    def _rej(self, why):
        self.rejects[why] += 1
        return None

    def _place(self, side, price, size):
        lim, now = self.lim, self.ex.now()
        if size <= 0 or size > lim.max_order_size:
            return self._rej("size")
        if price <= 0:
            return self._rej("price")
        # Stale-book check: only live exchanges expose book_age_us(); sim
        # exchanges don't, so this is a no-op there (behavior unchanged).
        age_fn = getattr(self.ex, "book_age_us", None)
        max_age = getattr(lim, "max_book_age_us", None)
        if age_fn is not None and max_age is not None:
            age = age_fn() if callable(age_fn) else age_fn
            if age > max_age:
                return self._rej("stale_book")
        mid = self.ex.book(1).mid
        if mid is not None and abs(price - mid) > lim.max_price_dev:
            return self._rej("fat_finger")
        ob = sum(r for s, r in self.open.values() if s == Side.BUY)
        os_ = sum(r for s, r in self.open.values() if s == Side.SELL)
        if self.killed:
            ok = (side == Side.BUY and ob + size <= -self.pos) or \
                 (side == Side.SELL and os_ + size <= self.pos)
            if not ok:
                return self._rej("killed")
        elif side == Side.BUY and self.pos + ob + size > lim.max_inventory:
            return self._rej("inventory")
        elif side == Side.SELL and self.pos - os_ - size < -lim.max_inventory:
            return self._rej("inventory")
        while self._msgs and self._msgs[0] <= now - 1_000_000:
            self._msgs.popleft()
        if len(self._msgs) >= lim.max_msgs_per_s:
            return self._rej("rate")
        self._msgs.append(now)
        oid = self.ex.place_quote(side, price, size)
        if oid is None:  # exchange refused after our checks: undo rate stamp, record nothing
            self._msgs.pop()
            return self._rej("exchange_none")
        self.open[oid] = [side, size]
        return oid

    def _check_dd(self):
        mid = self.ex.book(1).mid
        if mid is None:
            return
        eq = self.cash + self.pos * mid
        self.peak = max(self.peak, eq)
        if not self.killed and self.peak - eq > self.lim.max_drawdown:
            self.killed = True
            for oid in list(self.open):
                self.ex.cancel(oid)

    # ---- callbacks (guard sees everything first, then forwards)
    def on_fill(self, f):
        self.pos += f.side * f.size
        self.cash -= f.side * f.price * f.size
        e = self.open.get(f.order_id)
        if e:
            e[1] -= f.size
            if e[1] <= 0:
                del self.open[f.order_id]
        self._check_dd()
        self.s.on_fill(f)

    def on_cancel(self, oid):
        self.open.pop(oid, None)
        self.s.on_cancel(oid)

    def on_trade(self, t):
        self.s.on_trade(t)

    def on_timer(self):
        self._check_dd()
        self.s.on_timer()
