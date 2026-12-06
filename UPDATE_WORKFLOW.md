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
| `--optimization-simulations 6000` | Set the draw count used to select a slate, from 1,000 to 50,000. |
| `--simulations 12000`, `--seed 9345` | Set the independent evaluation draw count and base seed. At least 1,000 evaluation draws are required. |
| `--inbox PATH` | Read browser saves from this folder. The default is `inbox` beside the database. |
| `--report-dir PATH` | Write the timestamped Markdown report here. The default is `reports/`. |
| `--odds-max-age-minutes 60` | Refresh odds if editable games lack quotes inside this window. Allowed values are 1–1,080 minutes. |
| `--force-odds-refresh` | Request a new main-slate snapshot if the validated slate has editable games that can be evaluated. This can spend credits and authorizes another request after an uncertain attempt. |

The global options `--config PATH` and `--db PATH` go before `update`. This workflow requires macOS or Linux file locking and a local report filesystem that supports atomic file publication.

Automatic detection first looks for a single schedule period whose first lock has passed and whose last lock is still ahead. Between slates, it selects the next scheduled period within 72 hours when fresh Group Picks and Spread Only captures are available for it. If there is no such nearby upcoming period, it can select a recently closed period within 72 hours with a fresh Group Picks capture to report that it has no editable games. Overlapping active windows, tied boundary times, or insufficient evidence require a fresh capture or an explicit `--week`. The schedule normalizes playoff rounds to Yahoo scoring periods.

## Search and evaluation

Both `update` and `decide` accept the search and simulation options. For example:

```sh
python -m pickem update --week 12 --search exhaustive
python -m pickem update --week 12 --search coordinate
python -m pickem update --week 12 --search exhaustive --optimization-simulations 20000
python -m pickem update --week 12 --simulations 50000
```

Automatic mode enumerates the full slate space for up to 16 editable games when combinations multiplied by optimization draws stays at or below 786,432,000. Explicit exhaustive mode raises that work limit to 1,310,720,000 while keeping the 16-game limit. These budgets correspond to roughly 7 and 11 seconds of exact scoring at 16 games in the sample benchmark. Actual times vary. Coordinate mode starts from the deterministic benchmarks and tries one switch at a time. The accuracy objective solves directly from the cover probabilities with zero optimization draws.

The report records how many slates were evaluated, the size of the full space, and the time spent generating optimization draws and searching. Training and evaluation use separate seeded samples. A benchmark or individual switch can lead in evaluation because the samples differ. Read the sign, size, and paired interval before acting on a warning. Intervals are unadjusted per comparison and quantify Monte Carlo error conditional on the model. The evaluated slate remains the one selected before evaluation.

### Synthetic benchmark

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

Training EV and paired errors for each seed are in the CSV output. The largest within-setting distance was two picks. In one middle-season comparison against Highest Cover, paired standard error fell from 21.58 to 15.53 to 9.08 payout units as the evaluation prefix increased from 6,000 to 12,000 to 36,000 draws. Peak process RSS for the sample experiment was 309 MiB. The experiments show the precision benefit of increasing evaluation draws and a mixed holdout result from increasing training draws. They support retaining 6,000 and 12,000 as independent defaults.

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

Lock and request files live beside the SQLite database. Keep them with the database during recovery. Run manual capture and ingestion commands separately from an active update. A schedule or Yahoo capture can lag a real game result, and the Odds API may omit valid pregame coverage. The command reports detected gaps and uses the captured state for the decision. There is no database schema migration.
