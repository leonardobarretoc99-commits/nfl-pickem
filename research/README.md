# Opponent research archive through A7

This branch preserves a local source snapshot against v0.8.0 (f2ea92b). Production v1.0.0 (5047bc6) developed separately. Research files were uncommitted when collected. Their precise execution-time revisions cannot be proven. The private originals retain all wording. This copy removes specific historical scoreboard and case commentary and spells selected seeds as arithmetic expressions of equal value. Study IDs and scenario labels are needed for matching cases and streams. No estimator, budget, prize parameter or selection rule was retuned. The report scripts include study-specific interpretations. Review these before applying them to different inputs.

## Study map

Source names below omit .py. Each A protocol and its matching test module describe the design. The original uses test_research. A5 and A6 share test_a56. Synthetic fixtures are in the tests and study modules. The a7.html file is an empty presentation template.

|Study and source|Question and evidence|Output stem|
|---|---|---|
|Original · study, audit, behavior, forecast, comparison, impact, decisions|Do individual tendencies improve forecasts? Pooled history reduced matched log loss but payout gains were inconclusive. Legacy remained the default.|research|
|A1 · a1, a1_report|Does exact search solve instability? It fixes sampled misses while different seeds still disagree.|exhaustive-search|
|A2 · a2, a2_eval, a2_findings, a2_charts, a2_report|Are seed changes costly? Larger samples reduced tail regret, informing v0.9 search and evaluation budgets.|simulation-stability|
|A3 · a3, a3_eval, a3_charts, a3_report|Can shortlists reduce costly misses? Fresh validation helped both models and became optional in v0.9.|candidate-consolidation|
|A4 · a4, a4_design, a4_engine, a4_findings, a4_pilot, a4_stats, a4_synthetic, a4_report|What is perfect information worth? Both counts and identities mattered. No forecast promotion. Walsh scoring later supported v1 comparisons.|opponent-information-value|
|A5 · a5, a5_exact, a5_last, a56, a56_report|Does recourse help? Rolling improved simulated value. Extra planning gain remained uncertain. No deployed controller.|adaptive-future|
|A6 · a6, a6_skill, a56, a56_report|Does the future law change decisions? Projections were more sensitive than average selection value. Fixed law retained.|adaptive-future|
|A7 · a7, a7_design, a7_inputs, a7_eval, a7_plan, a7_search, a7_stats, a7_report|How does position change trade-offs? Prize boundaries mattered. v1 added reachability, strategy comparisons, weights and a frontier.|competitive-position|

Original outputs are research.md and research.html. A studies write STEM-results.json and STEM-research.md plus HTML except A1. A4 uses STEM.md and STEM.html. A5 and A6 share outputs. Keep these, the six hidden .a*-v1 checkpoint trees and all profile material private. No private inputs are shipped here.

## Environment and synthetic verification

See environment.yml and root requirements.lock. At preservation the Conda Python was 3.12.11 x86_64 on macOS 26.5.1 with NumPy 2.5.5 Accelerate and lxml 6.2.0. The portable specification pins Python and project packages. BLAS and transitive builds can vary by platform. The private inventory records installed versions. Thread settings below follow later protocols, with no contemporaneous proof of every process setting. Use an isolated checkout with no private files for tests.

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
PICKEM_HOME="$(mktemp -d)" conda run -n nfl-pickem python -m unittest discover -s tests -v
```

## Historical replay in a disposable private copy only

Keep the v0.8.0 base and its bundled historical policies intact. A4 pilot and A7 input preparation also need the local v0.9.0 tag (74034ea) for git archive. Use the original research sources for byte comparisons. Restore the matching default profile, non-secret rules, roster and settings, read-only historical SQLite snapshot, journal, original database path identity, Yahoo observations, schedules, prices and retained report directory. No live refresh is part of the design. Work from repository root. A later database can change case selection. Verify archived cutoffs before interpreting new results.

Run the following in order for a new private reproduction only. Commands can replace reports or reuse historical caches. Preserve a separate immutable copy. A1 checks original research.md, A2 reads A1, A3 reads A1 and A2. A4 uses the prior case series. A6 prepares static fits before A5. A7 reuses historical reconstruction and A4/A6 machinery. See A1.md through A7.md including A5-A6.md for checkpoint layout, pilot choices and recovery.

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
conda run -n nfl-pickem python -m research.study --profile default
conda run -n nfl-pickem python -m research.a1
conda run -n nfl-pickem python -m research.a1_report
conda run -n nfl-pickem python -c 'from research.a2 import pilot; pilot()'
conda run -n nfl-pickem python -m research.a2
conda run -n nfl-pickem python -m research.a2_eval
conda run -n nfl-pickem python -m research.a2_report
conda run -n nfl-pickem python -c 'from research.a3 import pilot; pilot()'
conda run -n nfl-pickem python -m research.a3
conda run -n nfl-pickem python -m research.a3_eval
conda run -n nfl-pickem python -m research.a3_report
conda run --no-capture-output -n nfl-pickem python -m research.a4_pilot
conda run --no-capture-output -n nfl-pickem python -m research.a4 --workers 2
conda run --no-capture-output -n nfl-pickem python -m research.a4_synthetic
conda run -n nfl-pickem python -m research.a4_report
conda run --no-capture-output -n nfl-pickem python -m research.a6 --pilot
conda run --no-capture-output -n nfl-pickem python -m research.a6
conda run -n nfl-pickem python -m research.a6_skill
conda run -n nfl-pickem python -c 'from research.a5 import pilot; pilot()'
conda run --no-capture-output -n nfl-pickem python -m research.a5
conda run --no-capture-output -n nfl-pickem python -m research.a5_last
conda run -n nfl-pickem python -m research.a56_report
conda run --no-capture-output -n nfl-pickem python -m research.a7_inputs
conda run --no-capture-output -n nfl-pickem python -m research.a7_search
conda run --no-capture-output -n nfl-pickem python -m research.a7 fit
conda run --no-capture-output -n nfl-pickem python -m research.a7 main
conda run -n nfl-pickem python -m research.a7_plan
conda run --no-capture-output -n nfl-pickem python -m research.a7 confirm
conda run -n nfl-pickem python -m research.a7_report
```

For presentation recovery only, start with copied complete checkpoints and retained upstream results including research.md and the A1 JSON. Run only the six commands ending in _report in sequence. Original study generation includes simulations and has no independent renderer here.

The original and A1 compare seeds 30101 and 40103 with evaluation offset one. A2 uses 80000000 plus case, stage and repetition offsets. A3 uses 300000000 plus case, stage, index and block offsets. A4, A5–A6 and A7 use keyed streams beginning 404, 506 and 707 respectively. Preserve game order and shared draws within comparisons. Historical starts overlap, the same observations informed multiple hypotheses, and simulated intervals omit model misspecification. No realized profitability or exact numerical replication is implied.

## Original protocol

### Offline opponent research

Run from the repository root on the research branch, using the existing Python 3.12 environment.

```sh
conda run -n nfl-pickem python -m research.study --profile default
conda run -n nfl-pickem python -m unittest discover -s tests -v
```

The study needs an existing local profile with an archived season, journal, settled picks, pre-lock observations and at least two earlier training periods. Choose the profile with `--profile`. The script reads the league store and journal through read-only SQLite connections. It performs no refresh, delivery, enrollment or production update. The tests use synthetic fixtures and do not require that profile.

Each run replaces `research.md` and `research.html` under the ignored directory `reports/research-opponents/<profile>/`. Both contain private league details. Keep them local. Markdown includes the analytical tables, policy matrices, switch evidence and participant appendices. HTML adds graphs and expandable participant sections.

## Reproducing the design

- `study.py` assembles the report and computes current priority using the stored pilot and the profile relevance threshold. `audit.py` documents the production equations, simulation and source availability.
- `behavior.py` uses revealed selections for retrospective description, including eventual public shares where available. The residual and split-period screens are exploratory.
- `forecast.py` defines the candidate set and freezes training before the earliest eligible game in each test week. It checks observation and acquisition times. Test inputs use the earlier applicable deadline minus one second. Training may use retrospective shares for earlier games if available by the training cutoff. The operator is excluded from individual scoring.
- `comparison.py` reports matched scores, coverage, chronological variability and week-block uncertainty. Genuine archived forecasts are reported separately. Overlapping observations should only be counted once.
- `impact.py` replays the latest saved run per week and editable slate width, checking source IDs, odds, cutoffs and original simulation metrics. It uses the production simulator, optimizer and payout rules. The common search seeds are 30101 and 40103 with 6,000 draws. Evaluation uses seed + 1 with 16,000 independent draws. Slates through 11 editable games use exhaustive search. Larger slates use coordinate search. The latest verified case also gets a total-payout check with seeds (9000 + 345) and (59000 + 345), 20,000 search draws and 50,000 evaluation draws per seed with offset 100001.
- `decisions.py` reports cross-model policy comparisons and one-pick reversals. Paired Monte Carlo intervals measure simulation noise conditional on an evaluation model. They do not measure forecast uncertainty or guarantee a globally optimal slate.

Use the same code, Python and NumPy versions, profile configuration, archived snapshots and journal state to reproduce numerical results. New reveals, revisions or profile changes can affect eligibility and priorities. Timings vary by machine. The research code does not register a forecasting policy or change a production default.
