# Robustness sweep

Scenario `adversarial`, 120s sim, fresh seeds 200-209 (never used for tuning), size 2, zero fees. One factor varied at a time against the baseline (latency 500us, timer 10ms, jump_sd 15, sniper size 8). No retuning. Max DD = mean over seeds of per-episode max drawdown (as in BENCH.md).

## ⚠ FLAG: ours loses to fixed(k=6) in the following cells

- **jump_sd x2**: ours mean PnL 1966 < fixed(k=6) 1969

| cell | agent | mean PnL | SE | mean max DD |
|---|---|---|---|---|
| baseline | fixed(k=6, best tuned) | 2723 | 159 | 380 |
| baseline | A-S tuned | 3847 | 321 | 499 |
| baseline | A-S tuned + toxicity (ours) | 3696 | 526 | 456 |

| latency 5 ms | fixed(k=6, best tuned) | 2622 | 163 | 415 |
| latency 5 ms | A-S tuned | 4011 | 379 | 504 |
| latency 5 ms | A-S tuned + toxicity (ours) | 3135 | 341 | 597 |

| noise x0.5 | fixed(k=6, best tuned) | 1845 | 208 | 425 |
| noise x0.5 | A-S tuned | 3278 | 313 | 404 |
| noise x0.5 | A-S tuned + toxicity (ours) | 3420 | 534 | 396 |

| noise x2 | fixed(k=6, best tuned) | 1786 | 154 | 437 |
| noise x2 | A-S tuned | 2795 | 446 | 614 |
| noise x2 | A-S tuned + toxicity (ours) | 3065 | 287 | 504 |

| informed x2 | fixed(k=6, best tuned) | 3344 | 302 | 374 |
| informed x2 | A-S tuned | 6235 | 516 | 357 |
| informed x2 | A-S tuned + toxicity (ours) | 5680 | 501 | 358 |

| jump_sd x2 | fixed(k=6, best tuned) | 1969 | 379 | 805 |
| jump_sd x2 | A-S tuned | 2584 | 362 | 744 |
| jump_sd x2 | A-S tuned + toxicity (ours) | 1966 | 262 | 604 |

| sniper size x2 | fixed(k=6, best tuned) | 2776 | 217 | 370 |
| sniper size x2 | A-S tuned | 2980 | 268 | 447 |
| sniper size x2 | A-S tuned + toxicity (ours) | 4210 | 347 | 462 |

| timer 50 ms | fixed(k=6, best tuned) | 1847 | 203 | 452 |
| timer 50 ms | A-S tuned | 4691 | 344 | 260 |
| timer 50 ms | A-S tuned + toxicity (ours) | 4246 | 333 | 418 |
