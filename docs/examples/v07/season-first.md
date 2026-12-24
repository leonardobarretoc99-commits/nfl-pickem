> Synthetic example from the test fixtures. No live data.

# Week 1 decision report

Projections reflect the captured league state and available pregame markets.

Simulated on Sep 05 17:26 Mexico City time. You have 0 weekly and 0 cumulative points. Yahoo lists cumulative rank 1 in the imported standings.

Objective **season-first** · exhaustive · 8 of 8 slates evaluated · 6,000 optimization simulations · 0.02s optimization · 12,000 evaluation simulations · 0 completed league games for opponent training.

Selected objective probability **40.7%**. First divides tied ranks uniformly. Any prize includes a positive split across the payout boundary. Benchmark, switch and stress differences are in percentage points.

**Independent evaluation warnings**

- Highest Cover leads by 0.9639 percentage points in independent evaluation (unadjusted 95% interval excludes zero).
- National Majority leads by 0.9639 percentage points in independent evaluation (unadjusted 95% interval excludes zero).
- League Majority leads by 0.9639 percentage points in independent evaluation (unadjusted 95% interval excludes zero).
- Line Movement leads by 0.9639 percentage points in independent evaluation (unadjusted 95% interval excludes zero).
- Saved Picks leads by 0.4472 percentage points in independent evaluation (inconclusive at unadjusted 95%).
- Random leads by 0.3403 percentage points in independent evaluation (inconclusive at unadjusted 95%).
- 2024_01_BAL_KC: switching BAL to KC improves the evaluation estimate by 0.9639 percentage points.

| Plan | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Selected slate | 35.5% | 33.3% | 40.7% | 32.7% | 1,146.6 | 3,628.8 | 19,169.9 | 23,945.3 |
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
| Highest Cover | 40.7181 | 41.6819 | 0.9639 | [-1.4367, -0.4910] | Yes | benchmark ahead, interval excludes zero |
| National Majority | 40.7181 | 41.6819 | 0.9639 | [-1.4367, -0.4910] | Yes | benchmark ahead, interval excludes zero |
| League Majority | 40.7181 | 41.6819 | 0.9639 | [-1.4367, -0.4910] | Yes | benchmark ahead, interval excludes zero |
| Selective Contrarian | 40.7181 | 39.9375 | 0.7806 | [+0.2194, +1.3417] | Yes | selected ahead |
| Line Movement | 40.7181 | 41.6819 | 0.9639 | [-1.4367, -0.4910] | Yes | benchmark ahead, interval excludes zero |
| Saved Picks | 40.7181 | 41.1653 | 0.4472 | [-1.0061, +0.1117] | No | benchmark ahead, inconclusive |
| Random | 40.7181 | 41.0583 | 0.3403 | [-0.8373, +0.1568] | No | benchmark ahead, inconclusive |

## Game decisions

The alternatives change one pick while holding all other current choices fixed. Intervals measure paired Monte Carlo error. The two stress scenarios also change cover probabilities, field dependence, your future skill, and the season tie approximation.

| Pick | Yahoo ATS | Market ATS | Cover | Loss | Push | National | League estimate | Cover range · books | Δ objective vs other side (95% MC interval) | Stress range | Assessment | Lock (Mexico City) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| **BAL** | +3.5 | +3.5 | 47.0% | 53.0% | 0.0% | 40.0% | 40.0% | 47.0%–47.0% · 1 | -1.0 [-1.4, -0.5] | [-1.4, -0.5] | switch leads in evaluation | Sep 05 17:55 |
| KC | -3.5 | -3.5 | 53.0% | 47.0% | 0.0% | 60.0% | 60.0% | 53.0%–53.0% · 1 | 1.0 [0.5, 1.4] | [0.5, 1.4] | alternative | Sep 05 17:55 |
| **BUF** | -3 | -3 | 47.8% | 42.5% | 9.8% | 60.0% | 60.0% | 47.8%–47.8% · 1 | 0.4 [-0.0, 0.8] | [-0.3, 1.0] | marginal | Sep 06 17:55 |
| NYJ | +3 | +3 | 42.5% | 47.8% | 9.8% | 40.0% | 40.0% | 42.5%–42.5% · 1 | -0.4 [-0.8, 0.0] | [-1.0, 0.3] | alternative | Sep 06 17:55 |
| **PHI** | -2.5 | -2.5 | 53.0% | 47.0% | 0.0% | 60.0% | 60.0% | 53.0%–53.0% · 1 | 0.6 [0.1, 1.1] | [-0.0, 1.4] | marginal | Sep 08 17:55 |
| GB | +2.5 | +2.5 | 47.0% | 53.0% | 0.0% | 40.0% | 40.0% | 47.0%–47.0% · 1 | -0.6 [-1.1, -0.1] | [-1.4, 0.0] | alternative | Sep 08 17:55 |

## Result if one pick changes

| Single switch | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BAL → KC | 36.8% | 35.7% | 41.7% | 32.8% | 1,201.3 | 3,694.7 | 19,169.9 | 24,065.8 |
| BUF → NYJ | 35.1% | 31.7% | 40.3% | 32.5% | 1,121.2 | 3,597.2 | 19,169.9 | 23,888.3 |
| PHI → GB | 34.9% | 31.2% | 40.1% | 32.3% | 1,110.3 | 3,578.2 | 19,169.9 | 23,858.3 |

## Full rank distribution for the selected slate

| Rank | Weekly | Season |
|---:|---:|---:|
| 1 | 35.5% | 40.7% |
| 2 | 33.3% | 32.7% |
| 3 | 31.2% | 26.5% |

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

- Update ID `11e0ca9dfd9444b981571c29da060fd7` and model run `2`
- Decision cutoff `2024-09-05T23:26:00.000000+00:00`
- Source snapshots group 1, performance 3, distribution 2, schedule 4
- Code `sha256:3aa5a2de4d33fdce521cdb330d39311ba8ef50fb9c2e5bfa8d4ac02038716eaa`
