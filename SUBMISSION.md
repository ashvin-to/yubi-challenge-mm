# Problem 3 – Adversarial Market-Making Agent
Candidate Name: [FILL] | Institution & Roll Identifier: [FILL] | GitHub: [FILL] | Target Commit: [FILL]

## 1. Problem Definition
Quote a two-sided market profitably while resisting adverse selection (informed flow, latency snipes, momentum cascades, spoofed depth). The tournament protocol was not available, so everything sits behind an `ExchangeAdapter` and is validated in a seeded simulator.

## 2. Solution Approach
1. Every 10 ms the agent reads the book and computes bid/ask from an Avellaneda-Stoikov (A-S) model.
2. A toxicity score widens the exposed side, shrinks size, or pulls quotes.
3. A RiskGuard filters every order; the agent cannot bypass it.
Trade-offs: a wide spread floor and a capped inventory skew give up fills for protection (tuned empirically, below). Toxicity uses trades and markouts, not book depth, so spoofing cannot move it.

## 3. UI
None (CLI benchmark tables).

## 4. Architecture
Reservation price r = mid − min(|q·γσ²τ|, 2)·sign(q); spread δ = γσ²τ + (2/γ)·ln(1+γ/k), half-spread floored at 5 ticks. σ² is an EWMA of squared mid changes sampled every 0.5 s. Prices are integer ticks; a price-time LOB uses sorted price lists plus deques; the event loop is a heap, so one seed gives a byte-identical trade log.
Toxicity = max(VPIN-lite, markout). VPIN-lite is the volume-bucket imbalance |buy−sell|/V (aggressor side is exact from the tape). Markout is an EWMA of side·(mid₊₃₀₀ₘₛ − fill price) on our fills.

## 5. Invariants & Edge Cases
- I1 |position| ≤ max_inventory at all times, counting every unacked open order (cancel acks close the in-flight race). Tested at every 10 ms step against the exchange-side position under a hostile random-quote strategy plus all adversaries.
- I2 order size cap, I3 fat-finger price band, I4 placement rate cap, I5 drawdown kill → reduce-only quoting that cannot flip the position.
- Exchange invariants: book never crossed (5000-op fuzz), cash and inventory sum to zero across all participants, determinism per seed, self-trade prevention.
- Edge cases: empty and one-sided books, invalid orders, foreign/unknown cancels, IOC on an empty side.

## 6. Benchmarks (BENCH.md)
Simulator, latency 500 µs, zero fees, size 2, 200 s × 20 held-out seeds (tuning used seeds 100-123). Mean PnL in ticks×units:

| agent | benign | informed | adversarial (informed+sniper+ignitor+spoofer) |
|---|---|---|---|
| fixed k=2 | 204 | 257 | −819 |
| fixed k=6 (best tuned) | 2 | 3949 | 4150 |
| A-S tight | 0 | 4734 | 5885 |
| A-S tight + toxicity | 12 | 4819 | 6525 |
| A-S tuned | −5 | 4599 | 6351 |
| A-S tuned + toxicity | 0 | 4529 | 5867 |

Std of mean ≈ 300-400, so A-S > fixed(k=6) is significant (adversarial: ≈ +1700 to +2400); toxicity vs no toxicity is **not** significant on PnL. Its only visible effect is lower max drawdown for tight quotes (705 → 420 informed). Sharpe is lower than fixed (0.26-0.30 vs 0.31-0.36); A-S earns more per fill but has fewer fills. The simulator's noise flow is generous (100% win rate), so absolute PnL is not predictive of the tournament.

## 7. Trade-offs & Scaling
Single instrument; Python loop is ~1.5 k sim-seconds per wall-second per agent. At 10× message rate, book `list.remove` / `insort` (O(n)) and per-tick snapshots dominate; fix with a tree or array-of-levels book and push-based updates instead of polling. Cancel-ack accounting makes the guard conservative (it can stall quoting while cancels are in flight). Market data has zero latency in the sim.

## 8. AI Assistance Audit Log
Tools: Claude (design, code, tests); all code was executed and checked.
1. A-S variance from 10 ms mid changes was inflated by bid-ask bounce (~33 ticks²/s versus ~15 true). Diagnosed by logging σ² and spreads; fixed by sampling every 0.5 s.
2. A 6-seed grid search "found" γ=1.0 at +1962 PnL. Re-running with 24 seeds and standard errors showed it was noise (true ≈ −2600). The real driver was unbounded inventory skew (≈30 ticks per unit) dragging quotes through the book; capping it at 2 ticks fixed it, even with a tight spread.
3. The first "momentum ignitor" unwound its burst, which is mean-reverting flow that market makers profit from (adversarial PnL exceeded benign). Rebuilt as a persistent cascade with fair-value drift and re-tuned.
4. Early toxicity claims ("beats both baselines") did not survive held-out evaluation; the table above reports what did.
