"""Deliberately naive reference LOB: plain list, linear scans, sort on demand.

Identical semantics to mm.orderbook.OrderBook (price-time priority, IOC,
cancel-resting self-trade prevention, partial fills, cancel(unknown)=False),
implemented the slow obvious way for differential testing.
"""

from mm.types import Fill, Side


class ReferenceBook:
    def __init__(self):
        self._resting = []  # list of [seq, Order], arrival order
        self._seq = 0

    def _best_opposite(self, side):
        opp = Side(-side)
        prices = [o.price for _, o in self._resting if o.side == opp]
        if not prices:
            return None
        return max(prices) if opp == Side.BUY else min(prices)

    def submit(self, o, ts):
        if o.size <= 0 or o.price <= 0:
            raise ValueError("bad order")
        fills, stp = [], []
        while o.size > 0:
            bp = self._best_opposite(o.side)
            if bp is None or (o.price < bp if o.side == Side.BUY else o.price > bp):
                break
            # earliest arrival at the best opposite price
            maker_entry = min((e for e in self._resting
                               if e[1].side == Side(-o.side) and e[1].price == bp),
                              key=lambda e: e[0])
            maker = maker_entry[1]
            if maker.owner == o.owner:  # STP: cancel resting, keep scanning
                self._resting.remove(maker_entry)
                stp.append(maker.id)
                continue
            n = min(o.size, maker.size)
            fills.append(Fill(ts, bp, n, o.side, o.owner, maker.owner, o.id, maker.id))
            o.size -= n
            maker.size -= n
            if maker.size == 0:
                self._resting.remove(maker_entry)
        if o.size > 0 and o.tif == "GTC":
            self._seq += 1
            self._resting.append([self._seq, o])
        return fills, stp

    def cancel(self, oid) -> bool:
        for i, (_, o) in enumerate(self._resting):
            if o.id == oid:
                del self._resting[i]
                return True
        return False

    def snapshot(self, depth=5):
        bids_map, asks_map = {}, {}
        for _, o in self._resting:
            m = bids_map if o.side == Side.BUY else asks_map
            m[o.price] = m.get(o.price, 0) + o.size
        bids = tuple(sorted(bids_map.items(), reverse=True)[:depth])
        asks = tuple(sorted(asks_map.items())[:depth])
        from mm.types import Book
        return Book(bids, asks)

    def best_bid(self):
        prices = [o.price for _, o in self._resting if o.side == Side.BUY]
        return max(prices) if prices else None

    def best_ask(self):
        prices = [o.price for _, o in self._resting if o.side == Side.SELL]
        return min(prices) if prices else None
