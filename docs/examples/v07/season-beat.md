> Synthetic example from the test fixtures. No live data.

# Week 1 · season beat · Entry B (ID 2)

Profile default · 2024 season · revision 5 · model run 5 · cutoff 2024-09-05T23:26:00.000000+00:00. Offline simulation replay. Locks and recommendations reflect that cutoff and may have expired.

## Targeted slate · KC + BUF + PHI

Catch 64.29% · strictly beat 52.19% · tie 12.10% · full-field first 41.68% · total EV 24,065.83.

Your points 0 · opponent 0 · gap +0. Maximum gains from locked games 0, editable games 3, future games 21. Catch allows at most 0 net points lost. Beat requires at least 1 net points gained.

Gain one when only you score, lose one when only the rival scores. Pushes and same-side picks add no relative points. A simulated zero alone does not establish impossibility.

## Independent evaluation

Catch includes ties. Beat requires strictly more points. Neither predicts a head-to-head tiebreak. First divides tied ranks uniformly across the full field. Any prize counts a positive split in the selected scope. Total EV includes later weekly prizes. The targeted slate may cost EV.

Δ is targeted minus row for the selected points objective, in percentage points. Brackets show unadjusted paired 95% Monte Carlo intervals, conditional on the model. They exclude model and selection uncertainty. Rare events can yield zero-width intervals.

| Editable picks | Strategy | Catch | Beat | Tie | First | Any prize | Weekly EV | Season EV | Total EV | Mean gap | Δ pp [95%] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| KC + BUF + PHI | beat, total, highest cover, national majority, league majority, line movement, source recommendation | 64.29% | 52.19% | 12.10% | 41.68% | 79.76% | 1,201.29 | 3,694.66 | 24,065.83 | +0.675 | +0.00 [+0.00, +0.00] |
| BAL + BUF + PHI | season-first | 63.62% | 51.09% | 12.53% | 40.72% | 78.77% | 1,146.61 | 3,628.84 | 23,945.34 | +0.606 | +1.10 [+0.46, +1.74] |
| BAL + NYJ + GB | selective contrarian | 62.12% | 50.07% | 12.05% | 39.94% | 77.42% | 1,082.90 | 3,559.94 | 23,812.72 | +0.512 | +2.12 [+1.35, +2.90] |
| KC + NYJ + PHI | saved + cover for blanks | 63.87% | 51.73% | 12.13% | 41.17% | 79.27% | 1,170.63 | 3,664.08 | 24,004.59 | +0.637 | +0.46 [-0.14, +1.06] |
| BAL + NYJ + PHI | Candidate | 62.72% | 50.78% | 11.94% | 40.33% | 77.92% | 1,121.17 | 3,597.25 | 23,888.31 | +0.568 | +1.42 [+0.78, +2.05] |
| KC + BUF + GB | Candidate | 63.71% | 51.09% | 12.62% | 40.84% | 79.25% | 1,157.52 | 3,641.19 | 23,968.59 | +0.619 | +1.10 [+0.46, +1.74] |
| BAL + BUF + GB | Candidate | 62.51% | 50.34% | 12.17% | 40.13% | 77.71% | 1,110.27 | 3,578.17 | 23,858.32 | +0.550 | +1.85 [+1.20, +2.50] |
| KC + NYJ + GB | Candidate | 62.85% | 50.68% | 12.17% | 40.43% | 78.33% | 1,134.74 | 3,609.01 | 23,913.64 | +0.581 | +1.52 [+0.88, +2.15] |


## Game matchups

F and D denote favorite and underdog. The first two rival percentages condition on submission. The next three include non-submission. Locked picks are observed. Gain and loss use joint draws. Switch Δ is recommended minus flipped, holding all other choices fixed.

### KC vs BAL · Yahoo favorite -3.5 · upcoming · KC

Cover F / D / push 52.96% / 47.04% / 0.00%. Rival forecast F / D given entry 60.00% / 40.00%. Unconditional F / D / blank 57.00% / 38.00% / 5.00%.

Gain 23.05% · loss 17.60% · switch Δ pp +1.10 [+0.46, +1.74].

Taking BAL instead gives 28.96% chance to gain a point. A cover only gains ground when the rival does not also score.

### BUF vs NYJ · Yahoo favorite -3 · upcoming · BUF

Cover F / D / push 47.79% / 42.46% / 9.75%. Rival forecast F / D given entry 60.00% / 40.00%. Unconditional F / D / blank 57.00% / 38.00% / 5.00%.

Gain 20.03% · loss 16.37% · switch Δ pp +0.46 [-0.14, +1.06].

Taking NYJ instead gives 26.77% chance to gain a point. A cover only gains ground when the rival does not also score.

### PHI vs GB · Yahoo favorite -2.5 · upcoming · PHI

Cover F / D / push 52.96% / 47.04% / 0.00%. Rival forecast F / D given entry 60.00% / 40.00%. Unconditional F / D / blank 57.00% / 38.00% / 5.00%.

Gain 22.36% · loss 17.77% · switch Δ pp +1.10 [+0.46, +1.74].

Taking GB instead gives 29.43% chance to gain a point. A cover only gains ground when the rival does not also score.

## Search and evidence

Requested auto · 8 possible slates · 6,000 optimization draws (seed 9345) · 12,000 evaluation draws (seed 9346). Exhaustive covers every mask on the search sample. Coordinate is local. All exhaustive candidates are displayed up to six editable games, otherwise only recommendations and benchmarks.

| Objective | Effective search | Scored | Exhaustive |
| --- | --- | --- | --- |
| beat | exhaustive | 8 | Yes |
| season-first | exhaustive | 8 | Yes |
| total | exhaustive | 8 | Yes |


Opponent model pooled-history · engine 94ecf7bfa9017ba627faa1bd4efeb386a7887c3f44f5a92e2ee6bcd94ceacba0 · opponent digest 3d9205888e2d0f7fa497671cbf05cfe7d071de784c6ad825f4bfaf5065ca9a35 · analysis sha256:3aa5a2de4d33fdce521cdb330d39311ba8ef50fb9c2e5bfa8d4ac02038716eaa. Season projections use the existing shared abstract games and full future user participation.

Pooled training and fallback {"code":"3d9205888e2d0f7fa497671cbf05cfe7d071de784c6ad825f4bfaf5065ca9a35","fallback":"legacy until two prior periods have revealed picks","training_odds_sources":[],"training_sources":[]}

Sources {"distribution":2,"group":1,"performance":3,"schedule":4}

Odds {"2024_01_BAL_KC":[5],"2024_01_BUF_NYJ":[5],"2024_01_GB_PHI":[5]}

History Sources []

Future [[2,1],[3,1],[4,1],[5,1],[6,1],[7,1],[8,1],[9,1],[10,1],[11,1],[12,1],[13,1],[14,1],[15,1],[16,1],[17,1],[18,1],[19,1],[20,1],[21,1],[22,1]]

Issues []
