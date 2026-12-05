from .exchange.adapter import ExchangeAdapter
from .types import Order


class SimExchange(ExchangeAdapter):
    def __init__(self, engine, owner: str, latency_us: int):
        self._e, self._o, self._lat = engine, owner, latency_us

    def now(self):
        return self._e.now

    def book(self, depth=5):
        return self._e.book.snapshot(depth)

    def place_quote(self, side, price, size):
        oid = self._e.next_id()
        o = Order(oid, self._o, side, int(price), int(size))
        self._e.schedule(self._e.now + self._lat, self._e.submit, o)
        return oid

    def cancel(self, order_id):
        self._e.schedule(self._e.now + self._lat, self._e.cancel, order_id, self._o)
