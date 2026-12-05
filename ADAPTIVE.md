# Adaptive spread floor — train/held-out evaluation

Online-adaptive `min_half`: `floor = lo + (hi-lo)*clip(-markout/adv_scale, 0, 1)` (markout = toxicity monitor's trailing EWMA; lo=1.0 fixed). Default TUNED agent unchanged. Selection rule (predeclared): argmax mean PnL on TRAIN seeds 100-123, adversarial, 200s — chosen before any held-out look.

## Train grid (adversarial, seeds 100-123, 200s)

| candidate | mean PnL | SE |
|---|---|---|
| ours (TUNED) | 6391 | 364 |
| adaptive hi=5 scale=1.5 | 6182 | 360 |
| adaptive hi=5 scale=3 | 6175 | 391 |
| adaptive hi=5 scale=6 | 6000 | 382 |
| adaptive hi=8 scale=1.5 | 6189 | 481 |
| adaptive hi=8 scale=3 | 6150 | 370 |
| adaptive hi=8 scale=6 | 6000 | 382 |
| adaptive hi=12 scale=1.5 | 6443 | 389 |
| adaptive hi=12 scale=3 | 6318 | 403 |
| adaptive hi=12 scale=6 | 6112 | 378 |
| adaptive hi=20 scale=1.5 **(selected)** | 6474 | 372 |
| adaptive hi=20 scale=3 | 6305 | 389 |
| adaptive hi=20 scale=6 | 6098 | 385 |

Selected: **adaptive hi=20 scale=1.5** (train mean 6474 vs ours 6391).

## Held-out sanity vs BENCH.md: PASS

fixed(k=6) and ours held-out cell means reproduce BENCH.md exactly (same sanity check as BENCH_STATS.md), so comparisons share the same episodes.

## Held-out paired tests (seeds 0-19, 200s; diff mean ± SE, t, df=19)

### benign

| comparison | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|
| adaptive - ours | 77.5 | 11.8 | 6.55 | yes |
| adaptive - fixed(k=6) | 74.9 | 17.1 | 4.39 | yes |
| ours - fixed(k=6) | -2.6 | 9.3 | -0.28 | no |

### informed

| comparison | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|
| adaptive - ours | 237.3 | 381.2 | 0.62 | no |
| adaptive - fixed(k=6) | 817.2 | 336.2 | 2.43 | yes |
| ours - fixed(k=6) | 579.9 | 340.1 | 1.71 | no |

### adversarial

| comparison | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|
| adaptive - ours | 1125.7 | 543.9 | 2.07 | no |
| adaptive - fixed(k=6) | 2842.9 | 263.6 | 10.79 | yes |
| ours - fixed(k=6) | 1717.2 | 375.2 | 4.58 | yes |

## Fresh seeds (200-209, 120s adversarial, paired)

| comparison | mean diff | SE | t | significant (5%)? |
|---|---|---|---|---|
| adaptive - ours | -667.3 | 635.7 | -1.05 | no |
| adaptive - fixed(k=6) | 306.6 | 355.8 | 0.86 | no |

Notes: simulator only; held-out/fresh seeds were not used in selection. See README for the additional real-tape replay check and its caveats.
