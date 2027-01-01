# Application operations and contracts

## Starting point

The local baseline was 930bb68 (v0.5.0). All 76 synthetic tests passed before changes. The checkout had untracked local configuration, observations, editor files, earlier documentation and an audit. The original README was copied to private ignored storage. A separate read-only SQLite backup passed integrity_check before implementation. No production migration or enrollment was run.

The implementation plan preserves the CLI and model ledgers. Add profile isolation and validation, a local job and report journal, structured analysis, HTML and mail delivery, then exercise them against synthetic data. Freeze the original v0.5.0 policy source before extending the payout interface. Yahoo collection remains subject to platform permission.

## Profiles and acquisition

The default profile lives under `~/.pickem/default`. Use `--profile NAME` on all application commands to address another directory. `PICKEM_HOME` can relocate the root. Keep it outside the checkout. Each folder is owner-only and contains its own league TOML, identity manifest, delivery preferences, journal and reports. New stores get their own database, raw directory and inbox. An existing database can be registered in place by exact configuration match. Registration checks the roster, season, entry, data ownership and existing profile registrations before attaching. Preserve the original database path and keep a separate export directory for each league.

The current Group Picks HTML contains a group header, roster links and, when available, a signed-in entry link. Discovery validates the HTTPS host and numeric group path. The user confirms name, entry and roster completeness. The season defaults to the local NFL season estimated from the UTC calendar with January and February mapped to the preceding season. This is a confirmation prompt because the three URLs alone do not prove the season. Archived exports confirmed these path shapes.

| Source | Browser path on football.fantasysports.yahoo.com |
| --- | --- |
| Group Picks, each week | `/pickem/{league}/grouppicks?week={week}` |
| National distribution, each week | `/pickem/pickdistribution?type=s&week={week}` |
| Weekly Performance, season table | `/pickem/{league}/weeklyperformance` |

Use only exports you are authorized to access. [Yahoo’s API catalog](https://developer.yahoo.com/api/) and [applicable Mexico terms](https://legal.yahoo.com/mx/es/yahoo/terms/otos/index.html) were checked for this implementation. No supported complete feed or express collection permission was established. Automated website access stops here. A login form is detectable in saved HTML. An expired browser session that produced no export is detectable only indirectly through stale or missing observations. There is no browser credential storage or automatic submission.

The reader checks file stability, login indicators, group and page identity, roster equality, scoring cues, page headers and parser reconciliation. Setup asks for explicit confirmation of rules unavailable in these tables. The national page has no group identifier. Isolation relies on separate export directories, game sets, line and kickoff agreement. Supply prior periods at setup or ingest them separately using the advanced CLI. Setup prints coverage gaps. A current run expects new weekly files to cover the selected period. Late historical exports keep their file modification time as a browser-time proxy and actual database ingestion time separately. Modification time cannot prove the precise instant a page was viewed.

Accepted observations use the original snapshot identity, SHA-256 archive, source URL and acquisition clock. The journal links accepted files to snapshot IDs and records sanitized rejection reasons and available identifying fields. Import commits one page at a time. On retry, matching digest, timestamp and durable snapshot skip work. Missing data, login pages, inconsistent rosters, mismatched deadlines, conflicts and stale inputs fail the run before optimization. Replace invalid exports or move them outside the inbox. Refresh all three Yahoo inputs within 24 hours. Strict forecast eligibility still uses availability by cutoff and durable completion before lock.

## Storage and analytical contracts

The application continues to use SQLite and local files. The core store and both v1 ledgers retain their original schema. Registration enables the additive opponent ledger. For an existing store, setup takes a timestamped SQLite backup beside it and checks integrity before writable startup. Strategy enrollment is opt-in. Running setup does not replace existing cohorts.

The separate `journal.sqlite` uses `PRAGMA user_version=1`. Unknown versions and ownership conflicts are rejected.

| Relation | Contract |
| --- | --- |
| owner | Digest of rules, roster and database path |
| captures | Attempt time, disposition, snapshot link, digest, file-time proxy, identified source/week/URL and sanitized error |
| jobs | Event, actual start/end, status, stage, diagnostic category, report and elapsed seconds |
| reports | Immutable JSON, revision, comparable predecessor, series identity, fingerprint, decision run and recording time |
| notices | One row per recipient/event/type with league, report, attempt count and latest state |
| attempts | One execution record per delivery attempt |

`analytics.build` produces the v1 contract from the reconciled view, persisted decision outputs and ledgers. It includes league settings, cutoff, original decision time, source and training references, odds snapshots, engine and opponent digests, seeds, objective, current position, outlook, rival rows, game outcomes, choices, cohort rows and model diagnostics. `journal.persist` collapses exact analytical retries. Changed evidence gets a new revision with a predecessor. A series changes with the model, fallback, engine, settings or rules. Charts only join comparable projections and keep weekly comparisons within a period. Older model runs are never turned into historical projection points. `pickem report --revision 3` re-renders saved data without refitting. The monitoring page overlays current journal status. Re-rendering changes presentation only.

The standard cutoffs and version guards remain active. The archive loader verifies the ZIP and hashes pinned source files in the original order. Both the initial seven-policy implementation and the v0.5.0 paired implementation remain executable. The paired opponent digest is computed from archived module bytes. No cohort digest or previously selected team is updated. Freeze a new implementation before changing versioned files used by a newly enrolled cohort.

### Metric definitions

- Search and evaluation use independent streams. The report replays the evaluation seed and compares each summary to the selected slate. It rejects a numerical disagreement. No search runs when all picks are locked.
- Rank probabilities split a draw evenly across tied positions. Positive prize probability counts draws with a split payout above zero, including a partial share across an award boundary. First-only and no-award lists are padded to two values. Further ranks use the same low/high tie lookup and apply to current, season and simulated future weekly awards. No-prize profiles optimize expected correct picks. The sum of this week and season EV excludes subsequent weekly EV.
- Locked prices must have been acquired before the effective deadline and within the pregame eligibility window. No live play-by-play model exists. If a fully locked slate lacks eligible prices the report omits projections and marks the run incomplete while retaining standings and settlement.
- Relevance uses a 6,000-draw full-field Highest Cover pilot. Removing a rival must improve the user’s fractional payout to count. Season display always includes entries level or ahead. Strict wins and ties use that pilot. Heat cells use the eligible archived forecast, conditional on submission. A revealed blank, a masked pick and an unknown cell have separate labels.
- Prospective strategy comparisons stay inside each cohort. Totals include the opening balance. ATS accuracy divides wins by decisive graded selections. Prize ranges exclude unresolved periods. Observed selections still have hypothetical prize estimates.
- Prospective opponent monitoring uses the latest eligible forecast strictly before the verified lock, known submissions for choice metrics and game-averaged submission-weighted predicted versus observed favorite shares. Log loss, Brier score and accuracy reuse `opponent_evaluation.binary`. Cover calibration is per cohort using eligible settled favorite forecasts. Calibration bins display at 30 observations. This display threshold has no significance interpretation. Retrospective folds, strict replay, ablations and exploratory comparisons remain separate under `opponents research` and `opponents impact`.

## Opponent monitoring and retention

Starting in v0.8.0 the ordinary run continues recording pre-lock forecasts, evaluating verified reveals, publishing the five dashboards and detailed Markdown, and handling configured notifications. Expanded monitoring is offline and on demand. Replace the fictional names below with exact local names. Matching ignores case. Repeat names or use `--opponent-id` for an ambiguous name.

```sh
pickem opponents report
pickem opponents report --profile default --opponent "Entry B" --opponent "Entry C" --through 16
pickem opponents report --opponent-id 2 --league-spectrum --csv
pickem opponents report --opponent "Entry B" --markdown
pickem cleanup
```

Every monitoring request replaces the consolidated `opponents-tables.md` and self-contained `opponents-graphs.html` under `~/.pickem/<profile>/reports/latest/`. Use `--markdown` to also print the document. The optional `opponents.csv` includes the entire league and is removed from the next monitoring publication unless requested again. The HTML uses local JavaScript for sorting and filtering. Select a heading in the navigation, then use the individual audit filters for week range, correctness, minimum confidence, predicted side, venue and team. Detailed sections are limited to requested opponents. See [definitions and limitations](docs/opponent-monitoring.md). All outputs are private. Redact a separate copy before sharing anything.

Both report families share one stable directory. Each switch preserves the other family's last generated files. Request monitoring again after new reveals or corrections. Ordinary runs never refresh the expanded files. The POSIX writer lock serializes publishers. A complete presentation is prepared beside the profile, then a relative `latest` link switches atomically. The previous managed files are retired after a successful switch. A failed analytical job leaves the previous successful presentation in place. A failure can still leave a saved revision, accessible with `pickem report --revision N`. Explicit historical exports go to numeric directories and leave latest unchanged. Older Markdown snapshots preserve their original wording. The operations page includes current journal status.

**Retention audit.** Keep the profile journal with its immutable snapshots and frozen replay inputs, the operational database with sources, model runs, strategy and opponent ledgers, raw archives, receipts, policy archives and all numeric target directories. The latter contain cached `result.json` records alongside target presentations. Back up these records even if you discard ordinary HTML.

`pickem cleanup` previews exact paths. Only `pickem cleanup --apply` removes files. It considers direct files in numeric directories corresponding to journal revisions with archived Markdown. Candidates are the five ordinary HTML pages, individual Markdown files with saved bodies and `analysis.md` when every section has a saved body. Skip incomplete historical archives, symlinks, unknown files, previews, standalone timestamped exports, nested targets and latest. Move hand-edited copies out of managed paths before applying. Regenerate via `pickem report --revision N` and use `pickem target --revision N --opponent "Entry B"` for compatible frozen target inputs. No schema upgrade is needed.

**Diagnostic notifications.** Add `diagnostic` to the comma-separated alerts in `pickem setup --preferences` along with any existing choices. It is opt-in. The normal job evaluates descriptive checks without generating expanded files. The existing recipient and event ledger suppresses identical messages. No alert implies a policy recommendation. These screening defaults reduce sensitivity to isolated misses and can still produce false positives.

| Check | Trigger |
| --- | --- |
| Model | At least 100 matched picks over the last four observed weeks and Pooled-history log loss at least 10% higher or lower than national or Legacy |
| Bias | At least 100 picks and favorite, home or confidence error of at least 10 percentage points in the same direction in each of those four weeks |
| Relevant rival | Season relevance at the configured threshold or higher. At least 20 matched choices in each of two consecutive two-observed-week windows. Recent log loss rises at least 10% and exceeds national |
| Evidence | At least three games with unresolved evidence or missing eligible forecasts. Check source and lock records |

Set integer environment variables `PICKEM_DIAGNOSTIC_PICKS` (minimum 30), `PICKEM_DIAGNOSTIC_BIAS_PP` or `PICKEM_DIAGNOSTIC_LOSS_PCT` (minimum 1 each) before starting the process. Rival and evidence sample floors are fixed. Use `--relevance` during preferences setup to change the default 5% season threshold. Existing mail settings remain in effect. A dry run previews email locally but can still acquire live odds.

## Markdown reports

Manual and scheduled analytical runs, including dry runs, publish both formats in the directory containing the printed `index.html`. The default location is `~/.pickem/default/reports/latest/`. Idle scheduler checks and schedule-only updates have no analytical revision.

| File | Contents |
| --- | --- |
| `analysis.md` | Revision, cutoff, warnings and every report below in one private document |
| `decision.md` | Full slate, both sides of each game, cover and push probabilities, paired benchmarks, single switches, ranks and source record |
| `prospective-cohort<ID>.md` | One report per enrolled cohort, including a status for future or waiting cohorts |
| `prospective.md` | Enrollment status when no cohorts exist |
| `opponents-rivals.md` | Rival intelligence and relevance diagnostics |
| `opponents-aggregate.md` and `opponents-individual.md` | Prospective opponent evaluation |

Run `pickem report` to regenerate both formats from the latest successful revision. Use `pickem report --markdown` to regenerate both formats and print the exact contents of `analysis.md` to standard output. Add `--profile NAME` or `--revision 3` to select a profile or revision. These operations require no simulations, provider calls or mail delivery. Generated files can be replaced during regeneration. Keep annotations in a separate copy. Review and redact private details before uploading any copy.

The application captures the original update renderers’ outputs in the same journal revision as the dashboard data. Identical retries reuse the saved reports. A change in section availability can create a new revision. The standalone `pickem update` command retains its timestamped exports.

Check the cutoff and any incomplete tracking warnings. A locked slate has no new recommendations. Unscored evaluations identify unavailable results. Older revisions lack detailed snapshots, so the application reads the matching model run in read-only mode when available and labels partial summaries from saved dashboard fields. It never substitutes current ledger values or guesses which old timestamped files belong to a revision.

## Scheduling and recovery

`pickem start` runs in the foreground. `pickem start --enable-only` persists enablement for an external runner. A macOS LaunchAgent can invoke the absolute installed `pickem` executable with `tick --profile default` every 60 seconds via StartInterval. On Linux, use the same arguments in a user systemd timer or cron entry, for example `* * * * * /absolute/path/bin/pickem tick --profile default`. Give the process access to the same profile root and secret environment. No system registration happens automatically. `pickem stop` removes enablement. An in-flight job finishes. A foreground interrupt leaves the enabled flag intact.

The scheduler reads UTC schedule times, including international and postseason games. It subtracts the league lock interval. Before acting, profile runs require Yahoo and NFL kickoff agreement. Clocks are evaluated at execution. Only the latest applicable post-session window is replayed after a gap. A missed first check can produce a same-day operational warning. The local machine must be awake, connected and supplied with current exports. No retroactive picks, reminders or forecasts are created.

| Setup option | Default and unit |
| --- | --- |
| --preview | 720 minutes before the first lock |
| Reminder prompt | 30 minutes before the first lock, also refresh before each later kickoff group |
| --reveal / --results | 10 / 240 minutes after kickoff |
| --poll | 60 seconds between foreground checks |
| --attempts / --retry | 4 attempts per event, initially 10 minutes apart with exponential backoff |
| --odds-age | 60 minutes before refreshing editable prices, with 18-hour model eligibility |
| --quota | Warn at 10 remaining reported credits |
| --relevance | 0.05 presentation threshold |
| --model | legacy, with pooled-history opt-in |
| --search / --optimization-mode | auto / single |
| --optimization-simulations / --simulations | 20,000 search and 100,000 independent evaluation draws for new profiles |
| --candidates / --validation-simulations | 10 retained slates and 50,000 validation draws in consolidated mode |

The runner uses the same nonblocking database lock as the update CLI. Orphaned running jobs become interrupted on the next locked entry. Successful scheduled events are suppressed. Manual runs always check freshness. Fresh schedule and paired prices are reused. Paid request receipts survive interruption. If a charge is uncertain, inspect provider usage and receipts before explicitly authorizing `pickem run --force-odds-refresh`. After exhausted retries, correct inputs and run manually. `pickem status` prints recent structured jobs, delivery counts and the last successful report update. Check the journal and private Markdown files for deeper investigation.

A database commit can precede publication. Latest profile publication switches a complete file set atomically. A retry can reuse the saved model run, ledger decisions and projection. For backup, stop scheduling, take SQLite backups of both stores and preserve the private profile, raw archives, receipts and reports. Verify integrity and test restoration separately. Do not copy only a database file with outstanding WAL writes. Preserve the original profile mapping when restoring.

## Optimizer refinement in v0.9.0

The application uses explicit `run` options first, then saved profile preferences, then new defaults for fields introduced in this release. Older profiles retain their saved search and evaluation counts, including 6,000 and 12,000. Loading an older profile fills in auto, single, ten candidates and 50,000 validation draws in memory. An optimizer-only `setup --preferences` command updates the specified settings without prompting for recipients or changing alerts. Restart a running foreground scheduler to load changed preferences.

For a profile with the desired budgets, `pickem setup --preferences --optimization-mode consolidated` enables validation persistently. To adopt all v0.9.0 budgets at the same time, use the following command.

```sh
pickem setup --profile default --preferences --search auto --optimization-mode consolidated \
  --optimization-simulations 20000 --candidates 10 --validation-simulations 50000 --simulations 100000
```

To return to persistent single mode, use `pickem setup --preferences --optimization-mode single`. For a one-run override, use `pickem run --optimization-mode single` or `pickem run --optimization-mode consolidated`. Standalone `update` and `decide` accept the same six options and use command defaults independently of a profile.

Consolidated mode requires total expected payout and feasible exhaustive search. For accuracy, first-place, prize, weekly or season objectives, specify `--optimization-mode single` when the profile uses consolidation. If no applicable prizes exist, the ordinary objective defaults to accuracy. A coordinate request or a slate outside the exhaustive limit raises an error in consolidated mode. Reduce the optimization budget where feasible or explicitly select single mode. Automatic single search reports why it used coordinate search.

The decision report, consolidated Markdown and League outlook show effective search, stage budgets, seeds, measured runtimes and the original winner. For consolidation the table shows each shortlist rank and its optimization, validation and final EV. A negative final difference means the original winner led on the independent sample. The validation selection stands. The interval covers paired simulation error conditional on the forecasts.

### Live acceptance for v0.9.0

After installing the release in the project environment, check the version and profile. Supply fresh authorized Yahoo exports for a paid period with editable games. Allow time before the first lock. The following sequence performs one live run with email delivery suppressed. It can consume odds credits and record eligible tracking evidence.

```sh
pickem --version
pickem status --profile default
pickem run --profile default --dry-run --objective total --search exhaustive \
  --optimization-mode consolidated --optimization-simulations 20000 \
  --candidates 10 --validation-simulations 50000 --simulations 100000
pickem report --profile default --markdown
pickem report --profile default
```

Confirm version 0.9.0, the printed revision and the cutoff in `latest/index.html`. Check the stage counts, the selected row, original rank, switches and signed paired interval against `latest/analysis.md`. Expect the smaller of ten and the number of possible slates. Confirm the same recommendation after offline regeneration. For a later ordinary single-mode check use `pickem run --profile default --dry-run --optimization-mode single` and verify zero validation draws. Each live invocation can refresh prices.

### Prospective tracking

The verified v0.8.0 archive preserves the optimizer, including implicit 6,000-draw settings for existing cohorts. Ordinary profile settings apply to the recommendation. Strategy enrollment pins a separate implementation and configuration. To measure consolidation prospectively, a new cohort with an explicitly versioned consolidated policy is required. The current enrollment command supports single search and the existing opponent comparison. A future policy release must first expose consolidation in enrollment and pin its shortlist, validation budget and streams. At the next eligible scoring period, verify prizes and reconcile the preceding final period, then enroll the new policy before the first lock and run with complete starting captures. See [enrollment details](UPDATE_WORKFLOW.md#prospective-strategy-tracking) and [the optimizer contract](docs/optimizer-refinement.md).

## Delivery and secrets

Recipient addresses and preferences are private per profile. Provision `ODDS_API_KEY`, `PICKEM_SMTP_USER`, `PICKEM_SMTP_PASSWORD` and optional `PICKEM_SMTP_HOST` at process launch. Use Keychain or an equivalent local secret store. Run profiles under separate environments if credentials differ. Never put secrets in command arguments, repository configuration or a scheduler definition.

The default uses authenticated SMTP over TLS on smtp.gmail.com port 465, with certificate verification. For an eligible Gmail account use two-step verification and a dedicated [Google app password](https://support.google.com/mail/answer/185833) according to [Google mail client guidance](https://support.google.com/mail/answer/7104828?hl=en). This requires an account that permits app passwords. OAuth-only providers are unsupported. No provider credentials or delivery were tested against live accounts.

Recipients are handled separately. Events include the first effective lock, a changed choice with a strictly positive lower paired 95% bound and configurable minimum gain, changed standings or results, final weekly settlement and operational problems. The gain threshold is in objective units. No causal explanation is inferred. Reminder and switch expiration is checked before delivery and after SMTP login. Delivery uses plain text and inline HTML tables with static bars.

A durable key covers season, league, event, kind and recipient. Each attempt is reserved transactionally before SMTP. Accepted submissions are suppressed on retries. Failed attempts can retry on a repeated eligible event. Interrupted or uncertain sends require provider verification and suppress blind resend. SMTP acceptance does not prove inbox delivery. Inspect local notices when delivery itself fails. Previews consume no send keys. `pickem report --preview` renders from saved data without a provider call. `pickem run --dry-run` still runs live acquisition and tracking.

## Validation and evidence

Run `python -m unittest discover -s tests -v`. The baseline suite covers parsing, reconciliation, simulation, independent enumeration, ledger and update safeguards. The application tests add discovery, format rejection, isolation, registration, provenance, nested execution recovery, session redirects, effective locks and DST, frozen prices, positive payouts, pushes, delivery suppression, mocked failures, archived policy execution and offline dashboard rendering. No real accounts are required. Synthetic benchmark commands and historical results remain in [the update workflow](UPDATE_WORKFLOW.md).

This project demonstrates point-in-time data engineering, discrete probability modeling, simulation-based optimization, policy versioning, prospective scoring, idempotent local orchestration and monitored reporting. It has no managed service, browser robot, live play-by-play model, guaranteed message delivery or automatic model promotion.

### Analytical email after execution

Every manual or scheduled analytical execution sends a full report to configured recipients, including when the analytical revision is reused. Routine reports are independent of the optional event alert preferences. Schedule-only updates and idle polls do not send analytical reports. Each manual invocation has a new execution identifier. Scheduled retries reuse the event identifier, and delivery reservations suppress duplicate accepted or uncertain submissions. The configured attempt budget applies to definite delivery failures. Analytical publication remains successful if SMTP delivery fails, with the failure recorded in the notification ledger and job detail.

Use `pickem report --email` to send the latest saved report on demand. Each invocation is a new delivery event. It reads saved analytical data and updates only delivery records. Use `pickem report --preview` to generate the full HTML and plain-text email locally. No provider requests are needed. The email shows the latest twelve comparable historical projections, with unavailable metrics marked by a dash. Its recommendations reflect the saved cutoff and can expire. `pickem run --dry-run`, `pickem tick --dry-run` and `pickem start --dry-run` generate previews without sending mail; optimizer execution can still use paid odds.

## Competitive analysis in v0.7.0

### Ordinary decisions

The profile runner chooses its default after resolving the week. It uses total EV when a weekly or season award applies and accuracy otherwise. Explicit first-place objectives work even in prize-free playoffs. Weekly EV and weekly prize require an award for that week. Season EV and season prize require a season award. Explicit total EV requires at least one applicable award.

`pickem run` retains the total-payout default and the existing accuracy default for leagues without prizes. Use one of these one-run overrides. Each command performs a separate live run. Choose the one you want. Dry runs suppress email and can still acquire data, consume odds credits and record eligible prospective evidence.

```sh
pickem run --objective weekly-first --dry-run
pickem run --objective season-first --dry-run
pickem run --objective weekly-prize --dry-run
pickem run --objective season-prize --dry-run
```

The same objective names work with `decide` and `update`. They leave setup preferences, scheduled defaults and enrolled strategies unchanged. Weekly and season first use fractional first-place probability. Weekly and season prize maximize the chance of a positive payout, including a partial split. A period without the requested prizes rejects a prize optimization. Use first place for a rank-only competition. Switch benefits and alert thresholds use percentage points for probability objectives. See [definitions and measurements](docs/competitive-analysis.md).

### Investigate a rival offline

Use a profile with a saved v0.7 projection. The default is the latest revision, weekly scope, catch on points, automatic search and the revision's model, seed and draw budgets. Replace the fictional name, ID, profile and revision below with local values. Names must match exactly ignoring case. Use a profile-local pick set ID if a name is ambiguous.

```sh
pickem target --profile default --opponent "Entry B" --scope weekly --objective catch
pickem target --profile default --opponent-id 2 --scope season --objective beat \
  --revision 5 --opponent-model pooled-history --search auto \
  --optimization-simulations 6000 --simulations 12000 --seed 9345 --markdown
```

Catch includes ties. Beat means strictly ahead on points. Read the feasibility bound before using the selected slate. An impossible goal can give every candidate the same score. Compare the full-field total EV and first-place benchmark on the same evaluation draws. The opponent choices are forecasts unless the game has been revealed. The pooled model retains its existing fallback to legacy until two prior periods supply revealed picks.

Targeting reads the private journal, uses frozen simulation inputs and writes only under `reports/<revision>/targets/<analysis digest>/`. It never acquires prices, sends mail, edits Yahoo, changes strategy histories or replaces ordinary recommendations. The first invocation performs a simulation replay. It saves `result.json`, `target.md` and `target.html`. Repeating the same revision, settings and code reuses the result and can repair missing presentation files. Add `--markdown` to print the full text. Different settings or analysis code produce a separate directory. The replay requires compatible simulator code and a complete source snapshot. Revisions predating v0.7 lack the required frozen inputs. Ordinary historical reports still render with available fields. Keep these files private.

### Live acceptance

1. Confirm the intended profile with `pickem status --profile default`. When ready for an ordinary live refresh, provide current Yahoo exports and run `pickem run --profile default --dry-run`. This can spend credits. Record the printed revision and directory.
2. Open `index.html`, and `analysis.md`. Verify the profile, period, cutoff, saved choices, locks and objective.
3. Run `pickem report --profile default --markdown` to print the combined ordinary report. Use `pickem report --profile default --revision 5` with the recorded revision to rebuild both ordinary formats offline.
4. Run the weekly target example with a local rival, then repeat with `--markdown`. Compare the report cutoff to the ordinary revision. Check that catch equals beat plus tie within rounding, and that the full-field EV benchmark is present. Verify the ordinary recommendation file, job history and delivery counts are unchanged.
5. If testing a league objective, use one explicit override on a subsequent authorized run. Confirm the paired differences are labeled in percentage points. Resume the usual command without an override. Always verify current availability and locks on Yahoo before making any manual selection.

The v0.6 prospective implementation is preserved in a verified source archive with digest prefix `8ca923a6`. Existing original and paired archives remain in use. New cohorts pin the current digest. Previously stored projections and policies are never rewritten. No database migration is needed.

## Competitive position in v1.0.0

Start with the League outlook and the decision section of `analysis.md`. Recommendation is the actual saved policy. Weekly, season and total are independently selected payout strategies. A dot identifies a disagreement. The profile separates popularity from underdog count. Relative results use the opponents highlighted by the reporting threshold, with the entire field included in the prize calculation. See the [definitions](docs/competitive-analysis.md#competitive-comparisons) and [four synthetic examples](docs/examples/competitive.md).

```sh
pickem run
pickem run --weekly-weight 2
pickem run --weekly-weight 0.5 --optimization-mode consolidated
pickem run --objective weekly --optimization-mode single
pickem run --relevance-threshold 0.025
```

A temporary weight changes preference for this invocation. Default total gives one unit of weekly payout the same value as one cumulative unit. Zero selects on season alone, one uses the ordinary total optimizer and two doubles weekly priority. Use the weekly objective for the weekly-only endpoint. Do not combine an explicit objective with a weight. Use finite nonnegative weights through 1e100. A non-unit positive weight requires both prizes. Zero needs season prizes. Ordinary total can still run in the playoffs. The existing accuracy fallback for unprized profiles and probability objectives remain available. The low-level decide and update commands accept the same weight. Detailed cross-strategy comparisons use the profile reporting pipeline.

### Inspect a saved decision offline

```sh
pickem report --frontier
pickem report --revision 1 --weekly-weight 5 --markdown
pickem report --markdown
```

Substitute an eligible revision number. The first two commands replay frozen inputs, without current odds, email or Yahoo operations. They require an editable decision, both prize types, compatible engine, rules and roster, and a matching saved evaluation. Use the ordinary report command to render the stored analysis without new simulations. Missing old comparisons are marked unavailable.

Open the printed index path. Expand a weight interval to see the slate, estimated actual payouts, positive and zero payout probabilities, points and economic cost versus the recommendation. At a breakpoint either adjacent choice maximizes the validation score. The preference row shows the requested offline weight. Revisiting a different interval cannot modify a decision. The ordinary report or next publication replaces the optional view. No extra chart folders, ongoing preference, strategy enrollment or new analytical revision is created by inspection.

### Acceptance check

Run the synthetic suite and `pickem demo` first. With operator-approved fresh inputs and provider access, use `pickem run --dry-run` before lock. Dry run suppresses mail and can still refresh prices. Verify team order, credited points, prize availability, submission state, cutoff and remaining opportunities. Compare the selected slate to total under ordinary settings. Check that total EV sums the three monetary columns. Regenerate the frontier offline for the same revision and verify unchanged recommendations and provider usage. Confirm the next ordinary run has no temporary weight. Keep Yahoo entry manual.

## Yahoo tiebreakers

Version 1.1.0 adds score predictions to the main dashboard and decision Markdown, including consolidated analysis. The existing demo shows a fictional example. No change to ATS selection, prize splitting, enrollment or email setup is required.

### Ordinary workflow

Run `pickem run` with your usual exports. Check the four entries in Yahoo tiebreakers on the dashboard or in `pickem report --markdown`. No weekly configuration is needed. Check Yahoo for editable questions and submit manually.

The application recognizes numbered Yahoo matchup labels in archived group and distribution HTML. In their absence the operator-confirmed convention chooses the latest validated kickoff first and the preceding kickoff second, including postseason games. A single-game slate has one matchup. Simultaneous kickoffs that make either position ambiguous require an override. The highest and lowest questions can still be calculated independently.

**Local freeze and submission deadline are separate.** Without verified deadline information the tool stops new forecasts at the earliest ATS lock of the period as a conservative local policy. Run before that point. This does not establish when Yahoo closes any field. To use confirmed later team-question availability, specify only the optional `team_locks` section with the earlier of the two confirmed team deadlines. Completed games then contribute their observed scores. Locked pending games require eligible pre-lock prices. If even one team's score is unavailable, neither team recommendation is issued.

### Optional private override

Use `~/.pickem/default/tiebreakers.json` or the corresponding profile under `PICKEM_HOME`. The optional `weeks` section takes precedence over automatic identification. Use explicit time offsets. These dates and matchups are fictional.

```json
{
  "season": 2026,
  "team_locks": {"12": "2026-11-29T18:00:00-06:00"},
  "weeks": {
    "12": [
      {"home":"SEA", "away":"ARI", "lock":"2026-11-29T11:55:00-06:00"},
      {"home":"GB", "away":"MIN", "lock":"2026-11-30T19:10:00-06:00"}
    ]
  }
}
```

If Yahoo imposes a common deadline, use it for both. With only game one verified, supply one row. Never enter game two as game one. Check carefully before the first run. The earliest recorded deadline for a matchup remains binding even if a later file extends it. Do not enter a guessed deadline or any credentials. Omit the file for automatic operation.

### Live acceptance

After installing the release, supply fresh Yahoo exports and the usual environment credentials. Confirm clocks, designations, profile and editable games. Dry runs suppress email delivery but still record evidence and may spend credits.

```sh
conda run -n nfl-pickem python -m pickem --version
conda run -n nfl-pickem python -m pickem status --profile default
conda run -n nfl-pickem python -m pickem run --profile default --dry-run
conda run -n nfl-pickem python -m pickem report --profile default --markdown
conda run -n nfl-pickem python -m pickem report --profile default
```

Verify 1.1.0, the UTC locks, home/away orientation and the recommended ATS slate. Compare both score rows and expected errors between formats. Toggle the heatmaps. Reprinting a revision preserves its historical predictions even after lock. Treat these as historical evidence. Only enter still-open predictions on Yahoo, manually. A fresh `pickem run` updates available scores, freezes locked ones and evaluates previous predictions against newly observed final results. The score table reflects the optimizer's slate even if Yahoo has different saved picks. Additional Yahoo questions remain manual.

A due US refresh costs up to two credits with both markets, one more than spreads alone. Missing totals do not force a second request. When upgrading a profile with fresh spread-only data, wait for the next normal refresh. A forced refresh can consume credits. Review any uncertain request receipt before forcing one. Stale prices, unsupported historical lines, missing inputs and low effective samples have different diagnostics. See [score methodology and reproduction](docs/tiebreakers.md).
