# NFL Pick’em optimizer

**v1.1.0** · [Yahoo score setup](APPLICATION.md#yahoo-tiebreakers) · [Score methodology](docs/tiebreakers.md) · [Synthetic score report](docs/examples/tiebreakers.md) · [Compare prize strategies and explore weekly weights](APPLICATION.md#competitive-position-in-v100) · [Synthetic examples](docs/examples/competitive.md)

A local decision-support application for Yahoo NFL against-the-spread contests. It turns league observations and market prices into a recommended slate, estimates the chance of a prize and checks its own forecasts against later results.

Weekly score predictions use Yahoo labels or the league’s reverse kickoff order. The dashboard also ranks every team by its chance of scoring the most or fewest points. Run before the first ATS lock and check [optional overrides and deadline guidance](APPLICATION.md#yahoo-tiebreakers).

**Try it offline** with `pickem demo` after installation. Open `reports/demo/coast/index.html` or `reports/demo/summit/index.html`. Each demo includes five standalone HTML views, a structured data file and an email preview. All names, historical paths, strategy results and monitoring samples are fictional. The current slates use the real simulator and optimizer.

## Why optimize a slate?

A slightly more accurate favorite may be the wrong choice for a trailing entry if nearly every opponent also picks it. A successful underdog pick can gain ground on many competitors simultaneously. A leader faces different incentives. The optimizer scores the full slate against a simulated field and the configured prize schedule. It also supports accuracy, weekly payout and season payout as separate objectives.

The supported format has one point per correct ATS pick, zero for pushes and misses, 18 regular scoring periods, four playoff rounds, individual locks five minutes before kickoff, no confidence weights and no dropped weeks. Weekly prizes apply to the regular season. Weekly and season prize lists can be empty, winner-only or ranked through the roster size. Ties split the available prize mass. Actual Yahoo tiebreakers and verified payments are outside the simulation.

## System

```mermaid
flowchart LR
    Y[Authorized Yahoo exports] --> I[Local inbox and parsers]
    N[nflverse schedule and scores] --> V[Validate games, roster and clocks]
    B[The Odds API] --> V
    I --> V
    V --> S[(League SQLite and raw archive)]
    S --> M[Cover and opponent models]
    M --> O[Shared simulation and slate search]
    O --> E[Independent evaluation]
    E --> T[Prospective ledgers and settlement]
    T --> R[Versioned report data]
    R --> H[Offline HTML and Markdown]
    R --> A[Notification rules and SMTP]
    C[Schedule and effective locks] --> J[Local runner]
    J --> I
    J --> V
    J --> D[(Jobs and delivery journal)]
    D --> R
    D --> A
    A --> D
```

**Acquisition boundary.** The [Yahoo API catalog](https://developer.yahoo.com/api/) does not document all three required Pick’em feeds. [Yahoo’s Mexico terms](https://legal.yahoo.com/mx/es/yahoo/terms/otos/index.html) require express prior permission for automated collection. The application watches for local exports at each run. You still sign in and save Yahoo pages yourself. It never logs into Yahoo, stores cookies or submits picks. The schedule and market feeds can refresh automatically.

**Modeling.** The engine de-vigs two-sided sportsbook prices, estimates discrete margin mass from prior NFL seasons and translates cover and push probabilities to the Yahoo line. The default opponent model combines national shares and shrunk individual tendencies with submission estimates. A regularized pooled logistic challenger is opt-in. Rolling evaluations and strict point-in-time diagnostics are separate from prospective forecasts. No model promotes itself.

**Search.** Each simulation shares one football result across participants. Locked selections stay fixed. Future periods use an abstract signal and participation model. Search uses batched exact masks within a work budget and coordinate search otherwise. Independent evaluation uses paired single-pick comparisons and sensitivity checks.

**Production evidence.** A prospective cohort pins its rules, policy code and opening balance. Picks must be durably recorded before lock. Frozen revisions and append-only settlements support comparison with observed choices. The opponent ledger separately evaluates pre-lock predictions after reveal. See [model research](OPPONENT_MODELS.md) and [operations and data contracts](APPLICATION.md).

## Install

Use CPython 3.12 on macOS or Linux. The live runner requires POSIX locking. Use a fresh virtual environment or an existing compatible environment.

```sh
python3.12 -m venv .venv-pickem
source .venv-pickem/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-build-isolation --no-deps -e .
pickem --version
pickem demo
python -m unittest discover -s tests -v
```

The lock lists the tested Python packages for this environment. The package metadata also allows compatible dependency ranges. CI runs the synthetic suite and renders the installed demo without Yahoo, SMTP or sportsbook credentials.

## Configure a league

1. In a signed-in browser, save complete HTML for Group Picks, Spread Only national distribution and Weekly Performance into a dedicated export directory. Include prior periods where available. Preserve original file times. Never copy archived pages into the inbox to simulate new observations.
2. Run setup. Supply your league URL and confirm the detected name, season, entry and supported rules. Enter awards in descending order, for example `100,50,25`. Leave a prize list blank to disable it. Leave recipients blank to disable delivery.
3. Set `ODDS_API_KEY` in the runner’s environment using a local secret store. Setup checks presence. Only a live request can verify the provider account. For email also supply `PICKEM_SMTP_USER` and `PICKEM_SMTP_PASSWORD` as described in the [runbook](APPLICATION.md).

```sh
pickem setup --inbox "$HOME/PickemExports"
pickem test-email --dry-run
pickem run --dry-run
pickem status
pickem report --preview
```

**Dry run suppresses email only.** The run command still updates SQLite, records eligible evidence and may spend odds credits. Use `demo` for fully offline operation. Use `report` to re-render an existing projection offline. Run `pickem test-email` separately when ready to send a real message to configured recipients.

For a second league, pass `--profile second` to each command and use a separate export directory. For a new league, optional `setup --track-from WEEK --confirm-prizes` enrolls the original benchmark cohort. It needs a complete pre-lock starting slate and the preceding final period where applicable.

### Existing installation

Register the existing database in place once. This creates a verified backup and preserves both enrolled policies and historical observations. Keep the original database and adjacent raw archive together.

```sh
pickem setup --existing data/pool.sqlite --league league.toml --inbox data/inbox
pickem run
pickem report
```

### Optimizer refinement in v0.9.0

New profiles and standalone decisions use automatic search, 20,000 optimization draws and 100,000 independent evaluation draws. Existing profiles keep their stored budgets. Single search is the default. For total expected payout, consolidated mode validates the top ten slates on 50,000 fresh draws before final evaluation. Legacy is the default opponent model.

Use `pickem run --optimization-mode consolidated` once. For persistent settings on an existing profile, run the following command once, then use `pickem run` as usual.

```sh
pickem setup --preferences --optimization-mode consolidated --search auto \
  --optimization-simulations 20000 --candidates 10 --validation-simulations 50000 --simulations 100000
```

Use `--optimization-mode single` for other objectives. The League outlook and `analysis.md` include the selection stages, runtimes and paired results. See the [operator guide](APPLICATION.md#optimizer-refinement-in-v090) and [synthetic benchmarks](docs/optimizer-refinement.md).

### Competitive analysis

Run `pickem run --objective weekly-first --dry-run` for a one-time first-place objective. The other new choices are `season-first`, `weekly-prize` and `season-prize`. A normal run uses total expected payout by default. Dry runs still perform acquisition.

Investigate a saved v0.7 revision offline with `pickem target --opponent "Entry B" --scope weekly --objective catch --markdown`. Use `--objective beat` to require a strict points lead. Targeted reports stay separate from ordinary recommendations. See [operator commands](APPLICATION.md#competitive-analysis-in-v070) and [methodology and benchmarks](docs/competitive-analysis.md).

Synthetic reports show [weekly first](docs/examples/v07/weekly-first.md), [season first](docs/examples/v07/season-first.md), [weekly prize](docs/examples/v07/weekly-prize.md), [season prize](docs/examples/v07/season-prize.md), [weekly catch](docs/examples/v07/weekly-catch.md) and [season beat](docs/examples/v07/season-beat.md).

### Scheduling

```sh
pickem start
# In another terminal
pickem status
pickem stop
```

The foreground runner uses scheduled kickoff times to plan previews, pre-lock checks, post-kickoff reveals and results. It persists attempts and suppresses duplicate notices. It can only work while the machine is available and Yahoo exports are current. See [unattended operation](APPLICATION.md) for persistent enablement and an external timer.

## Reports

v0.8.0 adds offline [opponent monitoring](APPLICATION.md#opponent-monitoring-and-retention). Use `pickem opponents report` for the league or add `--opponent "Entry B" --csv` for detail and an observation export. The latest directory holds `opponents-tables.md` and `opponents-graphs.html` separately from ordinary reports. Browse the [fictional example](docs/examples/v08/opponents-tables.md) and [metric definitions](docs/opponent-monitoring.md). Use `pickem cleanup` to preview disposable historical presentations. Explicit revision exports and frozen target results retain numeric paths.

Each analytical run saves the HTML dashboards, detailed Markdown files and a combined `analysis.md` together under the profile’s `reports/latest/` directory. The combined file contains private league information. Review and redact a copy before sharing it.

```sh
pickem report                     # Rebuild both formats offline
pickem report --markdown          # Rebuild Markdown and print analysis.md
pickem report --revision 3 --markdown
```

These commands use saved results without running the optimizer, refreshing odds or sending email. See the [operator guide](APPLICATION.md#markdown-reports) for file names and older revision coverage.

| View | Question |
| --- | --- |
| League outlook | What are my current rank, expected payouts and positive-prize chances? |
| Rival intelligence | Whose removal would increase my simulated payout? |
| Selection map | What did rivals appear likely to select, and what was later revealed? |
| Strategy results | How have prospective policies performed from a common start? |
| Operations | Are sources, delivery, settlement and forecast quality healthy? |


The application sends optional reminders, statistically supported switches, material outlook updates, weekly summaries and operational alerts. Deliveries have plain-text fallbacks. Numerical values remain accessible without JavaScript.

## Repository map

| Path | Responsibility |
| --- | --- |
| `pickem/profiles.py`, `yahoo.py`, `providers.py` | Onboarding, local acquisition, roster validation and external feeds |
| `store.py`, `state.py`, `update.py` under `pickem/` | SQLite, provenance, reconciliation, odds receipts and reusable decisions |
| `probability.py`, `opponents.py`, `opponent_*.py` | Margin modeling, field estimation, validation, relevance and monitoring |
| `decision.py`, `simulate.py` | Objectives, shared scenarios, search and independent comparison |
| `strategy*.py`, `policy_archive/` | Versioned enrollment, executable history, freezes and settlement |
| `application.py`, `scheduler.py`, `journal.py` | Local orchestration, retry windows and structured execution records |
| `analytics.py`, `dashboard.py`, `dashboard.css`, `notifications.py` | Report data, presentation, event rules and delivery |
| `demo.py`, `tests/`, `benchmarks/` | Offline examples, regression suite and synthetic search experiments |

See [advanced update commands](UPDATE_WORKFLOW.md) for the earlier manual workflow. The local database, profiles, credentials, exports and live reports are private. Only synthetic examples belong in a public demonstration.

Every analytical run emails the full report to configured recipients. Use `pickem report --email` for a new delivery of the latest saved report or `pickem report --preview` for the offline HTML and text preview.
