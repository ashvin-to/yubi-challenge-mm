import asyncio

from mm.agents.base import Agent
from mm.agents.toxic_as import TUNED, ToxicAS
from mm.exchange.live import LiveExchange
from mm.exchange.transport import LoopbackTransport
from mm.live_runner import run
from mm.risk.guard import Limits, RiskGuard
from mm.types import Side
from tests.live_mock import MockServer, wait_until

S = Side.SELL


def _setup():
    client, server_t = LoopbackTransport.pair()
    mock = MockServer(server_t)
    ex = LiveExchange(client)
    g = RiskGuard(ToxicAS(size=2, **TUNED), Limits())
    g.bind(ex)
    return mock, ex, g


def test_position_mismatch_triggers_kill_and_stops_quoting():
    async def scenario():
        mock, ex, g = _setup()
        await mock.start()
        stop = asyncio.Event()
        task = asyncio.create_task(run(g, ex, timer_us=1000, stop_event=stop))
        try:
            await mock.seed_book()
            await wait_until(lambda: len(mock.received_orders) > 0)
            await mock.send_position(999)  # authoritative position disagrees with guard
            await wait_until(lambda: g.killed)
            n_orders = len(mock.received_orders)
            await asyncio.sleep(0.25)
            assert len(mock.received_orders) == n_orders  # no new quotes reach the wire
        finally:
            stop.set()
            await asyncio.wait_for(task, 3)
            await mock.stop()

    asyncio.run(scenario())


def test_disconnect_triggers_kill_and_nonzero_exit():
    async def scenario():
        mock, ex, g = _setup()
        await mock.start()
        stop = asyncio.Event()
        task = asyncio.create_task(run(g, ex, timer_us=1000, stop_event=stop))
        try:
            await mock.seed_book()
            await wait_until(lambda: len(mock.received_orders) > 0)
            await mock.disconnect()
            result = await asyncio.wait_for(task, 3)
            assert result == 1
            assert g.killed
        finally:
            stop.set()
            await asyncio.gather(task, return_exceptions=True)
            await mock.stop()

    asyncio.run(scenario())


def test_graceful_stop_cancels_open_orders():
    async def scenario():
        mock, ex, g = _setup()
        await mock.start()
        stop = asyncio.Event()
        task = asyncio.create_task(run(g, ex, timer_us=1000, stop_event=stop))
        try:
            await mock.seed_book()
            await wait_until(lambda: len(mock.received_orders) > 0)
            stop.set()
            assert await asyncio.wait_for(task, 3) == 0
            await wait_until(lambda: len(mock.received_cancels) > 0)
        finally:
            stop.set()
            await asyncio.gather(task, return_exceptions=True)
            await mock.stop()
        # one resting quote gets hit after the fact is unnecessary: position
        # stayed consistent, and cancels reached the mock before exit.
        assert g.pos == mock.position

    asyncio.run(scenario())


class ExplodingAgent(Agent):
    def on_timer(self):
        raise RuntimeError("forced panic (simulated Rust panic in callback)")


def test_callback_crash_triggers_kill_and_nonzero_exit():
    async def scenario():
        client, _server_t = LoopbackTransport.pair()
        ex = LiveExchange(client)
        g = RiskGuard(ExplodingAgent(), Limits())
        g.bind(ex)
        result = await asyncio.wait_for(run(g, ex, timer_us=1000), timeout=5)
        assert result == 1
        assert g.killed

    asyncio.run(scenario())
