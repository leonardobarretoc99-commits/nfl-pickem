# Opponent forecast monitoring in v0.8.0

[Operator commands](../APPLICATION.md#opponent-monitoring-and-retention) · [Synthetic tables](examples/v08/opponents-tables.md) · [Offline graphics](examples/v08/opponents-graphs.html)

Use the three-way comparison to assess performance relative to publicly available information. Start with the paired loss differences and the number of weeks. Inspect calibration, ranks and game segments before attributing a change to a particular opponent tendency. The examples use deliberately fictional observations and contain no empirical assessment of the live models.

## Evidence and population

The profile identifies the season, league and roster. The operator is excluded. Each game contributes at most one row per opponent and model, with the exact forecast revision retained. The report reads a consistent SQLite snapshot. It reconciles current archived Yahoo and schedule evidence using the same deadline and reveal checks as settlement. This allows a new local correction to appear before the next ledger write. NFL grades are unnecessary for selection scoring. Historical results can change with corrected evidence. `--through` limits scoring weeks and does not simulate a past acquisition time.

* The applicable deadline is the earliest recorded restriction and the verified lock. A later correction cannot reopen the game. The latest confirmed revision by recording time and then ID must have cutoff ≤ recording time < each applicable deadline. Source observation and acquisition times must both be available by cutoff, including referenced training, historical and market snapshots. Yahoo and NFL kickoffs must agree.
* The saved national share is checked against the pre-lock distribution with the saved favorite orientation and line. A later distribution never supplies a missing prediction. A fallback field frequency cannot stand in for Yahoo national.
* A fully revealed, reconciled grid can have a genuine blank. A mask, missing cell, inconsistent source or unavailable forecast supplies no choice label for scoring. Missing eligible forecasts and reveal states are separate CSV fields. A missing forecast can still have a verified actual pick. A blank has no team and a verified reveal. Coverage and submission scoring stay out of routine reports.
* Three-way results use identical submitted opponent-game rows. The leaderboard includes every registered rival even without observations. A separate standalone table appears when additional Pooled-history picks exist. Detailed reports and league spectra include all eligible Pooled-history picks. Aggregate count scores additionally use verified blanks. Home and away require verified non-neutral venues. All historical preference summaries are descriptive and may use later corrected evidence. Only frozen features feed the forecast diagnostics.
* `opponents research --mode strict` is a separate walk-forward experiment. Retrospective and closing-price sensitivities may have later or untimed inputs. None enter this track record. Earlier-period training data available at the live cutoff can themselves lack original pre-lock provenance. The CSV retains the archived model metadata and source references for that distinction.

## What is being compared

Let s be the archived submission probability and p the conditional favorite probability. The CSV includes p, 1 − p, sp, s(1 − p) and 1 − s. Model IDs, version and code digest refer to the forecast bundle. The CSV also includes recorded fallback, grading spread magnitude, market home margin threshold, cover probabilities in favorite, underdog, push order, timestamps, feature dictionaries and snapshot IDs. Nested fields are JSON. The market home spread is the negative of the margin threshold.

**Yahoo national** uses the contemporaneous favorite share divided by the sum of both shares. Every entrant gets this same probability.

**Legacy** uses the existing field trained on earlier completed periods. Let F and N count favorite picks and submitted picks across the field, including the operator. Set L = (F + 12)/(N + 20) and entrant rate R = (Fᵢ + 24L)/(Nᵢ + 24). For each of G paired games with public share q, compute logit((Fᵍ + 0.5)/(Nᵍ + 1)) − logit(q). Divide the sum by G + 16 to obtain the league offset. Add this offset and logit(R) − logit(L) to the new national logit, then apply the logistic function. Logit inputs are clipped to [0.01, 0.99]. Without q, Legacy uses R. The submission prior adds 19 successes in 20 opportunities at league level and 24 observations at the league rate per entrant.

**Pooled-history** uses the existing ridge logistic fit. Its shared design includes intercept, clipped national logit, missing indicators, spread, home, division, primetime, week and the archived favorite, consensus, popularity, home, spread, recent, team and submission histories. Entrants have partially pooled intercepts and slopes for consensus, home and spread. The national coefficient is centered at one, others at zero. Penalties are 1 for the shared intercept, 12 for other shared terms, 24 for entrant intercepts and 45 for entrant slopes. The live fit uses earlier periods available at cutoff. Before two prior training periods it records Legacy as its fallback. The report counts these warm-up picks explicitly. Reported results describe the deployed sequence, potentially across versions.

## Metric definitions

| Quantity | Definition |
| --- | --- |
| Hard pick, confidence | Favorite at p ≥ 0.5, otherwise underdog. Confidence is max(p, 1 − p). Home classification maps that same pick, including ties. |
| Accuracy, balanced accuracy | Correct / submitted picks. Balanced accuracy averages both class recalls and is unavailable if either class is absent. League results pool picks. |
| Class metrics | Precision = hits / predicted class count. Recall = hits / observed class count. F1 = 2 hits / (predicted + observed). An empty denominator gives N/A. |
| High confidence | Accuracy and sample count for confidence ≥ 70%. Expected correct is the sum of confidences. |
| Binary losses | Brier averages (p − y)² for favorite indicator y. Log loss averages −ln(probability of the chosen side), clipping p to [0.000001, 0.999999]. |
| Benchmark gain | Accuracy and balanced accuracy subtract national in percentage points. Brier skill and relative log loss improvement are 100 × (1 − model loss / national loss) percent. Zero baseline loss gives N/A. |
| Behavioral error | Mean conditional probability minus observed rate on identical submitted picks. Positive means overprediction. |
| League favorite share | Sum(sp) / sum(s) versus actual favorites / submitted picks for each matched game. Zero denominators are unavailable. Each game has equal weight. |
| MAE, RMSE, signed error | Mean absolute, root mean squared and mean signed game share errors in points. Equivalent participant error averages absolute share error × actual submitted count per game. |
| Count losses | The Poisson-binomial PMF convolves Bernoulli probabilities sp, matching independent conditional draws in the base simulator. It differs from the separate shared-shock stress scenario. The shared NFL outcome does not determine who picks which side. Average −ln(max(PMF[actual favorites], 10⁻¹²)). Coverage is the fraction inside the inclusive 5th to 95th count quantiles. |

Positive gains favor the model. There is no universal acceptable loss cutoff. Paired 95% intervals use 2,000 fixed-seed bootstrap replicates of calendar blocks W1–2, W3–4 and so on. Each draw keeps entire games together and weights by pick count. At least four populated blocks are required. These descriptive intervals allow short-range dependence and omit longer-range dependence, fitting uncertainty and multiple-testing correction. They are not optimizer Monte Carlo intervals. Rolling windows require four consecutive observed weeks.

## Behavior, diagnostics and limits

Probability bands are left-closed deciles, with 100% in the last band. Confidence and majority strength start at 50%. Favorite popularity spans the entire domain. Spread bins use half-point Yahoo lines, separating 0–3, 3.5–6.5, 7–10 and 10.5+. The signed home view mirrors these groups with zero separate. Negative means home favorite. Missing bins have no connecting line. Small samples warrant caution, especially below ten picks per band or thirty per entrant.

Raw team opportunities count verified submitted picks involving that team. For new fitted forecasts the recorder also evaluates the same model at team_history = 0 before lock. This removes the contrast between the two teams’ historical selection rates, each shrunk with 12 selections in 24 opportunities. It keeps all other coefficients fixed. The residual is matched observed selections minus expected team-neutral selections. Dividing by matched opportunities + 24 shrinks the rate toward zero for display. At least eight matched opportunities are required to rank an exploratory tendency. This analysis cannot establish fandom or isolate every team-related correlate. Older forecasts and fallback weeks have no neutral variant. The production model has no current market or position coefficients to remove.

Diagnostics use archived rank and points relative to the operator. Archived season pilot membership uses the ledger’s fixed 5% group. The rival chart uses the threshold and season probabilities of the identified saved profile pilot. These display priorities never restrict scoring. Signed discrepancy compares current market and Yahoo home ATS spreads. Equal signs of nonzero lines imply the same favorite. Cover edge is absolute distance from 50% after excluding pushes. ATS agreement compares the higher cover probability with the national majority and excludes ties. The report does not estimate temporal movement because a single archived quote set cannot prove a change over time. Earlier records without exact market thresholds omit that segment.

## Reproducing the synthetic example

```sh
conda run -n nfl-pickem python -m benchmarks.monitoring --output docs/examples/v08
conda run -n nfl-pickem python -m benchmarks.monitoring --full
```

The small fixture has 240 choices. The large timing fixture has 18 weeks × 16 games × 47 opponents. Timing includes both renderers, one individual and the league spectrum. It excludes input construction, SQLite reads, CSV and disk writes.
