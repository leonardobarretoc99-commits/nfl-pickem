# Opponent modeling

See [v0.8.0 prospective monitoring](docs/opponent-monitoring.md) for exact benchmark formulas, prediction-time evidence, uncertainty, team neutralization and interpretation. The original modeling study follows.

## v0.5.0 study

The original opponent model remains the operational default. The partially pooled `pooled-history` model is an executable prospective challenger. It lowered conditional selection log loss from 0.5828 to 0.5666 in a four-week retrospective holdout, while worsening favorite-share MAE from 4.10 to 4.56 percentage points. The strict replay yielded a single scored week. That evidence supports recording and comparing the challenger prospectively.

## Original model and payout path

The original field estimates each entrant’s probability of submitting from revealed Group Picks. The league prior starts at 19 submissions out of 20 opportunities. Each entrant’s estimate adds 24 equivalent observations at that league rate. Among submissions, the league favorite prior starts at 12 out of 20. Individual favorite rates also add 24 equivalent observations at the estimated league favorite rate.

When Yahoo’s national favorite share is available, the model adds the league’s average game-level log-odds residual and each entrant’s log-odds deviation from the league favorite rate. Each game receives equal weight in the league adjustment, and 16 prior games at zero shrink that adjustment. With missing national data the simulator uses the shrunk individual favorite rate directly. League popularity is the submission-weighted mean of the individual forecasts.

Current editable games draw one shared NFL result and independent favorite and submission uniforms for each opponent. Revealed picks enter as fixed teams or confirmed misses. A separate market-stress sensitivity adds a shared pick shock and changes other assumptions. The abstract future-season model uses a shared noisy signal and shrunk ATS accuracy, with 90 prior decisions centered on 50%. Future submission and skill simulation uses the original field.

For each scenario the optimizer compares the user’s points against the simulated weekly and cumulative scores under the existing payout and tie rules. The v0.5.0 challenger replaces the conditional favorite probabilities for editable games in this scoring period. It uses the existing submission model, identical NFL probabilities, and the original future-season process. An individual forecast moves the chance that two entries win together or gain a point on each other. Those point swings change rank and prize probabilities without an additional rule for how to pick against a leader.

## Feature construction and provenance

The pipeline constructs one candidate row per active entry per matchup. Each row has a game block, cutoff, source snapshots, market references where available, public and game covariates, and prior-entry summaries. A revealed blank is a non-submission when the grid is complete. A mask, absent row, or unresolved reveal provides no submission label. Conditional side scoring uses submitted selections only.

| Mode | Features and labels | Coverage in the local sample |
| --- | --- | --- |
| Strict historical replay | Most recent paired captures observed and ingested by one second before the agreed lock. Training labels must be available by the first replay cutoff of the test week. Pre-lock prices require eligible snapshots. | 39 of 208 revealed games across Weeks 12–14, with 20 priced games. Week 14 was the only scored fold, with 15 games and 677 submitted picks. |
| Retrospective | Archived Yahoo probabilities, matchup information and prior-period standings. Capture dates may follow the original lock. Market terms use the verified pre-lock quotes where available. | 208 games across Weeks 1–14, 176 scored across Weeks 3–14. There were 20 verified pre-lock market examples. |
| Closing-price sensitivity | Adds indicative untimed NFL schedule lines and prices to the retrospective dataset, with eligible pre-lock prices preferred when present. | 208 market examples. This is a diagnostic for the possible effect of additional line data. |
| Prospective | Uses real recording time, a dual observed/ingested cutoff for sources, and agreed lock timing. The latest revision before all applicable locks is scored when the picks are revealed. | The v0.5.0 opponent ledger will start collecting on enablement. The tests use synthetic forecasts and reveals. |

Public share, favorite orientation, Yahoo spread, home advantage, divisional grouping, kickoff-derived primetime, week, and team IDs are used where reconcilable. The market features use the estimated favorite cover probability conditional on a decisive ATS result, the signed Yahoo-to-book line discrepancy, and a nonlinear signed popularity gap. Estimated cover and timing provenance come from existing stores. Primetime is an Eastern kickoff-hour proxy. Actual broadcast windows, which sportsbook an opponent used, and the precise timing of hidden submissions are unavailable. Historical replay at a fixed lock offset provides no usable variation for estimating a time-to-lock effect. Prospective forecasts archive their time-to-lock as context.

Behavioral summaries are built from earlier periods and include favorite, consensus, selected-team popularity, home, large-spread and recent preferences, submission history, and a favorite-team minus underdog-team history signal. Strict replay forms those summaries using eligible prior captures. ATS hits are strongly shrunk. Residual points subtract the expected ATS points of the selected side where odds exist. The standings experiment interacts consensus with the deficit to a prize position relative to remaining current-period games and with the size of the lead over the next entry. Archived weeks chiefly support boundary standings. The data are too sparse to reconstruct reliable within-week strategic responses over the whole season.

The live challenger’s training archive includes only observations available by the decision cutoff. Some earlier games still lack verified pre-lock feature timestamps. Model metadata identifies this provenance so that future prospective scoring can detect a train-to-live difference.

## Expanding validation and model results

The first two weeks warm up each expanding fit. Weeks 3–10 selected the specification. Weeks 11–14 constitute the retrospective holdout of 58 games and 2,599 submitted picks. All models in a comparison score identical observations. The direct aggregate regressions use a shared probability per matchup, equivalent to a binomial log likelihood weighted by submissions. The mixed models share game coefficients, then add ridge-penalized participant intercepts and slopes. The team model includes league-wide team terms and a participant’s favorite-team minus underdog-team term. Penalties are 24 for individual intercepts, 45 for individual slopes, and 100 for team interactions at the reference strength. Tighter variants multiply the stated penalties by four. The shared consensus coefficient shrinks toward the national slope of one.

| Specification | Tuning individual log loss | Holdout individual log loss | Holdout aggregate MAE pp | Holdout favorite count log loss |
| --- | ---: | ---: | ---: | ---: |
| National share | 0.6246 | 0.6072 | 4.10 | 2.408 |
| Historical favorite frequency | 0.6557 | 0.6246 | 11.48 | 4.274 |
| Legacy national and player shrinkage | 0.6068 | 0.5828 | 4.10 | 2.415 |
| Aggregate logistic recalibration | 0.6249 | 0.6071 | 4.08 | 2.406 |
| Aggregate game features | 0.6249 | 0.6096 | 4.66 | 2.513 |
| Aggregate game features, tighter shrinkage | 0.6245 | 0.6094 | 4.59 | 2.500 |
| Aggregate game and verified market features | 0.6249 | 0.6097 | 4.72 | 2.522 |
| Pooled game features and player intercepts | 0.6106 | 0.5877 | 4.66 | 2.511 |
| Pooled player home, spread and consensus slopes | 0.6042 | 0.5764 | 4.64 | 2.506 |
| Public recalibration with entrant intercepts and consensus slopes | 0.6077 | 0.5811 | 4.10 | 2.403 |
| Lean, tighter shrinkage | 0.6167 | 0.5914 | 4.09 | 2.406 |
| Pooled tendencies and residual team terms | 0.6036 | 0.5758 | 5.03 | 2.568 |
| Team model, tighter shrinkage | 0.6144 | 0.5895 | 4.66 | 2.514 |
| Residual team terms and verified market controls | 0.6036 | 0.5764 | 5.30 | 2.606 |
| Pooled tendencies and market response | 0.6042 | 0.5765 | 4.71 | 2.515 |
| Pooled tendencies and behavioral histories | **0.5995** | **0.5666** | 4.56 | 2.462 |
| Behavioral histories with shared coefficients only | 0.6108 | 0.5790 | 4.60 | 2.461 |
| Pooled market response and shrunk ATS performance | 0.6042 | 0.5765 | 4.71 | 2.515 |
| Pooled tendencies and standings interactions | 0.6037 | 0.5774 | 4.65 | 2.489 |

Tighter aggregate shrinkage reduced count loss from 2.513 to 2.500, while simple recalibration scored 2.406. Behavioral summaries complement player coefficients on this archive. The history model also improved log loss from 0.6044 to 0.5758 over 168 selections by entrants at or above the user at the reconstructed week boundary. Team terms added roughly 0.0006 in holdout log loss over pooled tendencies and worsened aggregate count loss by 0.062. With verified market controls, the team model scored 0.5764 and its aggregate count loss rose to 2.606. Its estimates are exploratory. Verified market, ATS and competitive-position terms added no robust predictive improvement. In the untimed-price sensitivity, pooled market log loss moved from 0.6033 in tuning to 0.5780 in holdout, versus 0.6042 and 0.5764 for pooled tendencies alone. Market-response coefficients can reflect correlated odds, spread and popularity signals. They leave the underlying participant decision process unidentified.

In the retrospective holdout the history model had Brier 0.1923 and accuracy 71.1%, versus 0.1993 and 68.9% for legacy. The paired week-block bootstrap interval for its log-loss difference was −0.0197 to −0.0107, based on four weeks from one league. Its aggregate RMSE was 6.28 pp and signed bias −0.26 pp, compared with 5.69 and +0.41 pp for legacy. The history model’s 90% discrete count interval covered 94.8% of games at an average width of 21.4% of the roster. Legacy covered 94.8% at 21.7%. In the largest history-model calibration bin, games averaged a 69.4% forecast versus a 69.2% observed favorite share.

On the strict replay fold, national/legacy/history conditional log losses were 0.5814 / 0.5622 / 0.5593 and aggregate MAEs were 2.59 / 2.57 / 3.78 pp. The game-count metric favored national at 2.248 over legacy at 2.263 and history at 2.338. Submission log loss was 0.112 over 705 strict opportunities and 0.119 over 8,272 retrospective opportunities. The submission model stays in service. The full reports include calibration, opponent, spread, popularity, season-stage, competitive-position and prospective pilot-relevance breakouts wherever observations support them. Paired intervals use weeks as the resampling unit. Calibration displays the number of games or selections in each bin.

The independent conditional count model scored 2.366 in the holdout, versus 2.645 for a Gaussian game-level shock with SD 0.45 on the log-odds scale. The test preserves marginal selection probabilities. Independence won all four holdout weeks and seven of eight tuning weeks. Observed pairwise disagreement was 42.17%, versus 42.26% predicted under independence and 40.67% with the shared shock. For pairs including an entrant at or above the user, observed disagreement was 43.70%, compared with 42.02% under independence and 40.44% under the shared shock. Current-game simulation retains conditional independence in its main evaluation.

## Rival relevance and decision impact

Prize relevance is the probability, under full-field simulated scores and a fixed Highest Cover user slate, that removing one opponent would increase the user’s fractional prize payout. This includes breaking a tie. It is evaluated independently for weekly and season prizes. The season display also includes all entries above or tied with the user in cumulative points. The 5%, 10%, and 20% display comparisons report roster size, the largest and summed individual risks omitted, the union of the individual-difference events, and the effect of removing the omitted group jointly. The joint event can occur even when every individual removal has zero effect. The display separately counts deficits greater than the maximum remaining number of earned points. Weekly relevance can persist for a season-irrelevant entry.

Low-relevance simulations are tested by replacing the omitted entries’ current-game probabilities with their submission-weighted mean. This preserves their aggregate expected favorite share and leaves the entrants in the payout calculation. Seeds for the pilot, optimizer search and independent evaluation are separate. The full-field old and new models each score all candidate slates under common exogenous draws. The aggregate-only ablation shifts league popularity while preserving the legacy participant log-odds deviations. Individual reversions on changed games measure the marginal simulated effect of returning a rival’s conditional probability to that aggregate-adjusted legacy forecast. Competitive-position terms are absent from the selected challenger, so this release’s slate changes have no direct contribution from those terms.

The optimizer comparison used five reconciled cutoffs spanning Weeks 12–15 and three seeds per cutoff, with 6,000 search draws and 12,000 independent evaluation draws. Seven of 15 runs changed a slate, with 15 game selections changing across those runs. The aggregate-only ablation agreed on seven of those 15 picks. The largest changed slate switched four of 14 editable games. The challenger’s total EV difference ranged from −29.82 to +11.60 when evaluated under legacy, and from −26.93 to +19.69 under the challenger. Expected current-period points changed by −0.18 to +0.08. These differences vary by seed and model and give no consistent payout advantage.

In Week 13, seed 9345 moved from Houston to Pittsburgh and from New England to Buffalo. The aggregate-only ablation retained Houston and New England, and the challenger slate’s total EV was 6.59 lower under legacy and 3.94 lower under the challenger. In Week 15, seed 9347 moved from Las Vegas to Denver and New England to Kansas City, both of which were reproduced by the aggregate ablation. That slate gained 11.60 under legacy and 19.69 under the challenger. The private decision-impact reports include paired intervals, weekly and season components, head-to-head probabilities, and individual reversions for the first seed at each cutoff.

| Scoring period and snapshot | Season rivals at 5% / 10% / 20% | Weekly rivals at 5% / 10% / 20% | Season joint omitted risk at 5% / 10% / 20% | Weekly joint omitted risk at 5% / 10% / 20% |
| --- | --- | --- | --- | --- |
| Week 12 | 2 / 2 / 2 | 4 / 0 / 0 | 39.4% / 39.4% / 39.4% | 37.7% / 95.0% / 95.0% |
| Week 13 | 3 / 2 / 2 | 0 / 0 / 0 | 21.0% / 32.8% / 32.8% | 98.0% / 98.0% / 98.0% |
| Week 14, first capture | 3 / 3 / 3 | 0 / 0 / 0 | 13.0% / 13.0% / 13.0% | 98.5% / 98.5% / 98.5% |
| Week 14, later capture | 4 / 4 / 4 | 0 / 0 / 0 | 7.1% / 7.1% / 7.1% | 98.7% / 98.7% / 98.7% |
| Week 15 | 4 / 2 / 2 | 0 / 0 / 0 | 10.5% / 25.7% / 25.7% | 97.0% / 97.0% / 97.0% |

Membership was stable across the three seeds at all five cutoffs. The largest individual season risk omitted at 5% was 4.8%, even when the combined omission moved payouts in 39.4% of simulations. This event compares payouts against removing the group from the competition. It can be near one for weekly prizes because removing all individually low-probability entrants can effectively eliminate the field. The weighted-mean approximation switched recommendations in five of 15 runs at 5% and six of 15 at either higher cutoff. For Week 15, it moved estimated EV versus the full challenger in both directions. The 5% display yielded two to four season rivals and up to four weekly rivals across these states. The full field remains in all operational simulations.

Preparation took 2.9–6.6 seconds per archived cutoff. The complete three-seed impact comparisons took 37–93 seconds each, with independent evaluation and full search. Routine updates run a single pilot for the rival view after publishing the recommendation. The full multi-seed study is a separate command.

## Policy continuity and operation

The bundled ZIP contains the exact implementation bytes matched by the original cohort’s digest. Startup validates both the ZIP checksum and the original ordered digest before loading it in an isolated namespace. The frozen generator uses the original policy math, settings and seed. The existing strategy tables, version IDs, picks and settlements are preserved. The prospective challenger has a separate policy ID. Enrollment with `--compare-from` inherits the original settings, then starts a paired original-model/challenger comparison from a single real competitive state at a reconciled pre-lock scoring-period boundary. Each comparison policy has its own hypothetical score trajectory. The historical original cohort continues from its own preserved opening state.

A later policy-code update must package its matching executable before a cohort pinned to that iteration can continue under the older digest. Unrecognized digests pause prospective generation with an explicit message. They still permit compatible settlement. The CLI does not regenerate old picks.

Opponent forecasts use an additive ledger, explicitly enabled after a backup. Each revision stores the model and configuration, source snapshots and feature values, lock, prediction cutoff, durable recording time, submission and side probabilities, national benchmark and submission-weighted aggregate forecasts. When later timing evidence establishes an earlier lock, only earlier eligible revisions can score. Pending, invalid and superseded records remain in SQLite. Reveal evidence appends on change and does not need an ATS result. Atomic report publication and decision-run identities support retries. The ordinary recommendation is written before optional opponent tracking.

The workflow documents `opponents enable`, `opponents research`, `opponents impact`, `opponents report`, `opponents settle`, the `--opponent-model` flag, and paired enrollment. [Update workflow and backup instructions](UPDATE_WORKFLOW.md) Research, report rendering and decision-impact replay use a read-only SQLite snapshot transaction. The routine update still uses its established capture workflow.

## Implementation and verification

| File | Responsibility |
| --- | --- |
| `pickem/opponent_features.py` | Matchup and entry features, strict and retrospective datasets, and provenance. |
| `pickem/opponent_models.py` | Frequency and shrinkage benchmarks and NumPy ridge logistic fitting. |
| `pickem/opponent_evaluation.py` | Expanding folds, held-out metrics, predictive count distributions, calibration and dependence. |
| `pickem/opponent_forecast.py` | Train and apply the versioned model to the current period and preserve coherent aggregate means. |
| `pickem/opponent_ledger.py` | Additive forecast, reveal and pre-lock pilot classification ledger. |
| `pickem/opponent_relevance.py` | Prize relevance and omitted risk under a fixed pilot. |
| `pickem/opponent_impact.py` | Paired optimizer and threshold sensitivity comparisons. |
| `pickem/opponent_reports.py`, `pickem/opponent_workflow.py` | Private reports, tracking and local research commands. |
| `pickem/decision.py`, `pickem/simulate.py` | Probability injection at the current-game simulator entry point. |
| `pickem/strategy.py`, `pickem/strategy_report.py` | Version-aware tracking and paired prospective policies. |
| `pickem/policy_archive.py`, `pickem/policy_archive/*.zip` | Verified loader and original policy source bundle. |
| `pickem/cli.py`, `pickem/update.py`, `pickem/store.py` | Command routing, additive tracking, cache identity and read-only research. |
| `pyproject.toml` | Release version and packaging for the source bundle. |
| `tests/test_opponents.py`, `tests/test_update.py` | Synthetic regression and workflow verification. |
| `UPDATE_WORKFLOW.md`, `OPPONENT_MODELS.md` | Operation, migration, evidence and verification. |

The full suite passed with 72 tests. The controlled synthetic payout test starts the user one point behind and changes only the direct rival’s favorite probability from 99% to 1%. The optimal season pick flips from underdog to favorite while the outcome draws stay identical. A second assertion fixes revealed picks regardless of prediction changes. Migration checks use temporary SQLite files. Read-only research used a local copy of the operational database and no external API requests. Strict, retrospective, and closing research took approximately 26, 23, and 27 seconds in the final measured run. A local wheel build confirmed that the original policy archive ships with v0.5.0.

For live acceptance, back up SQLite, enable the opponent ledger, ingest fresh pre-lock Group Picks, Spread Only and Weekly Performance, then run the standard update. Confirm that the ordinary decision is published, the original cohort continues under its archived digest, and the separate forecast and rival reports appear. After a reconciled reveal, run `opponents settle` and confirm the aggregate and individual reports show scored entries before the NFL outcomes are available. At the next eligible period boundary, enroll the paired comparison and confirm a single opening snapshot with distinct strategy versions. Privacy-sensitive match-by-match reports remain local under the ignored `reports/` directory.

Suggested commit message

`Add v0.5.0 opponent forecasts, evaluation, and versioned payout experiments`
