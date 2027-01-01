"""Run the live workflow with reusable observations and recoverable reports."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import asdict
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .cli import html_files, import_html
from .decision import (OptimizationError, evaluate_slate, future_periods, optimization_options, search_plan,
                       validate_objective, validate_week)
from .domain import DataError, stamp, utc
from .probability import current_quotes
from .opponent_workflow import track_opponents
from .providers import fetch_odds, fetch_schedule, require_odds_key
from .reports import decision_markdown, decision_warnings
from .state import historical_views, make_week

YAHOO_SOURCES = {
    "group": "Group Picks",
    "distribution": "Spread Only Pick Distribution",
    "performance": "Weekly Performance",
}
SOURCE_KINDS = (*YAHOO_SOURCES, "schedule")
SOURCE_AGE = timedelta(hours=24)
WEEK_WINDOW = timedelta(hours=72)
MODEL_ODDS_MINUTES = 18 * 60


@contextmanager
def update_lock(database):
    try:
        import fcntl
    except ImportError:
        raise DataError("update requires POSIX file locking (macOS or Linux)") from None
    with database.with_suffix(database.suffix + ".update-lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DataError("Another update is running for this database") from None
        yield


def atomic_write(path, content, *, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
            if replace:
                temporary.replace(path)
            else:
                os.link(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def ingest_inbox(store, inbox):
    archived = (store.path.parent / "raw").resolve()
    if inbox.resolve().is_relative_to(archived):
        raise DataError("Use a browser-save inbox outside the raw archive")
    paths = html_files([inbox]) if inbox.exists() else []
    counts, imported = Counter(), set()
    for path in paths:
        if path.is_relative_to(archived):
            continue
        # Content-addressed files copied from the archive cannot supply fresh capture times.
        if len(path.stem) == 64 and store.query("""
            SELECT 1 FROM snapshots WHERE sha256=? AND archive_path IS NOT NULL LIMIT 1
        """, (path.stem,)):
            print(f"Warning: ignored archived capture {path.name}", flush=True)
            continue
        try:
            result = import_html(store, path, use_mtime=True, announce=False)
        except (DataError, OSError) as exc:
            print(f"Warning: ignored {path.name}: {exc}", flush=True)
            continue
        if result is None:
            print(f"Warning: ignored {path.name}: individual picks page", flush=True)
            continue
        snapshot_id, inserted = result
        counts["imported" if inserted else "reused"] += 1
        if inserted:
            imported.add(snapshot_id)
    print(f"Yahoo inbox: {counts['imported']} imported, {counts['reused']} already recorded", flush=True)
    return imported


def recent(snapshot, at, age):
    return snapshot is not None and snapshot["observed_at"] is not None and (
        at - age <= utc(snapshot["observed_at"]) <= at
    )


def refresh_schedule(store):
    at = utc()
    schedule = store.latest("schedule", as_of=at)
    if recent(schedule, at, SOURCE_AGE):
        print(f"Schedule: reused snapshot {schedule['id']}", flush=True)
    else:
        snapshot_id, _ = fetch_schedule(store)
        print(f"Schedule: refreshed snapshot {snapshot_id}", flush=True)
        schedule = store.latest("schedule", as_of=utc())
    if schedule is None:
        raise DataError("No timed nflverse schedule is available")
    return schedule


def detect_week(store, schedule, at):
    """Prefer a period whose first game has locked and whose last lock is ahead."""
    bounds = defaultdict(list)
    rows = store.query("""
        SELECT g.week, s.kickoff FROM schedule s JOIN games g USING(game_key)
        WHERE s.snapshot_id=? AND g.season=? AND g.week BETWEEN 1 AND ? AND s.kickoff IS NOT NULL
    """, (schedule["id"], store.league.season, store.league.periods))
    lock_gap = timedelta(minutes=store.league.lock_minutes)
    for row in rows:
        bounds[row["week"]].append(utc(row["kickoff"]) - lock_gap)
    spans = {week: (min(locks), max(locks)) for week, locks in bounds.items()}
    in_progress = [week for week, (first, last) in spans.items() if first <= at < last]
    if len(in_progress) == 1:
        return in_progress[0]
    if len(in_progress) > 1:
        choices = ", ".join(str(week) for week in sorted(in_progress))
        raise DataError(f"Automatic week detection is ambiguous: schedule windows overlap for weeks {choices}. Use --week.")

    upcoming = sorted((first, week) for week, (first, _) in spans.items() if at < first)
    if upcoming and upcoming[0][0] <= at + WEEK_WINDOW:
        first, week = upcoming[0]
        if len(upcoming) > 1 and upcoming[1][0] == first:
            raise DataError(f"Automatic week detection is ambiguous: weeks {week} and {upcoming[1][1]} "
                            "have the same first lock time. Use --week.")
        # A future schedule alone cannot establish that Yahoo has published that slate.
        if all(recent(store.latest(kind, week, as_of=at), at, SOURCE_AGE)
               for kind in ("group", "distribution")):
            return week
        raise DataError(f"Week {week} is next on the schedule, but fresh Group Picks and Spread Only "
                        "captures are required to select it automatically. Save both or use --week.")
    finished = sorted(((last, week) for week, (_, last) in spans.items() if last <= at), reverse=True)
    if finished and finished[0][0] >= at - WEEK_WINDOW:
        last, week = finished[0]
        if len(finished) > 1 and finished[1][0] == last:
            raise DataError("Automatic week detection is ambiguous: recent weeks share a last lock time. Use --week.")
        if recent(store.latest("group", week, as_of=at), at, SOURCE_AGE):
            return week
    raise DataError("Cannot determine a scoring period from the schedule and fresh Yahoo captures. Use --week.")


def check_yahoo_captures(store, week, at):
    problems = []
    for kind, label in YAHOO_SOURCES.items():
        period = None if kind == "performance" else week
        snapshot = store.latest(kind, period, as_of=at)
        if snapshot is None:
            detail = ("has no trustworthy capture time" if store.latest(kind, period) is not None
                      else "is missing")
        elif not recent(snapshot, at, SOURCE_AGE):
            detail = "is stale (capture older than 24 hours)"
        elif store.query("""
            SELECT COUNT(*) FROM snapshots
            WHERE kind=? AND season=? AND league_id=? AND week IS ? AND observed_at=?
        """, (kind, *store.identity, period, snapshot["observed_at"]))[0][0] > 1:
            detail = "has conflicting captures with the same observation time"
        else:
            continue
        problems.append(f"{label} {detail}")
    if problems:
        raise DataError(". ".join(problems) + f". Save fresh Yahoo pages for week {week}.")


def week_inputs(store, args, week, at):
    check_yahoo_captures(store, week, at)
    view = make_week(store, week, as_of=at)
    if getattr(args, "profile_run", False):
        for kind, weeks in getattr(args, "new_periods", {}).items():
            if week not in weeks:
                raise DataError(f"New Yahoo {kind} capture does not match selected period {week}")
        from .strategy import lock_deadlines
        from .opponent_ledger import prior_deadline
        locks = lock_deadlines(store, view)
        if any(code == "distribution" for code, _ in view.issues) or not all(locks.values()):
            raise DataError("Incomplete distribution or unreconciled Yahoo and NFL deadlines")
        for game in view.games:
            earlier = prior_deadline(store, game.key)
            if earlier and earlier < game.closes:
                if game.status == "upcoming":
                    raise DataError("Previously recorded deadline conflicts with current schedule.")
                game.closes = earlier
    # Run the existing checks before any metered request.
    pending, edit = validate_week(store.league, view, args.objective, args.simulations,
                                  require_editable=False)
    if edit:
        if args.seed < 0:
            raise OptimizationError("Use a nonnegative seed")
        search_plan(len(edit), args.objective, args.search, args.optimization_simulations,
                    args.optimization_mode, args.candidates, args.validation_simulations)
    return view, pending, edit


def odds_receipt(store, path):
    if not path.exists():
        return None, None
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
        request_id = receipt["id"]
        if not isinstance(request_id, str) or not isinstance(receipt["games"], list):
            raise ValueError("Invalid receipt")
    except (ValueError, TypeError, KeyError):
        raise DataError("The local odds request record is unreadable. Inspect it before authorizing another request.") from None
    rows = store.query("""
        SELECT * FROM snapshots WHERE kind='odds' AND season=? AND league_id=?
        AND (id=? OR json_extract(metadata_json, '$.request_id')=?)
        ORDER BY id DESC LIMIT 1
    """, (*store.identity, receipt.get("snapshot_id"), request_id))
    return receipt, rows[0] if rows else None


def quota_at(store, snapshot_ids):
    for snapshot_id in sorted(snapshot_ids, reverse=True):
        row = store.query("SELECT metadata_json FROM snapshots WHERE id=?", (snapshot_id,))[0]
        remaining = json.loads(row["metadata_json"]).get("quota", {}).get("x-requests-remaining")
        if remaining is not None:
            return f" · last reported credits remaining: {remaining}"
    return ""


def decision_quotes(store, pending, at, args):
    if not getattr(args, "profile_run", False):
        return current_quotes(store, at)
    quotes = current_quotes(store, at, available_by=at)
    for game in pending:
        if game.status == "locked":
            lock = utc(game.closes) - timedelta(microseconds=1)
            quotes[game.key] = current_quotes(store, lock, available_by=lock).get(game.key, [])
    return quotes


def ensure_odds(store, view, pending, edit, args, at, receipt_path):
    quotes = decision_quotes(store, pending, at, args)
    fresh = current_quotes(store, at, hours=args.odds_max_age_minutes / 60)
    due = {game.key for game in edit if not fresh.get(game.key)}
    missing = {game.key for game in pending if not quotes.get(game.key)}
    blocked = [game.key for game in pending if game.key in missing and game.kickoff and
               (utc(game.kickoff) <= at or getattr(args, "profile_run", False) and game.status == "locked")]
    if blocked:
        raise DataError("No eligible pregame odds for already started games: " + ", ".join(blocked)
                        + ". Refresh results or wait for Yahoo to grade them before retrying.")
    receipt, saved = odds_receipt(store, receipt_path)
    covered_recently = saved is not None and recent(
        saved, at, timedelta(minutes=args.odds_max_age_minutes)
    ) and (due | missing) <= set(receipt["games"])
    warnings = []
    if args.force_odds_refresh or ((due or missing) and not covered_recently):
        if receipt and saved is None and not args.force_odds_refresh:
            raise DataError("An earlier Odds API request may have consumed credits without saving an observation. "
                            "Review provider usage, then use --force-odds-refresh to authorize another request.")
        require_odds_key()
        request = {"id": uuid4().hex, "started_at": stamp(at), "games": [game.key for game in pending]}
        atomic_write(receipt_path, json.dumps(request), replace=True)
        fetch = fetch_odds
        if getattr(args, "profile_run", False) and edit:
            from .tie_workflow import combined
            fetch = combined
        sid, rows, problems, _ = fetch(store, schedule_snapshot=view.schedule, request_id=request["id"])
        # A successful capture can deduplicate against an existing observation.
        atomic_write(receipt_path, json.dumps({**request, "snapshot_id": sid}), replace=True)
        warnings.extend(problems)
        detail = f"captured snapshot {sid} ({len(rows)} paired quotes)"
        used_ids = {sid}
        at = utc()
    else:
        used_ids = {sid for game in pending for _, sid in quotes.get(game.key, [])}
        if saved is not None and covered_recently and (due or missing):
            used_ids.add(saved["id"])
            detail = f"reused recent capture {saved['id']}"
            warnings.extend(json.loads(saved["metadata_json"]).get("unmatched", []))
        else:
            ids = ", ".join(str(sid) for sid in sorted(used_ids))
            detail = f"reused snapshots {ids}"
            if receipt and saved is None:
                warnings.append("An earlier odds request has no persisted result. Existing prices are sufficient.")
    print(f"Odds: {detail}{quota_at(store, used_ids)}", flush=True)
    return at, warnings


def code_version():
    digest = sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return f"sha256:{digest.hexdigest()}"


def run_identity(store, args, view, history, pending, quotes, version, cutoff=None):
    def source_ids(item):
        return {kind: getattr(item, kind)["id"] if getattr(item, kind) else None for kind in SOURCE_KINDS}

    inputs = {
        "league": asdict(store.league),
        "model": [args.objective, args.seed, optimization_options(args), version],
        "sources": source_ids(view),
        "history": [[prior.week, source_ids(prior)] for prior in history],
        "games": [[game.key, game.status, [[asdict(quote), sid] for quote, sid in quotes.get(game.key, [])]]
                  for game in pending],
    }
    opponent_model = getattr(args, "opponent_model", "legacy")
    inputs["opponent_model"] = opponent_model
    if opponent_model != "legacy" and cutoff is not None:
        at = stamp(cutoff)
        inputs["opponent_training"] = [row[0] for row in store.query("""
            SELECT id FROM snapshots WHERE season=? AND league_id=? AND acquired_at<=? AND observed_at<=?
            AND (week IS NULL OR week<?) AND kind IN ('group', 'distribution', 'performance', 'schedule')
            ORDER BY id
        """, (*store.identity, at, at, view.week))]
    return sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def saved_decisions(store, week, identity):
    rows = store.query("""
        SELECT id, metadata_json FROM model_runs WHERE season=? AND league_id=? AND week=?
        AND json_extract(metadata_json, '$.update.input_id')=? ORDER BY id DESC LIMIT 1
    """, (*store.identity, week, identity))
    if not rows:
        return None
    run_id = rows[0]["id"]
    overall = json.loads(rows[0]["metadata_json"])
    games = {row["game_key"]: json.loads(row["report_json"]) for row in store.query(
        "SELECT game_key, report_json FROM model_games WHERE run_id=? ORDER BY rowid", (run_id,)
    )}
    return run_id, overall, games


def decision_report(run_id, overall, games):
    update_id = overall["update"]["id"]
    source_ids = ", ".join(f"{source} {sid}" for source, sid in overall["source_ids"].items())
    footer = (f"\n## Update record\n\n"
              f"- Update ID `{update_id}` and model run `{run_id}`\n"
              f"- Decision cutoff `{overall['decision_at']}`\n"
              f"- Source snapshots {source_ids}\n"
              f"- Code `{overall['update']['code']}`\n")
    return decision_markdown(overall, games) + footer


def publish_report(directory, run_id, overall, games):
    timestamp = utc(overall["decision_at"]).strftime("%Y%m%dT%H%M%S%fZ")
    update_id = overall["update"]["id"]
    path = directory / f"{overall['season']}-week{overall['week']:02}-{timestamp}-run{run_id}-{update_id[:8]}.md"
    if not path.is_file():
        atomic_write(path, decision_report(run_id, overall, games))
    return path


def track_strategies(store, week, directory, cutoff, *, make_picks=False):
    from .strategy_store import installed

    try:
        if installed(store):
            from .strategy import run_tracking
            return run_tracking(store, week, directory, make_picks=make_picks, cutoff=cutoff)
    except Exception as exc:
        print(f"Prospective tracking incomplete: {exc}", file=sys.stderr)
        return False


def run_update(store, args, database, *, result=None, imported=None):
    if not 1 <= args.odds_max_age_minutes <= MODEL_ODDS_MINUTES:
        raise DataError("Use --odds-max-age-minutes between 1 and 1080")
    explicit = store.league.check_week(args.week) if args.week is not None else None
    if imported is None:
        imported = ingest_inbox(store, args.inbox or store.path.parent / "inbox")
    schedule = refresh_schedule(store)
    clock = utc()
    week = explicit if explicit is not None else detect_week(store, schedule, clock)
    print(f"Scoring period: week {week} ({'explicit' if explicit is not None else 'automatic'})", flush=True)
    if args.objective is None:
        args.objective = "total" if any(store.league.payout(week)) or any(store.league.final) else "accuracy"
    validate_objective(store.league, week, args.objective)
    view, pending, edit = week_inputs(store, args, week, clock)

    # A daily schedule can predate the finish of a game still awaiting grades.
    after_game = timedelta(hours=4)
    if any(game.status == "locked" and game.kickoff
           and utc(schedule["observed_at"]) < utc(game.kickoff) + after_game <= clock
           for game in view.games):
        sid, _ = fetch_schedule(store)
        print(f"Schedule: refreshed snapshot {sid} to check recent results", flush=True)
        clock = utc()
        view, pending, edit = week_inputs(store, args, week, clock)

    for kind, label in YAHOO_SOURCES.items():
        snapshot = getattr(view, kind)
        status = "imported" if snapshot["id"] in imported else "reused"
        print(f"Yahoo {label}: {status} snapshot {snapshot['id']} ({snapshot['observed_at']})", flush=True)
    for _, warning in view.issues:
        print(f"Warning: {warning}", flush=True)
    if not edit:
        print("Odds: skipped. Optimization: skipped because there are no remaining editable games.")
        strategies_ok = track_strategies(store, week, args.report_dir, clock)
        opponents_ok = track_opponents(store, week, args.report_dir, clock)
        if result is not None:
            result.update(tracking=False not in (strategies_ok, opponents_ok), view=view, pending=pending, cutoff=clock, games={}, run_id=None, overall={})
        return 0
    list(future_periods(store, view))
    print("Data quality: passed preflight", flush=True)

    season, league_id = store.identity
    receipt = database.with_suffix(database.suffix + f".update-odds-{season}-{league_id}.json")
    cutoff, warnings = ensure_odds(store, view, pending, edit, args, clock, receipt)
    view, pending, edit = week_inputs(store, args, week, cutoff)
    if not edit:
        print("Optimization: skipped because there are no remaining editable games.")
        strategies_ok = track_strategies(store, week, args.report_dir, cutoff)
        opponents_ok = track_opponents(store, week, args.report_dir, cutoff)
        if result is not None:
            result.update(tracking=False not in (strategies_ok, opponents_ok), view=view, pending=pending, cutoff=cutoff, games={}, run_id=None, overall={})
        return 0
    quotes = decision_quotes(store, pending, cutoff, args)
    missing = [game.key for game in pending if not quotes.get(game.key)]
    if missing:
        raise DataError("No eligible paired pregame odds after capture/reuse for " + ", ".join(missing)
                        + ". Check sportsbook coverage before requesting another refresh.")
    fresh = current_quotes(store, cutoff, hours=args.odds_max_age_minutes / 60)
    older = [game.key for game in edit if not fresh.get(game.key)]
    if older:
        warnings.append("Using eligible pregame prices older than the refresh target for " + ", ".join(older))
    for warning in warnings:
        print(f"Warning: {warning}", flush=True)

    history = list(historical_views(store, week, cutoff))
    version = code_version()
    identity = run_identity(store, args, view, history, pending, quotes, version, cutoff)
    record = saved_decisions(store, week, identity)
    if record is None:
        print(f"Optimization: running ({args.objective})", flush=True)
        overall, games = evaluate_slate(store, view, pending, edit, history, quotes, cutoff,
                                        args.objective, args.simulations, args.seed, "live",
                                        args.search, args.optimization_simulations, args.opponent_model,
                                        optimization_mode=args.optimization_mode, candidates=args.candidates,
                                        validation_simulations=args.validation_simulations)
        if any(utc(game["closes"]) <= utc() for game in games.values()):
            raise DataError("A game locked during evaluation. Refresh Group Picks and rerun update.")
        overall["update"] = {
            "id": uuid4().hex,
            "input_id": identity,
            "code": version,
            "odds_snapshot_ids": {game.key: sorted({sid for _, sid in quotes[game.key]}) for game in pending},
        }
        overall["data_notes"].extend(warnings)
        run_id = store.save_run(week, cutoff, args.objective, overall, games)
        print(f"Optimization: saved run {run_id}", flush=True)
    else:
        run_id, overall, games = record
        if any(utc(game["closes"]) <= utc() for game in games.values()):
            raise DataError("A game locked before report publication. Refresh Group Picks and rerun update.")
        print(f"Optimization: reused run {run_id}", flush=True)
    if fallback := overall.get("optimization", {}).get("fallback"):
        print(f"Automatic search used coordinate because {fallback}.")
    for warning in decision_warnings(overall, games):
        print(f"Warning: {warning}", file=sys.stderr)
    path = publish_report(args.report_dir, run_id, overall, games)
    print(f"Report: {path}")
    strategies_ok = track_strategies(store, week, args.report_dir, cutoff, make_picks=True)
    opponents_ok = track_opponents(store, week, args.report_dir, cutoff, games,
                    threshold=args.relevance_threshold, seed=args.seed, result=result)
    if result is not None:
        result.update(tracking=False not in (strategies_ok, opponents_ok), view=view, pending=pending, cutoff=cutoff, games=games, run_id=run_id, overall=overall)
    return 0


def update(store, args):
    database = store.path.resolve()
    try:
        with update_lock(database):
            return run_update(store, args, database)
    except (OSError, sqlite3.Error, DataError) as exc:
        raise DataError(f"Update incomplete. {exc}") from None
