from bisect import bisect_left, insort
from collections import deque

from .types import Book, Fill, Order, Side


class OrderBook:
    """Price-time priority LOB. Integer ticks. Self-trade prevention: cancel resting."""

    def __init__(self):
        self.levels = {Side.BUY: {}, Side.SELL: {}}  # price -> deque[Order]
        self.prices = {Side.BUY: [], Side.SELL: []}  # sorted ascending
        self.index = {}  # resting order id -> Order

    def best_bid(self):
        p = self.prices[Side.BUY]
        return p[-1] if p else None

    def best_ask(self):
        p = self.prices[Side.SELL]
        return p[0] if p else None

    def _best(self, side):
        p = self.prices[side]
        if not p:
            return None
        return p[-1] if side == Side.BUY else p[0]

    def _trim(self, side, price):
        if not self.levels[side][price]:
            del self.levels[side][price]
            ps = self.prices[side]
            ps.pop(bisect_left(ps, price))

    def _rest(self, o):
        lv = self.levels[o.side]
        if o.price not in lv:
            lv[o.price] = deque()
            insort(self.prices[o.side], o.price)
        lv[o.price].append(o)
        self.index[o.id] = o

    def submit(self, o: Order, ts: int):
        """Returns (fills, stp_cancelled_resting_ids)."""
        if o.size <= 0 or o.price <= 0:
            raise ValueError("bad order")
        fills, stp = [], []
        opp = Side(-o.side)
        while o.size > 0:
            bp = self._best(opp)
            if bp is None or (o.price < bp if o.side == Side.BUY else o.price > bp):
                break
            q = self.levels[opp][bp]
            maker = q[0]
            if maker.owner == o.owner:
                q.popleft()
                del self.index[maker.id]
                stp.append(maker.id)
                self._trim(opp, bp)
                continue
            n = min(o.size, maker.size)
            fills.append(Fill(ts, bp, n, o.side, o.owner, maker.owner, o.id, maker.id))
            o.size -= n
            maker.size -= n
            if maker.size == 0:
                q.popleft()
                del self.index[maker.id]
                self._trim(opp, bp)
        if o.size > 0 and o.tif == "GTC":
            self._rest(o)
        return fills, stp

    def cancel(self, oid: int) -> bool:
        o = self.index.pop(oid, None)
        if o is None:
            return False
        self.levels[o.side][o.price].remove(o)
        self._trim(o.side, o.price)
        return True

    def snapshot(self, depth=5) -> Book:
        bids = tuple(
            (p, sum(x.size for x in self.levels[Side.BUY][p]))
            for p in reversed(self.prices[Side.BUY][-depth:])
        )
        asks = tuple(
            (p, sum(x.size for x in self.levels[Side.SELL][p]))
            for p in self.prices[Side.SELL][:depth]
        )
        return Book(bids, asks)
