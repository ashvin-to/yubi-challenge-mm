# Arena redo under the fairness-fixed arena

Rerun of the rust-extension arena demo (previously 5 seeds, no paired stats) on fresh seeds 700-739 x 120s, default specs {fixed(k=6), A-S tuned, ours}, with the Phase-9 fairness fix (shuffled registration, stratified timer phases, ±20% latency jitter). Paired per-seed diffs, t over 40 seeds.

## penny ON

| agent | mean PnL | mean maxDD | mean fills |
|---|---|---|---|
| fixed(k=6, best tuned) | 396±162 | 1098±84 | 621±13 |
| A-S tuned | 2153±171 | 334±39 | 118±6 |
| A-S tuned + toxicity (ours) | 2227±144 | 281±31 | 112±7 |

| paired diff | metric | mean diff | SE | t |
|---|---|---|---|---|
| A-S tuned + toxicity (ours) - A-S tuned | pnl | 73.5 | 191.2 | 0.38 |
| A-S tuned + toxicity (ours) - A-S tuned | fills | -6.2 | 5.6 | -1.10 |
| A-S tuned + toxicity (ours) - fixed(k=6, best tuned) | pnl | 1831.0 | 213.6 | 8.57 |
| A-S tuned + toxicity (ours) - fixed(k=6, best tuned) | fills | -508.9 | 15.5 | -32.78 |
| A-S tuned - fixed(k=6, best tuned) | pnl | 1757.5 | 251.2 | 7.00 |
| A-S tuned - fixed(k=6, best tuned) | fills | -502.7 | 14.3 | -35.23 |

## penny OFF

| agent | mean PnL | mean maxDD | mean fills |
|---|---|---|---|
| fixed(k=6, best tuned) | -1435±295 | 2555±240 | 589±10 |
| A-S tuned | 2364±255 | 751±98 | 130±6 |
| A-S tuned + toxicity (ours) | 1679±209 | 707±63 | 104±6 |

| paired diff | metric | mean diff | SE | t |
|---|---|---|---|---|
| A-S tuned + toxicity (ours) - A-S tuned | pnl | -685.1 | 219.3 | -3.12 |
| A-S tuned + toxicity (ours) - A-S tuned | fills | -26.4 | 6.3 | -4.16 |
| A-S tuned + toxicity (ours) - fixed(k=6, best tuned) | pnl | 3114.8 | 283.5 | 10.99 |
| A-S tuned + toxicity (ours) - fixed(k=6, best tuned) | fills | -484.9 | 9.9 | -49.02 |
| A-S tuned - fixed(k=6, best tuned) | pnl | 3799.9 | 315.0 | 12.06 |
| A-S tuned - fixed(k=6, best tuned) | fills | -458.6 | 10.0 | -45.90 |

## Penny effect (on - off, paired per seed)

| agent | PnL diff mean | SE | t |
|---|---|---|---|
| fixed(k=6, best tuned) | 1831.2 | 305.0 | 6.00 |
| A-S tuned | -211.2 | 290.3 | -0.73 |
| A-S tuned + toxicity (ours) | 547.3 | 264.3 | 2.07 |

## Which earlier claims survive?

- **REVERSES/FAILS**: A-S tuned is the best of the three (both modes)
- SURVIVES: ours beats fixed(k=6) (both modes)
- SURVIVES: penny jumper helps fixed(k=6, best tuned)
- **REVERSES/FAILS**: penny jumper helps A-S tuned
- SURVIVES: penny jumper helps A-S tuned + toxicity (ours)
- SURVIVES: ours takes fewer fills than tuned

Note: 40 seeds x 120s, this arena composition only; see ARENA.md for the pre-registered train/validation/test verdicts (no candidate adopted).