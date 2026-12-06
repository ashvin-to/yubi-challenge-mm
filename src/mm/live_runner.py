"""Async runner: drives a (guard-wrapped) agent from a LiveExchange.

Receive loop and timer loop run concurrently on one loop; agent callbacks are
therefore serialized and need no locks. Disconnects and position mismatches
trigger the guard kill path (killed flag + cancel-all); a disconnect also
makes run() return exit code 1 after logging the exception -- never silently.
"""

import argparse
import asyncio
import logging
import signal

from .agents.toxic_as import TUNED, ToxicAS
from .exchange.live import LiveExchange
from .exchange.protocol import PositionEvent, ProtocolError, ProtocolSpec, decode
from .exchange.transport import WebSocketTransport
from .risk.guard import Limits, RiskGuard

log = logging.getLogger(__name__)


def _cancel_all(agent, exchange):
    ids = list(getattr(agent, "open", {}) or {})
    ex_ids = getattr(exchange, "open_order_ids", ())
    for oid in ex_ids:
        if oid not in ids:
            ids.append(oid)
    for oid in ids:
        try:
            exchange.cancel(oid)
        except Exception:
            log.warning("cancel-all: cancel(%r) failed", oid, exc_info=True)
    return len(ids)


def _trigger_kill(agent, exchange, reason):
    """Mirror RiskGuard's own kill path: flag killed, then cancel everything open."""
    if hasattr(agent, "killed"):
        agent.killed = True
    n = _cancel_all(agent, exchange)
    log.error("KILL (%s): killed=True, cancel-all sent for %d order(s)", reason, n)


async def _flush_quiet(exchange):
    flush = getattr(exchange, "flush_outgoing", None)
    if flush is not None:
        try:
            await flush()
        except Exception:
            log.warning("flush_outgoing failed", exc_info=True)


def dispatch_event(agent, exchange, event) -> bool:
    """Route one decoded event. Returns True iff it triggered the kill path."""
    result = exchange.handle_event(event)
    if isinstance(event, PositionEvent):
        expected = getattr(agent, "pos", None)
        if expected is not None and event.position != expected:
            log.error("POSITION MISMATCH: exchange=%s guard.pos=%s",
                      event.position, expected)
            _trigger_kill(agent, exchange,
                          f"position mismatch exchange={event.position} guard={expected}")
            return True
        return False
    if result is None:
        return False
    kind, payload = result
    if kind == "fill":
        agent.on_fill(payload)
    elif kind == "trade":
        agent.on_trade(payload)
    elif kind == "cancel":
        agent.on_cancel(payload)
    return False


async def _recv_loop(agent, exchange, stop, state):
    while not stop.is_set():
        try:
            line = await exchange.transport.recv()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("live transport recv failed; triggering kill path")
            _trigger_kill(agent, exchange, "transport disconnect")
            await _flush_quiet(exchange)
            state["exit_code"] = 1
            stop.set()
            return
        try:
            event = decode(exchange.spec, line)
        except ProtocolError:
            log.warning("dropping malformed wire message: %r", line[:200])
            continue
        if dispatch_event(agent, exchange, event):
            await _flush_quiet(exchange)


async def _timer_loop(agent, timer_us, stop):
    interval = timer_us * 1e-6
    while not stop.is_set():
        agent.on_timer()
        await asyncio.sleep(interval)


async def run(agent, exchange, timer_us=10_000, stop_event=None) -> int:
    """Run recv+timer loops until stop_event is set or the transport dies.

    Returns 0 on graceful stop, 1 on disconnect (after kill + cancel-all).
    """
    if timer_us <= 0:
        raise ValueError(f"timer_us must be positive, got {timer_us}")
    if not hasattr(exchange, "transport") or not hasattr(exchange, "spec"):
        raise TypeError("run() requires a LiveExchange (with .transport and .spec)")
    stop = stop_event if stop_event is not None else asyncio.Event()
    state = {"exit_code": 0}
    await _flush_quiet(exchange)
    recv_task = asyncio.create_task(_recv_loop(agent, exchange, stop, state))
    timer_task = asyncio.create_task(_timer_loop(agent, timer_us, stop))
    stop_task = asyncio.create_task(stop.wait())
    crash = None
    try:
        done, _pending = await asyncio.wait(
            {recv_task, timer_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        # A crash in either loop (e.g. a Rust panic surfacing as a Python
        # exception from a callback) must hit the kill path, not die silently
        # in a task while the other loop hangs.
        for t in (recv_task, timer_task):
            if t in done and not t.cancelled():
                exc = t.exception()
                if exc is not None and crash is None:
                    crash = exc
        if crash is not None:
            log.error("live loop crashed (%r); triggering kill path", crash,
                      exc_info=(type(crash), crash, crash.__traceback__))
            state["exit_code"] = 1
    except asyncio.CancelledError:
        _trigger_kill(agent, exchange, "runner cancelled")
        try:
            await asyncio.shield(_flush_quiet(exchange))
        except asyncio.CancelledError:
            pass
        raise
    finally:
        for t in (recv_task, timer_task, stop_task):
            if not t.done():
                t.cancel()
        await asyncio.gather(recv_task, timer_task, stop_task, return_exceptions=True)
    if crash is not None:
        _trigger_kill(agent, exchange, f"callback crash: {crash!r}")
        await _flush_quiet(exchange)
        return 1
    if state["exit_code"] == 0:
        if hasattr(agent, "killed"):
            agent.killed = True
        n = _cancel_all(agent, exchange)
        log.info("graceful shutdown: cancel-all sent for %d order(s)", n)
        await _flush_quiet(exchange)
    return state["exit_code"]


async def amain(args) -> int:
    spec = ProtocolSpec(tick_size=args.tick_size)
    transport = WebSocketTransport(args.url)
    exchange = LiveExchange(transport, spec=spec)
    if args.agent == "toxic_as":
        if getattr(args, "rust", False):
            from .rust_adapters import make_rust_toxic_as

            strategy = make_rust_toxic_as(size=2, **TUNED)
        else:
            strategy = ToxicAS(size=2, **TUNED)
    else:  # argparse choices guard this
        raise ValueError(f"unknown agent {args.agent!r}")
    guard = RiskGuard(strategy, Limits(max_book_age_us=args.max_book_age_us))
    guard.bind(exchange)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(signal.SIGINT, stop.set)
    except (NotImplementedError, RuntimeError):
        log.warning("SIGINT handler unavailable on this loop; Ctrl-C will raise KeyboardInterrupt")
    try:
        return await run(guard, exchange, timer_us=args.timer_us, stop_event=stop)
    finally:
        try:
            loop.remove_signal_handler(signal.SIGINT)
        except (NotImplementedError, RuntimeError):
            pass
        await exchange.aclose()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run a market-making agent against a live exchange")
    parser.add_argument("--url", required=True, help="websocket URL of the live exchange")
    parser.add_argument("--agent", default="toxic_as", choices=["toxic_as"])
    parser.add_argument("--tick-size", type=int, default=1,
                        help="wire ticks per internal tick (exact multiples only)")
    parser.add_argument("--timer-us", type=int, default=10_000)
    parser.add_argument("--max-book-age-us", type=int, default=None,
                        help="reject new quotes if the book is older than this (microseconds)")
    parser.add_argument("--rust", action="store_true",
                        help="use the Rust toxicity monitor + A-S math (requires mm_rustext)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return asyncio.run(amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
