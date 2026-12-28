# Updating an NFL Pick’em decision report

## Save the Yahoo pages

In a signed-in browser, open the league’s **Group Picks** for the scoring period, the national **Pick Distribution** for the same period with **Spread Only** selected, and the league’s **Weekly Performance** table. Save each page as HTML directly to `data/inbox/`. Use your browser’s Save Page command after the page has finished loading. Weekly Performance covers all scoring periods, so save one copy of the table.

Filenames can vary. A browser-added suffix such as `saved page (2).html` is fine. The workflow uses page contents to identify the source and uses the file modification time as the capture time for direct browser saves. Leave those times intact. Historical browser files can remain in the inbox. Keep copied, downloaded, or restored archives outside the inbox when their original capture times are unknown. Copying or renaming a historical file can make its timestamp misleading. For a historical import with known provenance, use the existing `ingest --observed-at` command.

## Run the update

With the project’s `nfl-pickem` Conda environment active, run from the project root:

```sh
python -m pickem update --week 12
python -m pickem update
```

| Option | Behavior |
| --- | --- |
| `--week 12` | Use this scoring period explicitly. |
| `--objective total` | Maximize total expected payout by default. Other choices are `accuracy`, `weekly`, and `season`. |
| `--search auto` | Use exhaustive payout search within the work limit and coordinate search above it. Explicit choices are `exhaustive` and `coordinate`. |
| `--optimization-mode single` | Keep the search winner. Use `consolidated` for a total EV shortlist with exhaustive search. |
| `--optimization-simulations 20000` | Set the draw count used to search, from 1,000 to 50,000. |
| `--candidates 10` | Retain 1–100 distinct slates in consolidated mode, capped by the size of the slate space. |
| `--validation-simulations 50000` | Use 1,000–100,000 independent validation draws in consolidated mode. |
| `--simulations 100000`, `--seed 9345` | Set the independent evaluation draw count and base seed. At least 1,000 evaluation draws are required. |
| `--inbox PATH` | Read browser saves from this folder. The default is `inbox` beside the database. |
| `--report-dir PATH` | Write the timestamped Markdown report here. The default is `reports/`. |
| `--odds-max-age-minutes 60` | Refresh odds if editable games lack quotes inside this window. Allowed values are 1–1,080 minutes. |
| `--force-odds-refresh` | Request a new main-slate snapshot if the validated slate has editable games that can be evaluated. This can spend credits and authorizes another request after an uncertain attempt. |

The global options `--config PATH` and `--db PATH` go before `update`. This workflow requires macOS or Linux file locking and a local report filesystem that supports atomic file publication.

Automatic detection first looks for a single schedule period whose first lock has passed and whose last lock is still ahead. Between slates, it selects the next scheduled period within 72 hours when fresh Group Picks and Spread Only captures are available for it. If there is no such nearby upcoming period, it can select a recently closed period within 72 hours with a fresh Group Picks capture to report that it has no editable games. Overlapping active windows, tied boundary times, or insufficient evidence require a fresh capture or an explicit `--week`. The schedule normalizes playoff rounds to Yahoo scoring periods.

## Search and evaluation

The same settings work on `run`, `update` and `decide`. Profile preferences apply to `run`. These standalone examples use command defaults for omitted options.

```sh
python -m pickem update --week 12 --search exhaustive
python -m pickem update --week 12 --search coordinate
python -m pickem update --week 12 --search exhaustive --optimization-simulations 20000
python -m pickem update --week 12 --simulations 50000
python -m pickem decide --week 12 --objective total --optimization-mode consolidated
```

Automatic search enumerates up to 16 editable games with at most 1,310,720,000 slate-draw pairs, the existing explicit exhaustive ceiling. At 16 games, 20,000 draws fit exactly. Above either limit, single mode with auto reports the reason and uses coordinate search. Explicit exhaustive and consolidated requests fail when enumeration is infeasible. Coordinate search tries one switch at a time from deterministic benchmarks. Accuracy uses marginal cover probabilities with zero optimization draws.

The report records how many slates were evaluated, the size of the full space, and the time spent generating optimization draws and searching. Training and evaluation use separate seeded samples. A benchmark or individual switch can lead in evaluation because the samples differ. Read the sign, size, and paired interval before acting on a warning. Intervals are unadjusted per comparison and quantify Monte Carlo error conditional on the model. The evaluated slate remains the one selected before evaluation.

### Historical synthetic benchmarks

These measurements predate v0.9.0. See the [current 48-entry measurements](docs/optimizer-refinement.md) for the three production configurations.

```sh
python -m benchmarks.search search --legacy-exhaustive
python -m benchmarks.search samples
```

The experiments use fictional 48-entry pools with different standings, market probabilities, pick distributions, and remaining schedules. Each game count from 11 to 16 was tested in three states with 6,000 optimization draws and 24,000 separate evaluation draws. Times below are medians across the three states, except the legacy exhaustive time, measured once per width in the middle-season fixture. Measurements used x86-64 macOS, Python 3.12.11, and NumPy 2.5.5.

| Editable games | Exact candidates | Coordinate candidates | Coordinate seconds | Batched exact seconds | Legacy exact seconds |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 11 | 2,048 | 142–201 | 0.052 | 0.116 | 0.679 |
| 12 | 4,096 | 157–241 | 0.076 | 0.209 | 1.308 |
| 13 | 8,192 | 186–288 | 0.084 | 0.414 | 2.677 |
| 14 | 16,384 | 213–339 | 0.096 | 0.836 | 5.492 |
| 15 | 32,768 | 244–369 | 0.115 | 1.664 | 11.221 |
| 16 | 65,536 | 289–396 | 0.130 | 3.310 | 24.583 |

Coordinate and a tested two-switch refinement both matched exact optimization-sample and holdout EV in all 18 runs to the displayed precision. The two-switch refinement showed no benefit in these cases. At 13 games, exact training/holdout payout estimates were 1,396.48/1,419.71, 3,143.85/3,130.27, and 4,347.53/4,286.18 across the three states. The full search benchmark used 202 MiB peak process RSS including scenario generation and evaluation. These measurements support exact search as an affordable guarantee on the sampled objective. They provide limited evidence about the frequency of coordinate misses in other states.

For the sample-size experiment, each fixture used three training seeds at each size. Costs are mean scenario-generation plus exact search seconds. Holdout EVs are means across the three training seeds on the same separately seeded 36,000-draw holdout for that fixture.

| Fixture | Mean holdout EV at 6k / 12k / 20k training | Distinct slates at 6k / 12k / 20k | Mean cost in seconds at 6k / 12k / 20k |
| --- | --- | --- | --- |
| Early, 13 games | 1,411.16 / 1,405.18 / 1,411.16 | 1 / 3 / 1 | 1.43 / 2.92 / 5.23 |
| Middle, 13 games | 3,125.69 / 3,122.16 / 3,129.07 | 1 / 3 / 2 | 0.86 / 1.69 / 2.82 |
| Late, 16 games | 4,276.27 / 4,276.27 / 4,276.27 | 1 / 1 / 1 | 3.89 / 7.17 / 11.74 |

Training EV and paired errors for each seed are in the CSV output. The largest within-setting distance was two picks. In one middle-season comparison against Highest Cover, paired standard error fell from 21.58 to 15.53 to 9.08 payout units as the evaluation prefix increased from 6,000 to 12,000 to 36,000 draws. Peak process RSS for the sample experiment was 309 MiB. These experiments informed the earlier 6,000 and 12,000 defaults. A2 used repeated searches and common independent evaluation to assess the economic impact of increasing the search budget.

## Freshness and credits

Yahoo captures and the schedule are normally reusable for 24 hours. An older schedule is refreshed, and a newer schedule can also be fetched when known kickoff timing suggests it may predate a recent result. If Group Picks has a current result that Weekly Performance has yet to reflect, the update can proceed with the existing timing warning. Fatal reconciliation failures stop the update before metered acquisition.

A routine update reuses eligible pregame quotes when the editable slate is covered within the refresh window. A recent completed capture can be reused during the window even if individual books have yet to update their quotes. The terminal identifies a refresh, reuse, or skip and includes quota headers when available. The model still applies its existing 18-hour pregame eligibility. If the new capture yields older eligible quotes, they can be used with a warning. Missing eligible coverage blocks the report. A main-slate refresh cannot recover pregame prices for a game that has already started. Alternate markets can still be captured using the separate odds command.

## Configure the Odds API key

The existing `ODDS_API_KEY` environment variable is read only when a new request needs it. For persistence on macOS, use **Keychain Access** to create a password item in your login keychain with item name `nfl-pickem-odds-api`, account equal to your macOS short username, and the API key as its password. Then use a shell session with tracing disabled:

```sh
(
  set +x
  ODDS_API_KEY="$(security find-generic-password -a "$USER" -s nfl-pickem-odds-api -w)" || exit 1
  export ODDS_API_KEY
  python -m pickem update --week 12
)
```

Command substitution passes the key to the child process without echoing it or putting it on the Python command line. The variable is scoped to the subshell. Use your configured Keychain account in place of `$USER` if it differs. Avoid pasting the key into a shell command, source file, report, or example configuration.

## Recover from an interruption

Run the same command again first. Imported observations and provider snapshots already committed to SQLite can be reused. A local sidecar records the pending odds request identifier before dispatch. If the provider response was saved, its snapshot carries that identifier. If no saved snapshot matches and another request is necessary, the update stops. Check provider usage and resolve the failure before using `--force-odds-refresh`. A lost response or a crash before local persistence can leave the provider charge uncertain.

Model runs and their game records are saved together. The report is published after rendering succeeds, with a unique UTC timestamp and run identifier. When validated inputs still match, a rerun reuses the saved run and can publish a missing report. If the slate or prices have changed, the rerun can create a new model run. Earlier reports and observations remain available. Runs with no editable games skip odds and report generation.

Lock and request files live beside the SQLite database. Keep them with the database during recovery. Run manual capture and ingestion commands separately from an active update. A schedule or Yahoo capture can lag a real game result, and the Odds API may omit valid pregame coverage. The command reports detected gaps and uses the captured state for the decision. The standard decision path requires no new schema.

## Prospective strategy tracking

The standard decision report compares strategies from the actual entry's current position. The opt-in prospective report tracks separate hypothetical histories. Each policy replaces the actual entry against the same observed opponents. The tracker never submits selections to Yahoo.

Before enrollment, verify the configured weekly and season awards against the league's rules. Choose the next scoring period whose first game has not locked. For example:

```sh
python -m pickem strategy enroll --start-week 12 --confirm-prizes
python -m pickem update --week 12
python -m pickem strategy picks --cohort 1 --week 12
python -m pickem strategy settle --through 12
```

The first update needs fresh Group Picks, Spread Only, and Weekly Performance for the starting slate, plus a stored and reconciled final Group Picks capture for the preceding period when starting after week 1. Save and ingest the preceding period's final Group Picks if needed. Enrollment stays staged until these checks pass before the first lock. If that boundary is missed, enroll for a later period. Older runs and retrospective evaluations are excluded from the cohort.

Enrollment pins the league configuration, objective, optimizer settings, seed, and strategy code digest. Optional enrollment flags are `--objective`, `--search`, `--seed`, and `--optimization-simulations`. The standalone enrollment default remains 6,000 draws. New-profile `setup --track-from` explicitly supplies that profile's optimization budget at enrollment. Later update flags control the ordinary recommendation. Archived cohorts use their original implementation, including the verified v0.8.0 archive. A recorded cohort can be settled under its original league configuration. New or revised policies require separate enrollment. One Random trajectory uses the seed, version, and game identity.

A decision is eligible only after the ledger records it durably and before the game's validated lock. Prospective tracking requires the selected Yahoo Spread Only and nflverse schedule captures to agree on kickoff. Missing or conflicting timing evidence keeps the selection provisional and blocks new picks for that game. Once reconciled, an earlier lock can invalidate a frozen pick for scoring, while a later kickoff does not reopen a lock already reconciled and recorded. The original decision stays in the ledger. The source cutoff excludes captures imported afterward. The optimizer uses the same eligibility rule as settlement and reporting when it uses frozen picks for locked games. An unconfirmed batch left after interruption cannot count, and an update can retry while affected games remain open.

The separate `prospective-*.md` report covers the weekly trajectory, current point-based rank ranges, coverage, market calibration, and paired point differences. Incomplete settlement produces provisional points or rankings. Prize ranges use the configured awards and the possible placing within unresolved ties. They do not represent verified payments. Missing decisions score zero and are counted separately from incorrect picks. ATS accuracy excludes pushes and missing picks. The comparisons hold opponents' observed behavior fixed. Results over a handful of scoring periods are descriptive.

The archived selections table includes eligible pre-lock picks for the latest period. The trajectory's picks and misses count games processed at lock. Paired comparisons use the policies enrolled in each cohort. If report publication fails after decisions were recorded, run `python -m pickem strategy settle --through WEEK` with the applicable week to regenerate reports from stored data.

The tracker reuses stored inputs and requests no additional sportsbook data. A fault in tracking leaves the ordinary decision report available. Run `strategy settle` after importing final captures to settle without network requests. Corrections generate new settlement evidence while preserving earlier decisions and reports. The tracker never fabricates missing predictions or imports earlier research into prospective standings.

### Backup and migration

`strategy enroll` applies an additive, versioned SQLite migration. Before your first live enrollment, stop writers and make a SQLite backup using a new local destination. For example:

```sh
sqlite3 data/pool.sqlite ".backup 'data/pool-before-prospective.sqlite'"
```

Keep the backup and the original league configuration private. Confirm the backup opens before enrolling. The migration leaves the existing decision tables in place. If rollback is needed, stop writers, preserve the current database and its sidecars, and restore the backup to a separate path first. Validate that copy before using it as the operational database. Restoring a backup reverts database writes made since the backup.

## Opponent forecasts

The standard commands use the original opponent model. To evaluate a challenger decision explicitly, add `--opponent-model pooled-history` to `update` or `decide`. The flag changes the probabilities of editable opponent picks for that scoring period. The run records the selected model, training cutoff and configuration.

For automatic opponent forecast tracking, make the database backup described below and run `python -m pickem opponents enable` once. Future updates record forecasts and write separate aggregate, individual and rival reports to the report directory. The rival display defaults to 5% and supports `update --relevance-threshold 0.10`. Historical research and the independent decision comparison run separately and require only stored inputs.

The update reports how many eligible opponent forecasts were recorded or reused. If a revision is ineligible, the status specifies whether an older eligible forecast still covers the game or coverage is missing.

```sh
python -m pickem opponents research --mode strict
python -m pickem opponents research --mode retrospective
python -m pickem opponents research --mode closing
python -m pickem opponents impact --week 15 --as-of 2026-12-17T17:32:05Z
python -m pickem opponents settle --through 15
python -m pickem opponents report --through 15 --report-dir reports
```

Use the `--as-of` timestamp of a stored and reconciled slate for impact analysis. `opponents settle` updates revealed selections immediately after a valid Group Picks capture, including before NFL results. `opponents report --report-dir reports` retains the standalone settlement report. Omit `--report-dir` to use [profile monitoring](APPLICATION.md#opponent-monitoring-and-retention). Research and impact reports are retrospective experiments. The opponent ledger requires a durable pre-lock write for prospective eligibility.

To enroll a paired strategy comparison, choose a future scoring period and pass the original cohort ID. Both comparison strategies open from the same Weekly Performance snapshot and maintain separate hypothetical scores.

```sh
python -m pickem strategy enroll --start-week NEXT_WEEK --compare-from ORIGINAL_COHORT --confirm-prizes
```

Replace `NEXT_WEEK` and `ORIGINAL_COHORT` with the applicable numbers. The original cohort continues running from its original opening state.

### Opponent ledger backup and recovery

Stop database writers before running the backup and use a fresh destination. Confirm the backup opens before enabling opponent tracking.

```sh
sqlite3 data/pool.sqlite ".backup 'data/pool-before-opponent-forecasts.sqlite'"
sqlite3 data/pool-before-opponent-forecasts.sqlite 'PRAGMA integrity_check;'
python -m pickem opponents enable
```

The versioned opponent migration creates only the opponent schema, forecasts, reveal evidence, and pilot classification tables and indexes. If recovery is required, stop writers and preserve the operational database and its sidecars. Restore the backup to a different local path and validate that file before switching the operational path. Writes since the backup are absent from the restored copy.

See [Opponent modeling and evaluation](OPPONENT_MODELS.md) for the feature provenance, evaluation results and acceptance procedure.
