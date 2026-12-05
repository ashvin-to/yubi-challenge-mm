# Paired statistics (per-seed differences)

Same setup as BENCH.md (200s sim x 0-19 seeds per cell, latency 500us, timer 10ms, size 2, zero fees), reusing `bench.episode`. For each comparison the per-seed difference is taken first, then mean +/- SE and a one-sample t over the 20 paired diffs (df=19; |t| > 2.093 is significant at 5%).

## Sanity check vs BENCH.md: PASS

All 15 recomputed per-cell mean PnL and mean max DD values match BENCH.md exactly (to its printed rounding).

## benign

| comparison | metric | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|---|
| (a) ours - fixed(k=6) | pnl | -2.6 | 9.3 | -0.28 | no |
| (b) A-S tuned - fixed(k=6) | pnl | -7.0 | 9.6 | -0.73 | no |
| (c) A-S tight + toxicity - A-S tight | pnl | 11.2 | 7.5 | 1.49 | no |
| (c) A-S tight + toxicity - A-S tight (max DD) | mdd | -10.9 | 3.1 | -3.46 | yes |
| (d) ours - A-S tuned | pnl | 4.4 | 3.0 | 1.48 | no |

## informed

| comparison | metric | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|---|
| (a) ours - fixed(k=6) | pnl | 579.9 | 340.1 | 1.71 | no |
| (b) A-S tuned - fixed(k=6) | pnl | 650.4 | 302.9 | 2.15 | yes |
| (c) A-S tight + toxicity - A-S tight | pnl | 85.3 | 454.6 | 0.19 | no |
| (c) A-S tight + toxicity - A-S tight (max DD) | mdd | -285.3 | 111.5 | -2.56 | yes |
| (d) ours - A-S tuned | pnl | -70.5 | 328.5 | -0.21 | no |

## adversarial

| comparison | metric | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|---|
| (a) ours - fixed(k=6) | pnl | 1717.2 | 375.2 | 4.58 | yes |
| (b) A-S tuned - fixed(k=6) | pnl | 2201.7 | 308.1 | 7.15 | yes |
| (c) A-S tight + toxicity - A-S tight | pnl | 640.0 | 557.2 | 1.15 | no |
| (c) A-S tight + toxicity - A-S tight (max DD) | mdd | -48.4 | 123.0 | -0.39 | no |
| (d) ours - A-S tuned | pnl | -484.4 | 491.6 | -0.99 | no |

Notes: positive PnL diff = first agent better. For (c) max DD, positive diff = toxicity *increased* drawdown (worse). Significance is per-comparison and unadjusted for multiple testing.
