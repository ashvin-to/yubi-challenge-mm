# yubi-challenge-mm: Adversarial Market-Making Agent (Problem 3)

## Run
    make run     # docker build + quick benchmark (~30 s): 6 agents x 3 scenarios x 8 seeds
    make test    # 42+ tests: matching, invariants, determinism, adversaries, edge cases
    make bench   # full held-out benchmark -> BENCH.md (~90 s)

Base image and `requirements.lock` are pinned.

## Execution flow
    Engine (seeded event queue, integer microseconds)
      |- OrderBook (price-time priority, integer ticks, self-trade prevention)
      |- Traders: noise, informed (knows latent fair value), quote sniper, momentum ignitor, spoofer
      '- SimExchange (per-agent adapter, latency on orders / fills / cancel acks)
            '- RiskGuard (hard limits, independent of strategy)
                  '- Agent: ASAgent | ToxicAS (A-S + ToxicityMonitor) | FixedSpread

Agents only ever see `ExchangeAdapter` (`now`, `book`, `place_quote`, `cancel`); events arrive as `Agent` callbacks.
To target the real tournament, implement `ExchangeAdapter` against its protocol.

## Live adapter

Run the same agent/guard stack against a real (websocket) exchange:

    pip install -r requirements-live.lock   # optional; only the live path needs it
    python -m mm.live_runner --url wss://HOST/PATH --agent toxic_as \
        [--tick-size 1] [--max-book-age-us 500000] [--timer-us 10000]

`make run` / `make test` never need the live dependency (stdlib-only core).
When the real spec arrives, edit only `src/mm/exchange/protocol.py`
(`ProtocolSpec` + `encode_*`/`decode`); `LiveExchange`
(`src/mm/exchange/live.py`) and `src/mm/live_runner.py` stay unchanged.
The default spec is generic JSON lines (`new_order`, `cancel`, `ack`,
`reject`, `fill`, `trade`, `book`, `cancel_ack`, `position`), integer ticks
inside the system converted at the wire boundary by `tick_size` (exact
multiples only — off-tick prices raise `ProtocolError`).

Cancel-ack assumption: `cancel_ack_mode="ack"` — the exchange acknowledges
cancels and those acks release guard exposure via `on_cancel`. The
alternative `"status_poll"` mode is **not** implemented (it raises
`NotImplementedError`) rather than inventing a timeout that would silently
release exposure and break invariant I1. `--max-book-age-us` rejects new
quotes when pushed book updates are older than the limit (`stale_book`).
