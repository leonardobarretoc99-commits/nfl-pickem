from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

from . import __version__, yahoo
from .domain import DataError, load_league, utc
from .providers import SCHEDULE_URL, fetch_odds, fetch_schedule, schedule_rows
from .state import audit_inventory, make_week
from .store import Store


def add_import_flags(cmd):
    group = cmd.add_mutually_exclusive_group()
    group.add_argument("--observed-at", help="Explicit browser capture time with UTC offset")
    group.add_argument("--file-mtime", action="store_true", help="Use trustworthy, local browser-save modification times")
    cmd.add_argument("--no-archive", action="store_true", help="Store parsed rows and hash only")


def add_optimization_flags(command, *, inherit=False):
    from .decision import OPTIMIZATION_DEFAULTS

    choices = {"search": ("auto", "exhaustive", "coordinate"),
               "optimization_mode": ("single", "consolidated")}
    for key, value in OPTIMIZATION_DEFAULTS.items():
        flag = "--" + key.replace("_", "-")
        options = {"choices": choices[key]} if key in choices else {"type": int}
        command.add_argument(flag, default=None if inherit else value, **options,
                             help=f"Profile override (new profile default: {value})" if inherit
                             else f"Default: {value}")


def cli_parser():
    root = ArgumentParser(prog="pickem", description="Local Yahoo spread-pool decision support")
    root.add_argument("--version", action="version", version=f"pickem {__version__}")
    root.add_argument("--config", default="league.toml")
    root.add_argument("--db", default="data/pool.sqlite")
    commands = root.add_subparsers(dest="command", required=True)
    from .application import add_commands
    add_commands(commands)
    commands.add_parser("init", help="Create the database and local inbox")
    ingest = commands.add_parser("ingest", help="Auto-detect and import saved Yahoo pages")
    ingest.add_argument("paths", type=Path, nargs="*", default=[Path("data/inbox")])
    add_import_flags(ingest)
    watch = commands.add_parser("watch", help="Monitor a local folder for new HTML captures")
    watch.add_argument("folder", type=Path, nargs="?", default=Path("data/inbox"))
    watch.add_argument("--poll", type=float, default=3)
    watch.add_argument("--file-mtime", action="store_true")
    watch.add_argument("--no-archive", action="store_true")
    for name in ("audit", "backfill"):
        p = commands.add_parser(name)
        p.add_argument("--through", type=int)
        p.add_argument("--json", action="store_true")
    week = commands.add_parser("week", help="Show Yahoo standings, line, reveal and result states")
    week.add_argument("week", type=int)
    week.add_argument("--as-of")
    schedule = commands.add_parser("schedule")
    sub = schedule.add_subparsers(dest="action", required=True)
    sub.add_parser("fetch").add_argument("--from-season", type=int, default=2010)
    load = sub.add_parser("import")
    load.add_argument("file", type=Path)
    load.add_argument("--observed-at")
    load.add_argument("--from-season", type=int, default=2010)
    odds = commands.add_parser("odds")
    sub = odds.add_subparsers(dest="action", required=True)
    sub.add_parser("capture").add_argument("--event")
    sub.add_parser("events")
    recommend = commands.add_parser("decide", help="Evaluate the remaining open slate")
    update = commands.add_parser("update", help="Ingest Yahoo captures, refresh providers and save a live report")
    opponent_models = ("legacy", "pooled-history")
    from .simulate import OBJECTIVES
    for command in (recommend, update):
        command.add_argument("--opponent-model", choices=opponent_models, default="legacy")
        command.add_argument("--week", type=int)
        goal=command.add_mutually_exclusive_group()
        goal.add_argument("--objective", choices=OBJECTIVES, default="total")
        goal.add_argument("--weekly-weight", type=float)
        add_optimization_flags(command)
        command.add_argument("--seed", type=int, default=9345)
    update.add_argument("--relevance-threshold", type=relevance_threshold, default=0.05)
    update.add_argument("--inbox", type=Path, help="Browser-save folder (default: inbox beside the database)")
    update.add_argument("--report-dir", type=Path, default=Path("reports"))
    update.add_argument("--odds-max-age-minutes", type=int, default=60,
                        help="Refresh editable-game odds older than this (1–1080, default 60)")
    update.add_argument("--force-odds-refresh", action="store_true",
                        help="Request new prices, including after an uncertain prior request")
    tracking = commands.add_parser("strategy", help="Manage prospective strategy tracking")
    actions = tracking.add_subparsers(dest="strategy_action", required=True)
    enroll = actions.add_parser("enroll", help="Enable a versioned prospective cohort before its starting week locks")
    enroll.add_argument("--start-week", type=int, required=True)
    enroll.add_argument("--confirm-prizes", action="store_true")
    enroll.add_argument("--objective", choices=("accuracy", "weekly", "season", "total"), default="total")
    enroll.add_argument("--seed", type=int, default=9345)
    enroll.add_argument("--search", choices=("auto", "exhaustive", "coordinate"), default="auto")
    enroll.add_argument("--optimization-simulations", type=int)
    enroll.add_argument("--compare-from", type=int, metavar="COHORT",
                        help="Start a paired original/challenger optimizer comparison using a started cohort's settings")
    settlement = actions.add_parser("settle", help="Settle and report from stored sources without network requests")
    settlement.add_argument("--through", type=int)
    settlement.add_argument("--report-dir", type=Path, default=Path("reports"))
    revisions = actions.add_parser("picks", help="Inspect prospective pick revisions and their status")
    revisions.add_argument("--cohort", type=int, required=True)
    revisions.add_argument("--week", type=int, required=True)
    recommend.add_argument("--as-of")
    recommend.add_argument("--preview", action="store_true")
    recommend.add_argument("--output", type=Path)
    recommend.add_argument("--json", action="store_true")
    evaluate = commands.add_parser("evaluate", help="Run chronological calibration and pool diagnostics")
    evaluate.add_argument("--through", type=int)
    evaluate.add_argument("--output", type=Path)
    evaluate.add_argument("--json", action="store_true")
    scores = commands.add_parser("score-runs", help="Grade saved live policies after Yahoo settles the week")
    scores.add_argument("--output", type=Path)
    opponents = commands.add_parser("opponents", help="Evaluate and track opponent forecasts locally")
    opponent_actions = opponents.add_subparsers(dest="opponent_action", required=True)
    opponent_actions.add_parser("enable", help="Install the additive opponent forecast ledger")
    for name in ("research", "report", "settle"):
        action = opponent_actions.add_parser(name)
        action.add_argument("--through", type=int)
        action.add_argument("--report-dir", type=Path, default=Path("reports"))
        if name == "report":
            action.set_defaults(application=True, report_dir=None)
            action.add_argument("--profile", default="default")
            action.add_argument("--opponent", action="append", default=[])
            action.add_argument("--opponent-id", action="append", type=int, default=[])
            for option in ("csv", "markdown", "league-spectrum"):
                action.add_argument("--" + option, action="store_true")
        if name == "research":
            action.add_argument("--mode", choices=("strict", "retrospective", "closing"), default="strict")
            action.add_argument("--json", action="store_true")
            action.add_argument("--output", type=Path)
    impact = opponent_actions.add_parser("impact", help="Compare optimizer decisions using stored inputs")
    impact.add_argument("--week", type=int, required=True)
    impact.add_argument("--as-of", required=True)
    impact.add_argument("--objective", choices=("accuracy", "weekly", "season", "total"), default="total")
    impact.add_argument("--search", choices=("auto", "exhaustive", "coordinate"), default="auto")
    impact.add_argument("--optimization-simulations", type=int)
    impact.add_argument("--simulations", type=int, default=12000)
    impact.add_argument("--seeds", type=int, nargs="+", default=[9345, 9347, 9349])
    impact.add_argument("--report-dir", type=Path, default=Path("reports"))
    impact.add_argument("--relevance-threshold", type=relevance_threshold, default=0.05)
    return root


def relevance_threshold(value):
    from argparse import ArgumentTypeError

    threshold = float(value)
    if not 0 < threshold <= 1:
        raise ArgumentTypeError("Use a probability greater than zero and at most one")
    return threshold


def html_files(paths):
    allowed = {".html", ".htm"}
    files = set()
    for path in paths:
        if path.is_file() and path.suffix.lower() in allowed:
            files.add(path.resolve())
        elif path.is_dir():
            for item in path.rglob("*"):
                if item.suffix.lower() in allowed and item.is_file() and not any(
                    re.search(r"(_files|\.files)$", parent.name, re.I) for parent in item.parents
                ):
                    files.add(item.resolve())
        else:
            raise DataError(f"Expected an HTML file or input folder: {path}")
    return sorted(files)


def file_signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def import_html(store, path, observed_at=None, use_mtime=False, archive=True, *, announce=True):
    size, modified = file_signature(path)
    raw = path.read_bytes()
    if (size, modified) != file_signature(path):
        raise DataError("File changed while reading. Import it after the browser finishes saving.")
    page = yahoo.parse(raw, store.league)
    if page is None:
        if announce:
            print(f"Skipped {path.name} (individual picks page)", flush=True)
        return
    basis = "explicit" if observed_at else "browser file mtime" if use_mtime else "unknown"
    if use_mtime:
        observed_at = datetime.fromtimestamp(modified / 1e9, timezone.utc)
    sid, inserted = store.add_yahoo(page, raw, path, observed_at, archive, basis)
    if announce:
        print(f"{'Imported' if inserted else 'Already recorded'} {page.kind} {page.week or ''} "
              f"[snapshot {sid}] {path.name}", flush=True)
    return sid, inserted


def watch_folder(store, args):
    if args.poll <= 0:
        raise DataError("Polling interval must be positive")
    args.folder.mkdir(parents=True, exist_ok=True)
    print(f"Watching {args.folder.resolve()} (Ctrl+C to stop)", flush=True)
    previous, finished = {}, {}
    while True:
        current = {}
        for path in html_files([args.folder]):
            try:
                current[path] = file_signature(path)
            except FileNotFoundError:
                continue
            if current[path] != previous.get(path) or current[path] == finished.get(path):
                continue
            try:
                import_html(store, path, use_mtime=args.file_mtime, archive=not args.no_archive)
            except (DataError, OSError) as exc:
                print(f"{path.name}: {exc}", file=sys.stderr, flush=True)
                if isinstance(exc, OSError) or str(exc).startswith("File changed"):
                    continue
            finished[path] = current[path]
        previous = current
        finished = {path: signature for path, signature in finished.items() if path in current}
        time.sleep(args.poll)


def output(text, path=None):
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(path)
    else:
        print(text, end="" if text.endswith("\n") else "\n")


def audit(store, args):
    active, inventory = audit_inventory(store, args.through)
    if args.json:
        output(json.dumps({"active_week": active, "weeks": inventory}, indent=2))
        return 0
    if args.command == "audit":
        print(f"Audited through week {active}" if args.through else f"Latest Yahoo period with activity: {active}")
        print("Period  Status            Pick grid   Distribution   Games")
        for r in inventory:
            print(f"{r['week']:>6}  {r['status']:<17} {str(r['group'] or '—'):>9}  "
                  f"{str(r['distribution'] or '—'):>13} {r['games']:>7}")
            for code, msg in r["issues"]:
                print(f"        [{code}] {msg}")
        return int(any(code in ("join", "grade", "score", "roster", "rank", "timestamp")
                       for row in inventory for code, _ in row["issues"]))
    prefix = f"{yahoo.BASE}/pickem"
    if store.latest("performance") is None:
        print(f"Weekly Performance: {prefix}/{store.league.id}/weeklyperformance")
    for r in inventory:
        week = r["week"]
        if week > active:
            continue
        if r["group"] is None or (week < active and r["status"] != "final"):
            print(f"Group Picks {week:02}: {prefix}/{store.league.id}/grouppicks?week={week}")
        if r["distribution"] is None:
            print(f"Spread Only {week:02}: {prefix}/pickdistribution?type=s&week={week}")
    print("Refresh the current week’s two HTML pages and Weekly Performance as the slate progresses.")
    return 0


def dispatch(store, args):
    if args.command == "init":
        (store.path.parent / "inbox").mkdir(exist_ok=True)
        Path("reports").mkdir(exist_ok=True)
        print(store.path)
    elif args.command == "ingest":
        paths = html_files(args.paths)
        if args.observed_at and len(paths) != 1:
            raise DataError("--observed-at applies to exactly one file")
        failures = 0
        for path in paths:
            try:
                import_html(store, path, args.observed_at, args.file_mtime, not args.no_archive)
            except (DataError, OSError) as err:
                print(f"{path.name}: {err}", file=sys.stderr)
                failures += 1
        if not paths:
            print("No HTML files found")
        return int(bool(failures))
    elif args.command == "watch":
        watch_folder(store, args)
    elif args.command in ("audit", "backfill"):
        if args.through is not None:
            store.league.check_week(args.through)
        return audit(store, args)
    elif args.command == "week":
        week = store.league.check_week(args.week)
        view = make_week(store, week, args.as_of)
        own = view.people[store.league.my_pick_set]
        before = view.before.get(store.league.my_pick_set)
        rank = view.cumulative.get(store.league.my_pick_set, {}).get("yahoo_rank")
        print(f"Week {week} ({view.status}), Yahoo weekly points {own['points']}, prior points {before}, "
              f"cumulative Yahoo rank {rank if week==store.active_week() and args.as_of is None else 'see Weekly Performance'}")
        if view.status == "final":
            top = sorted(view.people.values(), key=lambda row: row["yahoo_rank"])[:2]
            print("Official placements " + ", ".join(f"{r['yahoo_rank']}. {r['name']} ({r['points']})" for r in top))
        for game in view.games:
            counts = {side: sum(p["team"] == side for p in game.cells.values())
                      for side in (game.favorite, game.underdog)}
            missing = sum(game.pick_state(pid, store.league.my_pick_set) == "missing" for pid in game.cells)
            raw_line = f"-{game.spread:g}" if game.spread is not None else "Off"
            print(f"{game.favorite} {raw_line} vs {game.underdog}: {game.status}; "
                  f"cover={game.resolved_winner or '—'}; visible={list(counts.values())}; missing={missing}; "
                  f"Your pick={game.cells[store.league.my_pick_set]['team'] or '—'}; lock={game.closes or '—'}")
        for code, msg in view.issues:
            print(f"[{code}] {msg}")
    elif args.command == "schedule":
        if args.action == "fetch":
            sid, inserted = fetch_schedule(store, args.from_season)
        else:
            data = args.file.read_bytes()
            rows = schedule_rows(data, store.league, args.from_season)
            sid, inserted = store.add_provider("schedule", rows, data, args.file.name, SCHEDULE_URL,
                                               args.observed_at, {"from_season": args.from_season, "rows": len(rows)})
        print(f"{'Imported' if inserted else 'Already recorded'} nflverse schedule [snapshot {sid}]")
    elif args.command == "odds":
        if args.action == "capture":
            sid, rows, missing, limits = fetch_odds(store, args.event)
            print(f"Odds snapshot {sid} · {len(rows)} paired quotes · {limits['x-requests-remaining']} credits remaining")
            for detail in missing:
                print(detail)
        else:
            rows = store.query("""
                SELECT DISTINCT o.event_id, o.game_key, o.kickoff FROM odds o JOIN snapshots s ON s.id=o.snapshot_id
                WHERE s.season=? AND s.league_id=? AND o.kickoff>? ORDER BY o.kickoff, o.game_key
            """, (*store.identity, utc().isoformat(timespec="microseconds")))
            for row in rows:
                print(row["event_id"], row["game_key"], row["kickoff"])
    elif args.command == "opponents":
        from .opponent_workflow import command
        return command(store, args)
    elif args.command == "strategy":
        from .strategy import strategy_command
        return strategy_command(store, args)
    elif args.command == "update":
        from .update import update
        return update(store, args)
    elif args.command == "decide":
        from .decision import decide
        from .reports import decision_markdown, decision_warnings
        if args.as_of and args.week is None:
            raise DataError("Supply --week with --as-of to identify the scoring period for replay")
        week = store.league.check_week(args.week or store.active_week())
        overall, games = decide(store, week, args.objective, args.simulations, args.seed, preview=args.preview,
                                as_of=args.as_of, search=args.search,
                                optimization_simulations=args.optimization_simulations,
                                optimization_mode=args.optimization_mode, candidates=args.candidates,
                                validation_simulations=args.validation_simulations,
                                opponent_model=args.opponent_model)
        if not args.preview and not args.as_of and any(utc(g["closes"]) <= utc() for g in games.values()):
            raise DataError("A game locked during evaluation. Refresh Group Picks and rerun the current slate.")
        run_id = store.save_run(week, overall["decision_at"], args.objective, overall, games)
        result = {**overall, "run_id": run_id, "games": games}
        for warning in decision_warnings(overall, games):
            print(f"Warning: {warning}", file=sys.stderr)
        output(json.dumps(result, indent=2) if args.json else decision_markdown(overall, games), args.output)
    elif args.command == "score-runs":
        from .evaluate import settled_runs
        output(json.dumps(settled_runs(store), indent=2), args.output)
    elif args.command == "evaluate":
        from .evaluate import counterfactual, field_test, market_test
        from .reports import research_markdown
        through = store.league.check_week(args.through or store.active_week())
        result = {"market": market_test(store), "opponents": field_test(store, through),
                  "strategies": counterfactual(store, through)}
        output(json.dumps(result, indent=2) if args.json else research_markdown(result), args.output)
    return 0


def main(argv=None):
    args = cli_parser().parse_args(argv)
    store = None
    try:
        weight=getattr(args,"weekly_weight",None)
        if weight is not None:
            if not 0 <= weight <= 1e100:
                raise DataError("Use a finite weekly weight from zero through 1e100")
            if args.command != "report":
                args.objective="total" if weight==1 else f"weighted:{weight}"
        if getattr(args, "opponent_action", None) == "report" and args.report_dir:
            if args.opponent or args.opponent_id or args.csv or args.markdown or args.league_spectrum:
                raise DataError("Omit --report-dir for profile monitoring")
            args.application = False
        if getattr(args, "application", False):
            from .application import execute
            return execute(args) or 0
        open_store = (Store.readonly if args.command == "opponents" and
                      args.opponent_action in ("research", "impact", "report") else Store)
        store = open_store(args.db, load_league(args.config))
        return dispatch(store, args)
    except KeyboardInterrupt:
        print("Stopped")
        return 130 if args.command == "update" else 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"pickem: {exc}", file=sys.stderr)
        return 1
    finally:
        if store is not None:
            store.db.close()
