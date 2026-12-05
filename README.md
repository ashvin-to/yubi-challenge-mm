# yubi-challenge-mm: Adversarial Market-Making Agent (Problem 3)

## Run
    make run     # docker build + quick benchmark (~30 s): 6 agents x 3 scenarios x 8 seeds
    make test    # 28+ tests: matching, invariants, determinism, adversaries, edge cases
    make bench   # full held-out benchmark -> BENCH.md (~90 s)

Before building: replace `REPLACE_WITH_PINNED_DIGEST` in `Dockerfile` and regenerate `requirements.lock`.

## Execution flow
    Engine (seeded event queue, integer microseconds)
      |- OrderBook (price-time priority, integer ticks, self-trade prevention)
      |- Traders: noise, informed (knows latent fair value), quote sniper, momentum ignitor, spoofer
      '- SimExchange (per-agent adapter, latency on orders / fills / cancel acks)
            '- RiskGuard (hard limits, independent of strategy)
                  '- Agent: ASAgent | ToxicAS (A-S + ToxicityMonitor) | FixedSpread

Agents only ever see `ExchangeAdapter` (`now`, `book`, `place_quote`, `cancel`); events arrive as `Agent` callbacks.
To target the real tournament, implement `ExchangeAdapter` against its protocol.
