"""In-process mock exchange for live-adapter tests: OrderBook + scripted counterparties."""

import asyncio
import logging

from mm.exchange.protocol import (
    CancelEvent,
    NewOrderEvent,
    ProtocolError,
    ProtocolSpec,
    decode,
    encode_ack,
    encode_book,
    encode_cancel_ack,
    encode_fill,
    encode_position,
)
from mm.orderbook import OrderBook
from mm.types import Order, Side

log = logging.getLogger(__name__)
BIG = 10**9


async def wait_until(predicate, timeout=3.0, interval=0.005):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() >= deadline:
            raise AssertionError("wait_until timed out")
        await asyncio.sleep(interval)


class MockServer:
    """Speaks the generic ProtocolSpec over the server end of a LoopbackTransport pair."""

    def __init__(self, transport, spec=None, owner="mm"):
        self.transport = transport
        self.spec = spec or ProtocolSpec()
        self.owner = owner
        self.book = OrderBook()
        self.position = 0  # authoritative client position
        self.cash = 0
        self.received_orders = []
        self.received_cancels = []
        self.send_book_updates = True
        self._next_id = 1
        self._fill_id = 0
        self._ts = 0
        self._exchange_to_client = {}
        self._client_to_exchange = {}
        self._task = None

    def _next_exchange_id(self):
        i = self._next_id
        self._next_id += 1
        return i

    def _tick_ts(self):
        self._ts += 1000
        return self._ts

    async def start(self):
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        await self.transport.close()
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def disconnect(self):
        await self.transport.close()

    async def _run(self):
        try:
            while True:
                line = await self.transport.recv()
                try:
                    event = decode(self.spec, line)
                except ProtocolError:
                    log.warning("mock dropping malformed line %r", line[:200])
                    continue
                if isinstance(event, NewOrderEvent):
                    await self._on_new_order(event)
                elif isinstance(event, CancelEvent):
                    await self._on_cancel(event)
        except ConnectionError:
            return

    async def _send_book(self):
        if not self.send_book_updates:
            return
        snap = self.book.snapshot(5)
        await self.transport.send(encode_book(self.spec, snap.bids, snap.asks))

    async def _emit_fills(self, fills):
        for f in fills:
            if f.taker_owner == self.owner:
                exch_id, cside = f.taker_order_id, f.taker_side
            elif f.maker_owner == self.owner:
                exch_id, cside = f.maker_order_id, Side(-f.taker_side)
            else:
                continue
            signed = int(cside) * f.size
            self.position += signed
            self.cash -= signed * f.price
            client_id = self._exchange_to_client.get(exch_id)
            if client_id is None:
                continue
            self._fill_id += 1
            await self.transport.send(encode_fill(
                self.spec, self._fill_id, client_id, exch_id, cside, f.price, f.size, ts=f.ts))

    async def _on_new_order(self, event):
        self.received_orders.append(event)
        exch_id = self._next_exchange_id()
        self._client_to_exchange[event.client_order_id] = exch_id
        self._exchange_to_client[exch_id] = event.client_order_id
        await self.transport.send(encode_ack(self.spec, event.client_order_id, exch_id))
        fills, _ = self.book.submit(
            Order(exch_id, self.owner, event.side, event.price, event.size), self._tick_ts())
        await self._emit_fills(fills)
        await self._send_book()

    async def _on_cancel(self, event):
        self.received_cancels.append(event)
        exch_id = event.exchange_order_id
        if exch_id is None:
            exch_id = self._client_to_exchange.get(event.client_order_id)
        if exch_id is not None:
            self.book.cancel(exch_id)
        await self.transport.send(encode_cancel_ack(self.spec, event.client_order_id, exch_id))
        await self._send_book()

    # ---- scripted counterparty actions (called from the test coroutine) ----

    async def seed_book(self, bid=9990, bid_size=10, ask=10010, ask_size=10):
        for side, price, size in ((Side.BUY, bid, bid_size), (Side.SELL, ask, ask_size)):
            self.book.submit(Order(self._next_exchange_id(), "cp", side, price, size), self._tick_ts())
        await self._send_book()

    async def hit_book(self, side, size):
        px = BIG if side == Side.BUY else 1
        fills, _ = self.book.submit(
            Order(self._next_exchange_id(), "cp", side, px, size, "IOC"), self._tick_ts())
        await self._emit_fills(fills)
        await self._send_book()

    # ---- raw injections for hostile tests ----

    async def send_position(self, position):
        await self.transport.send(encode_position(self.spec, position))

    async def send_fill_raw(self, fill_id, client_order_id, exchange_order_id, side, price, size):
        await self.transport.send(encode_fill(
            self.spec, fill_id, client_order_id, exchange_order_id, side, price, size))
