"""LiveExchange: ExchangeAdapter over an async Transport + ProtocolSpec codec.

Single-threaded asyncio assumption: place_quote/cancel are called from callbacks
running on the one event loop (see live_runner), so sends are scheduled as tasks
on that loop. Exposure is released only on cancel_ack / reject / full fill --
never on a timeout -- so RiskGuard invariant I1 is preserved.
"""

import asyncio
import logging
import time

from ..types import AgentFill, Book, Side, Trade
from .adapter import ExchangeAdapter
from .protocol import (
    BookEvent,
    CancelAck,
    FillEvent,
    OrderAck,
    OrderReject,
    PositionEvent,
    ProtocolSpec,
    TradeEvent,
    encode_cancel,
    encode_new_order,
)

log = logging.getLogger(__name__)


class LiveExchange(ExchangeAdapter):
    def __init__(self, transport, spec=None, cancel_ack_mode="ack"):
        if cancel_ack_mode not in ("ack", "status_poll"):
            raise ValueError(f"cancel_ack_mode must be 'ack' or 'status_poll', got {cancel_ack_mode!r}")
        if cancel_ack_mode == "status_poll":
            raise NotImplementedError(
                "cancel_ack_mode='status_poll' is not implemented: polling order "
                "status would need a timeout that releases exposure, which would "
                "break RiskGuard invariant I1. Use cancel_ack_mode='ack'."
            )
        self.transport = transport
        self.spec = spec or ProtocolSpec()
        self.cancel_ack_mode = cancel_ack_mode
        self._next_client_id = 1
        self._client_to_exchange = {}
        self._exchange_to_client = {}
        self._open = {}  # client_id -> [side, price, remaining]
        self._bids = {}  # ticks -> size
        self._asks = {}
        self._book_ts = None  # monotonic us of last book update (local receipt)
        self._seen_fill_ids = set()
        self._pending_messages = []  # sends queued before a loop was running
        self._send_tasks = set()
        self.exchange_position = None  # last authoritative position from the wire
        # observability counters (fills are logged + counted, never raised)
        self.unknown_fills = 0
        self.duplicate_fills = 0
        self.unidentified_fills = 0
        self.stray_cancel_acks = 0
        self.rejects_seen = 0
        self.send_failures = 0

    # ---- ExchangeAdapter surface (called by agents via RiskGuard._Gate) ----

    def now(self) -> int:
        return time.monotonic_ns() // 1000

    def book(self, depth: int = 5) -> Book:
        bids = tuple(sorted(self._bids.items(), reverse=True)[:depth])
        asks = tuple(sorted(self._asks.items())[:depth])
        return Book(bids, asks)

    def book_age_us(self):
        """Microseconds since the last pushed book update (inf if none ever received)."""
        if self._book_ts is None:
            return float("inf")
        return self.now() - self._book_ts

    @property
    def open_order_ids(self):
        return tuple(self._open)

    def place_quote(self, side, price, size):
        if side not in (Side.BUY, Side.SELL) or price <= 0 or size <= 0:
            return None
        cid = self._next_client_id
        self._next_client_id += 1
        self._open[cid] = [Side(side), int(price), int(size)]
        self._schedule_send(encode_new_order(self.spec, cid, side, int(price), int(size)))
        return cid

    def cancel(self, order_id) -> None:
        # order_id is the client id returned by place_quote. Fire-and-forget;
        # our _open entry (and the guard's) is released only when the ack arrives.
        text = encode_cancel(self.spec, order_id, self._client_to_exchange.get(order_id))
        self._schedule_send(text)

    # ---- sending ----

    def _schedule_send(self, text):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._pending_messages.append(text)
            return
        task = loop.create_task(self._send_text(text))
        self._send_tasks.add(task)
        task.add_done_callback(self._send_tasks.discard)

    async def _send_text(self, text):
        try:
            await self.transport.send(text)
        except Exception:
            self.send_failures += 1
            log.warning("live send failed (msg=%r)", text, exc_info=True)

    async def flush_outgoing(self):
        """Send anything queued pre-loop and await all scheduled sends."""
        if self._pending_messages:
            pending, self._pending_messages = self._pending_messages, []
            for text in pending:
                self._schedule_send(text)
        while self._send_tasks:
            await asyncio.gather(*list(self._send_tasks), return_exceptions=True)

    async def aclose(self):
        await self.flush_outgoing()
        await self.transport.close()

    # ---- receiving: decoded event -> internal state + optional agent dispatch ----

    def handle_event(self, event):
        """Update local state; return ("fill", AgentFill) / ("trade", Trade) /
        ("cancel", client_id) for the runner to dispatch, else None."""
        if isinstance(event, BookEvent):
            self._bids = self._aggregate(event.bids)
            self._asks = self._aggregate(event.asks)
            self._book_ts = self.now()
            return None
        if isinstance(event, OrderAck):
            self._map_ids(event.client_order_id, event.exchange_order_id)
            return None
        if isinstance(event, OrderReject):
            self.rejects_seen += 1
            log.warning("order rejected by exchange: client_id=%r reason=%r",
                        event.client_order_id, event.reason)
            self._open.pop(event.client_order_id, None)
            self._unmap(event.client_order_id)
            return ("cancel", event.client_order_id)  # release exposure via on_cancel
        if isinstance(event, FillEvent):
            return self._handle_fill(event)
        if isinstance(event, TradeEvent):
            return ("trade", Trade(event.ts if event.ts is not None else self.now(),
                                   event.price, event.size, event.side))
        if isinstance(event, CancelAck):
            if event.client_order_id in self._open:
                del self._open[event.client_order_id]
            else:
                self.stray_cancel_acks += 1
                log.warning("cancel_ack for unknown/closed order %r (idempotent)",
                            event.client_order_id)
            self._unmap(event.client_order_id)
            return ("cancel", event.client_order_id)
        if isinstance(event, PositionEvent):
            self.exchange_position = event.position
            return None
        log.warning("unexpected event on live exchange: %r", event)
        return None

    @staticmethod
    def _aggregate(levels):
        out = {}
        for price, size in levels:
            out[price] = out.get(price, 0) + size
        return out

    def _map_ids(self, client_id, exchange_id):
        if exchange_id is None:
            return
        self._client_to_exchange[client_id] = exchange_id
        self._exchange_to_client[exchange_id] = client_id

    def _unmap(self, client_id):
        exchange_id = self._client_to_exchange.pop(client_id, None)
        if exchange_id is not None:
            self._exchange_to_client.pop(exchange_id, None)

    def _handle_fill(self, event: FillEvent):
        # Duplicates: de-dup by fill_id when the wire provides one. Without an
        # id a repeat is indistinguishable from a legitimate second fill, so
        # it is forwarded, counted in unidentified_fills, and logged.
        if event.fill_id is not None:
            if event.fill_id in self._seen_fill_ids:
                self.duplicate_fills += 1
                log.warning("duplicate fill_id=%r dropped", event.fill_id)
                return None
            self._seen_fill_ids.add(event.fill_id)
        else:
            self.unidentified_fills += 1
            log.warning("fill without fill_id for order %r; cannot de-dup",
                        event.client_order_id)
        entry = self._open.get(event.client_order_id)
        if entry is None:
            self.unknown_fills += 1
            log.warning("fill for unknown order %r dropped (counted)", event.client_order_id)
            return None
        self._map_ids(event.client_order_id, event.exchange_order_id)
        entry[2] -= event.size
        if entry[2] <= 0:
            del self._open[event.client_order_id]
        return ("fill", AgentFill(
            ts=event.ts if event.ts is not None else self.now(),
            order_id=event.client_order_id,
            side=event.side,
            price=event.price,
            size=event.size,
        ))
