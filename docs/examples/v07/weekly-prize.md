> Synthetic example from the test fixtures. No live data.

# Week 1 decision report

Projections reflect the captured league state and available pregame markets.

Simulated on Sep 05 17:26 Mexico City time. You have 0 weekly and 0 cumulative points. Yahoo lists cumulative rank 1 in the imported standings.

Objective **weekly-prize** · exhaustive · 8 of 8 slates evaluated · 6,000 optimization simulations · 0.02s optimization · 12,000 evaluation simulations · 0 completed league games for opponent training.

Selected objective probability **87.1%**. First divides tied ranks uniformly. Any prize includes a positive split across the payout boundary. Benchmark, switch and stress differences are in percentage points.

| Plan | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Selected slate | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| Highest Cover | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| National Majority | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| League Majority | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| Selective Contrarian | 34.4% | 29.7% | 39.9% | 32.1% | 1,082.9 | 3,559.9 | 19,169.9 | 23,812.7 |
| Line Movement | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| Saved Picks | 36.3% | 33.7% | 41.2% | 32.9% | 1,170.6 | 3,664.1 | 19,169.9 | 24,004.6 |
| Random | 35.9% | 32.5% | 41.1% | 32.6% | 1,147.3 | 3,645.8 | 19,169.9 | 23,963.0 |

## Paired benchmark diagnostics

Active objective in percentage points. Deltas are selected minus benchmark. Intervals are individual, unadjusted 95% Monte Carlo diagnostics conditional on the model. They measure simulation error only and were used for reporting.

| Benchmark | Selected | Benchmark value | Absolute difference | Paired 95% interval | Interval excludes zero | Result |
|---|---:|---:|---:|---:|---|---|
| Highest Cover | 87.0667 | 87.0667 | 0.0000 | [+0.0000, +0.0000] | No | tied |
| National Majority | 87.0667 | 87.0667 | 0.0000 | [+0.0000, +0.0000] | No | tied |
| League Majority | 87.0667 | 87.0667 | 0.0000 | [+0.0000, +0.0000] | No | tied |
| Selective Contrarian | 87.0667 | 77.0917 | 9.9750 | [+8.9500, +11.0000] | Yes | selected ahead |
| Line Movement | 87.0667 | 87.0667 | 0.0000 | [+0.0000, +0.0000] | No | tied |
| Saved Picks | 87.0667 | 84.3833 | 2.6833 | [+1.8776, +3.4891] | Yes | selected ahead |
| Random | 87.0667 | 82.1583 | 4.9083 | [+4.0793, +5.7374] | Yes | selected ahead |

## Game decisions

The alternatives change one pick while holding all other current choices fixed. Intervals measure paired Monte Carlo error. The two stress scenarios also change cover probabilities, field dependence, your future skill, and the season tie approximation.

| Pick | Yahoo ATS | Market ATS | Cover | Loss | Push | National | League estimate | Cover range · books | Δ objective vs other side (95% MC interval) | Stress range | Assessment | Lock (Mexico City) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| **KC** | -3.5 | -3.5 | 53.0% | 47.0% | 0.0% | 60.0% | 60.0% | 53.0%–53.0% · 1 | 4.4 [3.5, 5.3] | [3.7, 5.3] | robust under tested scenarios | Sep 05 17:55 |
| BAL | +3.5 | +3.5 | 47.0% | 53.0% | 0.0% | 40.0% | 40.0% | 47.0%–47.0% · 1 | -4.4 [-5.3, -3.5] | [-5.3, -3.7] | alternative | Sep 05 17:55 |
| **BUF** | -3 | -3 | 47.8% | 42.5% | 9.8% | 60.0% | 60.0% | 47.8%–47.8% · 1 | 2.7 [1.9, 3.5] | [2.1, 3.8] | robust under tested scenarios | Sep 06 17:55 |
| NYJ | +3 | +3 | 42.5% | 47.8% | 9.8% | 40.0% | 40.0% | 42.5%–42.5% · 1 | -2.7 [-3.5, -1.9] | [-3.8, -2.1] | alternative | Sep 06 17:55 |
| **PHI** | -2.5 | -2.5 | 53.0% | 47.0% | 0.0% | 60.0% | 60.0% | 53.0%–53.0% · 1 | 3.6 [2.8, 4.5] | [3.0, 4.7] | robust under tested scenarios | Sep 08 17:55 |
| GB | +2.5 | +2.5 | 47.0% | 53.0% | 0.0% | 40.0% | 40.0% | 47.0%–47.0% · 1 | -3.6 [-4.5, -2.8] | [-4.7, -3.0] | alternative | Sep 08 17:55 |

## Result if one pick changes

| Single switch | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| KC → BAL | 35.5% | 33.3% | 40.7% | 32.7% | 1,146.6 | 3,628.8 | 19,169.9 | 23,945.3 |
| BUF → NYJ | 36.3% | 33.7% | 41.2% | 32.9% | 1,170.6 | 3,664.1 | 19,169.9 | 24,004.6 |
| PHI → GB | 35.8% | 33.6% | 40.8% | 32.9% | 1,157.5 | 3,641.2 | 19,169.9 | 23,968.6 |

## Full rank distribution for the selected slate

| Rank | Weekly | Season |
|---:|---:|---:|
| 1 | 36.8% | 41.7% |
| 2 | 35.7% | 32.8% |
| 3 | 27.6% | 25.5% |

The baseline splits a simulated tie equally across the tied positions. Future weekly payouts use a fixed policy for all slates and therefore cancel from the current-pick comparison. Later periods use abstract games and shared outcomes without specifying future matchups.

| Yahoo or NFL data used | Capture time (Mexico City) |
|---|---|
| Group | Sep 05 17:21 |
| Performance | Sep 05 17:21 |
| Distribution | Sep 05 17:21 |
| Schedule | Sep 05 17:25 |

Market sources and methods used

- The Odds API, exact Yahoo line

## Update record

- Update ID `77646ab0fac6494b9b41e459313e5575` and model run `3`
- Decision cutoff `2024-09-05T23:26:00.000000+00:00`
- Source snapshots group 1, performance 3, distribution 2, schedule 4
- Code `sha256:3aa5a2de4d33fdce521cdb330d39311ba8ef50fb9c2e5bfa8d4ac02038716eaa`
