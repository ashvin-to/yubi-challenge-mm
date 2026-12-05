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

## Adaptive spread floor (opt-in)

`AdaptiveToxicAS` (`src/mm/agents/adaptive.py`) replaces the fixed
`min_half=5` with an online floor driven by the toxicity monitor's markout
EWMA: adverse markouts raise the floor toward `floor_hi`, benign markouts
relax it toward `floor_lo`. It is **not** the default agent. Train/held-out
evaluation (grid selected on train seeds 100–123, judged on held-out 0–19
and fresh 200–209 with paired tests) is in `ADAPTIVE.md`: held-out results
were positive (adversarial adaptive−ours +1125.7±543.9, t=2.07, just short
of significance), but fresh seeds reversed (−667.3±635.7, ns), so the
adaptive variant stays opt-in pending a less overfit selection rule.
Regenerate with `python -m mm.adaptive_eval`.

## Real-tape replay check (indicative only)

`python -m mm.replay --symbol BTCUSDT --target 20000` fetches public Binance
aggTrades (no API key), or use a manually downloaded Binance Vision day file
(checksum-verified): `python -m mm.replay --file BTCUSDT-aggTrades-2026-12-04.csv
--target 20000 --start 2300000`. Trades replay in basis-point-normalized
ticks. This is a sanity check on real price dynamics, **not**
live-performance evidence: the book is synthetic (last trade ±1 tick),
queue priority is assumed front-of-queue, and there are no fees or latency.
On three 20k-trade windows of the verified 2026-12-04 BTCUSDT file
(4.61M trades), fixed(k=6) won the open/mid windows and ours won the late,
high-volume window; the adaptive variant never beat ours on these windows —
consistent with its fresh-seed reversal in `ADAPTIVE.md`. True live
performance requires paper trading against a real book stream plus an
exchange sandbox; neither is wired up yet.
