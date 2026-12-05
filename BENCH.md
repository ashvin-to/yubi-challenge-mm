Params: 200s sim x 20 seeds per cell, latency 500us, timer 10ms, size 2, zero fees. Sharpe = mean/std of 1s equity increments (per sqrt-second).

### benign

| agent | mean PnL | PnL std | win% | Sharpe | max DD | mean abs inv | fills |
|---|---|---|---|---|---|---|---|
| fixed(k=2, naive) | 204 | 164 | 85 | 0.21 | 71 | 5.7 | 111 |
| fixed(k=6, best tuned) | 2 | 71 | 20 | 0.00 | 27 | 0.7 | 1 |
| A-S tight spread | 0 | 35 | 50 | 0.02 | 42 | 0.7 | 217 |
| A-S tight + toxicity | 12 | 38 | 75 | 0.04 | 31 | 0.7 | 198 |
| A-S tuned | -5 | 42 | 35 | 0.01 | 19 | 0.4 | 1 |
| A-S tuned + toxicity (ours) | -0 | 42 | 35 | 0.03 | 17 | 0.3 | 1 |

### informed

| agent | mean PnL | PnL std | win% | Sharpe | max DD | mean abs inv | fills |
|---|---|---|---|---|---|---|---|
| fixed(k=2, naive) | 257 | 822 | 55 | 0.04 | 841 | 6.8 | 1292 |
| fixed(k=6, best tuned) | 3949 | 903 | 100 | 0.36 | 506 | 8.3 | 612 |
| A-S tight spread | 4734 | 1766 | 100 | 0.26 | 705 | 6.0 | 224 |
| A-S tight + toxicity | 4819 | 1449 | 100 | 0.30 | 420 | 6.4 | 185 |
| A-S tuned | 4599 | 1334 | 100 | 0.26 | 596 | 6.3 | 192 |
| A-S tuned + toxicity (ours) | 4529 | 1507 | 100 | 0.26 | 674 | 7.0 | 183 |

### adversarial

| agent | mean PnL | PnL std | win% | Sharpe | max DD | mean abs inv | fills |
|---|---|---|---|---|---|---|---|
| fixed(k=2, naive) | -819 | 769 | 15 | -0.06 | 1425 | 6.5 | 1440 |
| fixed(k=6, best tuned) | 4150 | 828 | 100 | 0.31 | 578 | 6.7 | 709 |
| A-S tight spread | 5885 | 1923 | 100 | 0.29 | 635 | 5.2 | 165 |
| A-S tight + toxicity | 6525 | 1187 | 100 | 0.30 | 587 | 4.6 | 184 |
| A-S tuned | 6351 | 1525 | 100 | 0.29 | 639 | 6.0 | 179 |
| A-S tuned + toxicity (ours) | 5867 | 1461 | 100 | 0.28 | 626 | 6.0 | 168 |

