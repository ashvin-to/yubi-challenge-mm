import asyncio

from mm.agents.base import Agent
from mm.agents.toxic_as import TUNED, ToxicAS
from mm.exchange.live import LiveExchange
from mm.exchange.protocol import (
    ProtocolSpec,
    decode,
    encode_book,
    encode_cancel_ack,
    encode_fill,
)
from mm.exchange.transport import LoopbackTransport
from mm.live_runner import dispatch_event, run
from mm.risk.guard import Limits, RiskGuard
from mm.types import Side
from tests.live_mock import MockServer, wait_until
from tests.test_risk import Spam

B, S = Side.BUY, Side.SELL


class Null(Agent):
    pass


def test_loopback_pair_and_close():
    async def scenario():
        a, b = LoopbackTransport.pair()
        await a.send("one")
        assert await b.recv() == "one"
        await b.send("two")
        assert await a.recv() == "two"
        await b.close()
        try:
            await a.recv()
            raise AssertionError("recv on closed peer should raise")
        except ConnectionError:
            pass

    asyncio.run(scenario())


def test_stale_book_rejects_new_quotes():
    async def scenario():
        client, server = LoopbackTransport.pair()
        ex = LiveExchange(client)
        g = RiskGuard(Null(), Limits(max_book_age_us=50_000, max_inventory=100))
        g.bind(ex)
        gate = g.s.ex
        assert gate.place_quote(B, 99, 1) is None  # no book ever: age = inf
        assert g.rejects["stale_book"] == 1
        await server.send(encode_book(ProtocolSpec(), ((99, 1),), ((101, 1),)))
        ex.handle_event(decode(ex.spec, await client.recv()))
        assert gate.place_quote(B, 99, 1) is not None  # fresh book: accepted
        await asyncio.sleep(0.08)  # 80ms > 50ms limit, no book updates
        assert gate.place_quote(B, 99, 1) is None
        assert g.rejects["stale_book"] == 2

    asyncio.run(scenario())


def test_status_poll_mode_refused():
    client, _ = LoopbackTransport.pair()
    try:
        LiveExchange(client, cancel_ack_mode="status_poll")
        raise AssertionError("status_poll must raise NotImplementedError")
    except NotImplementedError as e:
        assert "I1" in str(e)


def test_unknown_duplicate_and_out_of_order_events():
    async def scenario():
        client, server = LoopbackTransport.pair()
        ex = LiveExchange(client)
        g = RiskGuard(Null(), Limits(max_inventory=10, max_order_size=5,
                                     max_drawdown=10**9))
        g.bind(ex)
        gate = g.s.ex
        cid = gate.place_quote(B, 99, 2)
        assert cid is not None
        await ex.flush_outgoing()
        await server.recv()  # drain the new_order line

        async def deliver(line):
            await server.send(line)
            dispatch_event(g, ex, decode(ex.spec, await client.recv()))

        # unknown-id fill: counted, logged, position untouched, no crash
        await deliver(encode_fill(ex.spec, 900, 9999, 888, B, 99, 1))
        assert g.pos == 0 and ex.unknown_fills == 1
        # out-of-order cancel_ack for an unknown order: idempotent
        await deliver(encode_cancel_ack(ex.spec, 9999, 888))
        assert g.pos == 0 and ex.stray_cancel_acks == 1
        # known fill
        await deliver(encode_fill(ex.spec, 1, cid, 500, B, 99, 1))
        assert g.pos == 1 and g.cash == -99
        # duplicate delivery (same fill_id): dropped, position unchanged
        await deliver(encode_fill(ex.spec, 1, cid, 500, B, 99, 1))
        assert g.pos == 1 and ex.duplicate_fills == 1
        # fill without id: forwarded, counted/flagged as unidentified
        await deliver(encode_fill(ex.spec, None, cid, 500, B, 99, 1))
        assert g.pos == 2 and ex.unidentified_fills == 1
        # cancel_ack removes a live order; a second ack is a harmless stray
        cid2 = gate.place_quote(S, 101, 1)
        await ex.flush_outgoing()
        await server.recv()
        await deliver(encode_cancel_ack(ex.spec, cid2, 501))
        assert cid2 not in ex.open_order_ids and cid2 not in g.open
        await deliver(encode_cancel_ack(ex.spec, cid2, 501))
        assert g.pos == 2 and ex.stray_cancel_acks == 2

    asyncio.run(scenario())


def test_end_to_end_toxic_as_position_matches_mock():
    async def scenario():
        client, server_t = LoopbackTransport.pair()
        mock = MockServer(server_t)
        await mock.start()
        ex = LiveExchange(client)
        g = RiskGuard(ToxicAS(size=2, **TUNED), Limits())
        g.bind(ex)
        stop = asyncio.Event()
        task = asyncio.create_task(run(g, ex, timer_us=1000, stop_event=stop))
        try:
            await mock.seed_book()  # cp bid 9990 / ask 10010 around mid 10000
            await wait_until(lambda: len(mock.received_orders) > 0)
            await mock.hit_book(S, 1)  # cp sells 1 into the agent's bid
            await wait_until(lambda: g.pos == 1)
            assert g.pos == mock.position == 1
            assert abs(g.pos) <= g.lim.max_inventory
        finally:
            stop.set()
            assert await asyncio.wait_for(task, 3) == 0
            await mock.stop()

    asyncio.run(scenario())


def test_hostile_spam_never_breaches_inventory():
    async def scenario():
        client, server_t = LoopbackTransport.pair()
        mock = MockServer(server_t)
        await mock.start()
        ex = LiveExchange(client)
        lim = Limits(max_inventory=10, max_order_size=3, max_drawdown=10**9)
        g = RiskGuard(Spam(), lim)
        g.bind(ex)
        stop = asyncio.Event()
        task = asyncio.create_task(run(g, ex, timer_us=1000, stop_event=stop))
        try:
            await mock.seed_book()
            await wait_until(lambda: len(mock.received_orders) > 0)
            for i in range(6):
                await mock.hit_book(B if i % 2 == 0 else S, 3)
                assert abs(mock.position) <= lim.max_inventory
                await asyncio.sleep(0.05)
                assert abs(g.pos) <= lim.max_inventory
            await wait_until(lambda: g.pos == mock.position, timeout=3)
            assert abs(g.pos) <= lim.max_inventory
        finally:
            stop.set()
            assert await asyncio.wait_for(task, 3) == 0
            await mock.stop()

    asyncio.run(scenario())
