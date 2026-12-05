from ..types import Side


class Agent:
    """Strategy base. Tracks own inventory and live quotes; provides cancel/replace + sane clamps."""

    def __init__(self):
        self.ex = None
        self.q = 0  # inventory
        self._live = {}  # oid -> [side, price, remaining]
        self._quote = {}  # side -> current oid

    def bind(self, ex):
        self.ex = ex

    def on_timer(self): ...
    def on_trade(self, t): ...

    def on_fill(self, f):
        self.q += f.side * f.size
        e = self._live.get(f.order_id)
        if e:
            e[2] -= f.size
            if e[2] <= 0:
                del self._live[f.order_id]

    def on_cancel(self, oid):
        self._live.pop(oid, None)

    def set_quote(self, side, price, size):
        cur = self._quote.get(side)
        if cur is not None:
            e = self._live.get(cur)
            if e is not None and price is not None and e[1] == price:
                return  # unchanged, keep queue priority
            if e is not None:
                self.ex.cancel(cur)
            del self._quote[side]
        if price is None:
            return
        oid = self.ex.place_quote(side, price, size)
        if oid is not None:  # None = rejected by the risk layer
            self._live[oid] = [side, price, size]
            self._quote[side] = oid

    def quote_pair(self, bid, ask, size, max_pos, book):
        """Post-only-ish clamps + soft inventory limits, then cancel/replace both sides."""
        bid = max(1, bid)
        if book.best_ask is not None:
            bid = min(bid, book.best_ask - 1)
        if book.best_bid is not None:
            ask = max(ask, book.best_bid + 1)
        if ask <= bid:
            ask = bid + 1
        self.set_quote(Side.BUY, bid if self.q < max_pos else None, size)
        self.set_quote(Side.SELL, ask if self.q > -max_pos else None, size)
