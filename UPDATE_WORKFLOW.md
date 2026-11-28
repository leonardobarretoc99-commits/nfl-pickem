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
| `--simulations 12000`, `--seed 9345` | Use the same CLI defaults as `decide`. At least 1,000 simulations are required. |
| `--inbox PATH` | Read browser saves from this folder. The default is `inbox` beside the database. |
| `--report-dir PATH` | Write the timestamped Markdown report here. The default is `reports/`. |
| `--odds-max-age-minutes 60` | Refresh odds if editable games lack quotes inside this window. Allowed values are 1–1,080 minutes. |
| `--force-odds-refresh` | Request a new main-slate snapshot if the validated slate has editable games that can be evaluated. This can spend credits and authorizes another request after an uncertain attempt. |

The global options `--config PATH` and `--db PATH` go before `update`. This workflow requires macOS or Linux file locking and a local report filesystem that supports atomic file publication.

Automatic detection first looks for a single schedule period whose first lock has passed and whose last lock is still ahead. Between slates, it selects the next scheduled period within 72 hours when fresh Group Picks and Spread Only captures are available for it. If there is no such nearby upcoming period, it can select a recently closed period within 72 hours with a fresh Group Picks capture to report that it has no editable games. Overlapping active windows, tied boundary times, or insufficient evidence require a fresh capture or an explicit `--week`. The schedule normalizes playoff rounds to Yahoo scoring periods.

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
