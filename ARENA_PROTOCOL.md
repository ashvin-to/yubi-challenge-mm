# Arena protocol (frozen before any candidate experiment)

This protocol was written after the Step-1 fairness audit and before running
any candidate experiment. It is frozen: candidate definitions, seeds, pools,
metrics and the decision rule below are not changed after this point.

## Arena environment

- Shared-book arena (`src/mm/arena.py`): every maker behind its own
  `RiskGuard(Limits())` + `SimExchange`, noise + informed flow as in
  `scenarios.ADVERSARIAL` composition (jump_rate 0.2), 120 s episodes.
- Fairness: per-seed shuffled registration order, stratified seeded timer
  phases, per-seed per-agent latency jitter ±20% around 500us (all seeded
  from the episode seed). Timer 10 ms unless a candidate states otherwise.
- Paired design: for a focal candidate, the arena composition is identical
  per seed except the focal agent replaces ours, with the same arena seed,
  so fairness draws (shuffle/phases/latencies) are identical across the pair.

## Seeds (disjoint, single use as stated)

- train: 300-339 (40 seeds)
- validation: 400-439 (40 seeds)
- test: 500-539 (40 seeds) — run exactly once, in Step 6, after validation
- robustness: 600-609 (10 seeds), 8 one-factor cells as in BENCH_ROBUSTNESS.md

## Opponent pools (plus the focal agent)

- train pool: {fixed k=6, A-S tuned}
- validation pool: {fixed k=6, A-S tuned, fixed k=3, A-S gamma=0.3 min_half=2}
  (gamma variant = ASAgent(size=2, gamma=0.3, k=1.5, tau_s=1.0, min_half=2,
  alpha=0.1, var0=4.0, var_dt_us=500000, max_skew=2.0))
- test pool: validation pool + {PennyJumper watching all makers
  (rate 50Hz, size 1, ttl 200ms), RandomQuoteAgent behind its own RiskGuard
  (seeded Random(12345); each timer places 3 quotes at mid +/- randint(-4,4)
  ticks, sizes randint(1,9))}

All fixed/A-S agents use size=2. Ours = ToxicAS(size=2, **TUNED).

## Metrics

- Primary: paired per-seed PnL difference, candidate minus ours, same seed
  and composition. Mean diff +/- SE and one-sample t over the 40 diffs.
- Secondary: paired maxDD difference (candidate - ours; positive = worse),
  fills share (focal fills / all maker fills in the episode), mean |inv|
  of the focal agent.

## Candidates (maximum 4, fixed)

- C1 soft_tox: ToxicAS(size=2, **TUNED) with pull_thr=0.95,
  cooldown_us=100_000, widen=2.0.
- C2 touch_improve: ToxicAS(TUNED) plus, in quote_pair, when toxicity
  score < 0.3 and |q| <= max_pos/2: improve our bid to competitor_best_bid+1
  (resp. ask to competitor_best_ask-1) if that still keeps at least 3 ticks
  of half-spread from mid (bid <= mid-3, ask >= mid+3). Competitor touch =
  best level excluding our own resting quote price. Otherwise ToxicAS.
- C3 penny_match: ToxicAS(TUNED) plus, in quote_pair, if a competitor bid
  sits exactly one tick above our resting bid (resp. ask one tick below
  ours) and matching that price keeps >= 3 ticks from mid, reprice to the
  competitor's price. Otherwise hold (ToxicAS requote logic unchanged).
- C4 jitter: ToxicAS(TUNED) unchanged, plus timer_jitter=0.2 (+/-20%
  seeded per-tick timer jitter via the Engine knob) for the focal agent only.

## Decision rule (mechanical)

Adopt candidate X only if ALL hold:
1. Validation (validation pool, seeds 400-439): paired PnL gain over ours
   significant at Bonferroni alpha = 0.05/4 = 0.0125 two-sided
   (|t| > 2.71, df=39).
2. Validation maxDD not significantly worse: paired maxDD diff
   (candidate - ours) has t <= 2.71 (no significant increase at the same
   adjusted level).
3. Solo gate: in the solo "adversarial" scenario (build_scenario, 200s,
   seeds 400-439), paired PnL diff vs ours >= -1 SE of the diff.
Otherwise "no change" for that candidate. The plain comparison
"A-S tuned vs ours" is recorded under the same rule (dropping toxicity is
a legitimate outcome). If several candidates pass, the winner is the one
with the largest validation paired mean PnL diff. Train-stage dropping
(allowed only there): a candidate may be dropped before validation only if
clearly dominated on train (paired PnL diff vs ours negative with t < -2).
