"""Async line transport: one str per message. The only I/O seam below LiveExchange."""

import asyncio
from typing import Protocol


class Transport(Protocol):
    async def send(self, msg: str) -> None: ...
    async def recv(self) -> str: ...  # raises ConnectionError when closed/broken
    async def close(self) -> None: ...


_CLOSED = object()


class LoopbackTransport:
    """In-memory transport. Use ``pair()`` for a connected client/server couple (tests)."""

    def __init__(self, inbox=None, outbox=None):
        self._inbox = inbox if inbox is not None else asyncio.Queue()
        self._outbox = outbox if outbox is not None else asyncio.Queue()
        self._closed = False

    @classmethod
    def pair(cls):
        q_ab, q_ba = asyncio.Queue(), asyncio.Queue()
        return cls(inbox=q_ba, outbox=q_ab), cls(inbox=q_ab, outbox=q_ba)

    async def send(self, msg: str) -> None:
        if self._closed:
            raise ConnectionError("transport is closed")
        await self._outbox.put(msg)

    async def recv(self) -> str:
        item = await self._inbox.get()
        if item is _CLOSED:
            raise ConnectionError("transport closed")
        return item

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        # Unblock a peer (or self) parked in recv() on either inbox.
        await self._inbox.put(_CLOSED)
        await self._outbox.put(_CLOSED)


class WebSocketTransport:
    """websocket client transport. ``websockets`` is imported lazily, on first use.

    Install with: pip install -r requirements-live.lock
    """

    def __init__(self, url: str):
        self._url = url
        self._ws = None
        self._closed = False

    def _import_websockets(self):
        try:
            import websockets
        except ImportError as e:
            raise ImportError(
                "websockets is not installed; the live transport is optional. "
                "Install it with: pip install -r requirements-live.lock"
            ) from e
        return websockets

    async def _ensure_connected(self):
        if self._ws is not None:
            return
        if self._closed:
            raise ConnectionError("transport is closed")
        websockets = self._import_websockets()
        connect = getattr(websockets, "connect", None)  # legacy sync-style factory
        asyncio_client = getattr(websockets, "asyncio", None)
        if asyncio_client is not None and hasattr(asyncio_client, "client"):
            connect = asyncio_client.client.connect
        if connect is None:  # pragma: no cover - ancient/newer API shapes
            raise ImportError(
                "installed websockets version exposes no connect(); "
                "install the pinned version: pip install -r requirements-live.lock"
            )
        self._ws = await connect(self._url)

    async def send(self, msg: str) -> None:
        await self._ensure_connected()
        try:
            await self._ws.send(msg)
        except Exception as e:
            raise ConnectionError(f"websocket send failed: {e}") from e

    async def recv(self) -> str:
        await self._ensure_connected()
        try:
            msg = await self._ws.recv()
        except Exception as e:  # includes websockets.ConnectionClosed
            raise ConnectionError(f"websocket recv failed: {e}") from e
        return msg if isinstance(msg, str) else msg.decode()

    async def close(self) -> None:
        self._closed = True
        if self._ws is not None:
            try:
                await self._ws.close()
            finally:
                self._ws = None
