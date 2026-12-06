# Arena defense — results (Phase 9)

Protocol: `ARENA_PROTOCOL.md` (frozen before candidate experiments).
Environment: shared-book arena, 120s episodes, fairness randomization
(per-seed shuffled registration, stratified timer phases, ±20% latency
jitter — see null test below). Primary metric: paired per-seed PnL diff
vs ours (ToxicAS TUNED) in identical arena composition.

## Step 1: fairness null test (3 identical A-S tuned clones, seeds 0-39, 120s)

Before the fix, registration order created a massive first-mover advantage:

| slot | mean PnL | mean fills |
|---|---|---|
| A (1st) | 2114±155 | 101±5 |
| B (2nd) | 917±115 | 76±4 |
| C (3rd) | 310±79 | 55±3 |

All pairwise paired |t| > 10; by registration position the same gradient
appeared (P1 2114 / P2 917 / P3 310), proving ordering bias, not identity.

Fix (arena.py only + default-off Engine knobs `timer_phase_us`/`timer_jitter`;
default Engine behavior and `test_parity` unchanged): per-seed shuffled
registration order, stratified seeded timer phases, per-seed ±20% latency
randomization. After the fix:

| slot | mean PnL | mean fills |
|---|---|---|
| A | 1157±157 | 86±6 |
| B | 1228±190 | 87±5 |
| C | 1262±224 | 95±6 |

All paired slot comparisons |t| < 2 (max 1.74, fills A-C); pooled label
outcomes across all 6 input permutations are identical (diffs 0.0). Pass.

## Step 4: train (seeds 300-339, train pool {fixed k=6, A-S tuned})

| focal | mean PnL | mean maxDD | fills | paired PnL diff vs ours |
|---|---|---|---|---|
| ours | 1647±261 | 737±90 | 102 | — |
| plain A-S tuned | 2008±233 | 590±52 | 114 | +360.5±320.3 (t=1.13) |
| C1 soft_tox | 1670±220 | 792±144 | 102 | +23.2±325.9 (t=0.07) |
| C2 touch_improve | 1157±192 | 1158±107 | 159 | −490.1±331.6 (t=−1.48) |
| C3 penny_match | 2238±228 | 733±101 | 115 | +590.9±328.4 (t=1.80) |
| C4 jitter | 1909±229 | 607±76 | 104 | +261.9±322.2 (t=0.81) |

C2 dropped here as clearly dominated (lower PnL and maxDD +421 vs ours,
t=3.10). No candidates added or re-parameterized after this point.

## Step 5: validation (seeds 400-439, validation pool +fixed k=3, A-S γ0.3)

| focal | mean PnL | mean maxDD | paired PnL diff vs ours | solo gate diff vs ours |
|---|---|---|---|---|
| ours | 120±38 | 125±22 | — | — |
| plain A-S tuned | 49±23 | 139±20 | −71.0±35.3 (t=−2.01) | −192±423 |
| C1 soft_tox | 77±19 | 127±21 | −42.9±33.5 (t=−1.28) | −181±316 |
| C3 penny_match | 85±19 | 97±11 | −35.2±38.7 (t=−0.91) | −104±250 |
| C4 jitter | 138±33 | 126±20 | +17.9±47.8 (t=0.37) | −214±395 |

Decision rule (Bonferroni |t|>2.71, maxDD not significantly worse, solo
within 1 SE): **no candidate passes; plain A-S tuned also fails.**
Verdict per candidate: C1 no change, C3 no change, C4 no change,
plain-vs-ours: no change (toxicity is not dropped). Winner: none.

## Step 6: one-shot test (seeds 500-539, test pool + PennyJumper + random, run once)

| focal | mean PnL | mean maxDD | fills share |
|---|---|---|---|
| ours | 10±13 | 88±13 | 0.01 |
| plain A-S tuned | 0±14 | 81±12 | 0.01 |

Paired plain−ours: −9.5±12.0 (t=−0.79, descriptive). With six makers plus
penny/random adversaries, focal flow nearly vanishes for everyone.

Robustness (solo adversarial, seeds 600-609, 120s; winner none, so ours vs
fixed(k=6)): ours beats fixed(k=6) in all 8 cells — baseline 3399 vs 2232,
latency5ms 4258 vs 2784, noise×0.5 2405 vs 1668, noise×2 2077 vs 1849,
informed×2 5953 vs 3424, jump_sd×2 2492 vs 2121, sniper×2 4380 vs 2609,
timer50ms 4699 vs 1726 (mean PnL; maxDD in Step-6 output table).

## Appendix (exploratory, not used for decisions): real-tape replay

On the checksum-verified BTCUSDT 2026-12-04 file (3×20k-trade windows,
crude front-of-queue fills), C1 soft_tox dominated (aggregate 28139 ticks
vs ours 7585; late window 24116 vs 4923) and plain beat ours late
(10855 vs 4923); C2/C3 tied ours exactly (no competitor levels in the
synthetic replay book); adaptive never beat ours. This diagnostics
diverges from the arena validation (C1 negative there) — the replay fill
model rewards quote presence, the arena rewards queue position under
competition. Decision rule outcomes above are unaffected.

## Verdict

- **Submit: ours — ToxicAS(TUNED), unchanged.** It is the only focal agent
  not shown worse than it on validation, and it wins the robustness sweep
  against fixed(k=6) on fresh seeds.
- **Not supported:** adopting C1, C3 or C4 (none significant on validation);
  C2 in any form (dominated on train); dropping toxicity for plain A-S
  tuned (worse on validation, t=−2.01; descriptive test −9.5, ns);
  claiming penny-jumping/competition effects beyond the crowded test-pool
  descriptive numbers; claiming the BTC tape replay predicts live PnL.
