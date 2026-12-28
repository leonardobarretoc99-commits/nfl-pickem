"""Opt-in prospective tracking against observed opponents."""
from collections import defaultdict
from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from . import strategy_store as ledger
from .decision import baselines, future_periods, search_simulations
from .domain import DataError, stamp, utc
from .opponents import train
from .policy_archive import ARCHIVES, PINNED_FILES, archived_policy
from .probability import at_yahoo, current_quotes, fit_from_store
from .simulate import optimize, simulate
from .state import historical_views, make_week, rows_by_key

POLICIES = ("optimizer", "highest cover", "national majority", "league majority",
            "selective contrarian", "line movement", "random")
# An omitted cohort budget has always meant 6k, including comparisons copied from a parent.
COHORT_DEFAULT_DRAWS = 6_000
CONFLICTS = {"grade", "join", "roster", "score", "rank", "timestamp"}
SOURCES = ("group", "distribution", "performance", "schedule")


def implementation_version():
    digest = sha256()
    for name in (*PINNED_FILES, "providers.py", "policy_archive.py", "opponent_features.py",
                 "opponent_models.py", "opponent_forecast.py"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


def source_ids(view):
    return {kind: snapshot["id"] for kind in SOURCES if (snapshot := getattr(view, kind)) is not None}


def enroll(store, args):
    week = store.league.check_week(args.start_week)
    if not args.confirm_prizes:
        raise DataError("Verify the configured weekly and season prizes, then supply --confirm-prizes")
    search_simulations(0, args.objective, args.search, args.optimization_simulations)
    if args.objective == "weekly" and not any(store.league.payout(week)):
        raise DataError("The starting period has no configured weekly prizes")
    config = {"league": asdict(store.league), "objective": args.objective, "seed": args.seed,
              "search": args.search, "optimization_simulations": args.optimization_simulations}
    policies = POLICIES
    parent_id = getattr(args, "compare_from", None)
    if parent_id is not None:
        parent = next((row for row in ledger.cohorts(store) if row["id"] == parent_id), None)
        if parent is None or not parent["started_at"] or week <= parent["first_week"]:
            raise DataError("Comparison requires a started parent cohort and a later scoring period")
        config = json.loads(parent["config"])
        if config.get("comparison") or config["league"] != json.loads(json.dumps(asdict(store.league))):
            raise DataError("Select an original cohort with matching league rules")
        if config["objective"] == "weekly" and not any(store.league.payout(week)):
            raise DataError("The comparison period has no configured weekly prizes")
        config.update(comparison={"parent": parent_id, "parent_code": parent["code_version"],
                                  "optimizer": "legacy", "opponent challenger": "pooled-history"})
        policies = ("optimizer", "opponent challenger")
    encoded = json.dumps(config, sort_keys=True)
    ledger.migrate(store)
    with store.transaction():
        store.db.execute("""
            INSERT OR IGNORE INTO strategy_cohorts(season, league_id, first_week, enabled_at, config, code_version)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (*store.identity, week, stamp(), encoded, implementation_version()))
        cohort = store.query("""
            SELECT * FROM strategy_cohorts WHERE season=? AND league_id=? AND first_week=?
            AND config=? AND code_version=?
        """, (*store.identity, week, encoded, implementation_version()))[0]
        store.db.executemany("INSERT OR IGNORE INTO strategy_versions(cohort_id, policy) VALUES (?, ?)",
                             [(cohort["id"], policy) for policy in policies])
    return cohort


def point_in_time(store, week, cutoff):
    return make_week(store, week, as_of=cutoff, available_by=cutoff)


def lock_deadlines(store, view, settled=None):
    """Use the paired snapshots in this view, not individual historical kickoff rows."""
    distribution = rows_by_key(store, "distribution", view.distribution)
    deadlines = {}
    group_at = view.group.get("observed_at")
    for game in view.games:
        yahoo = distribution.get(game.key, {}).get("kickoff")
        nfl = (game.nfl or {}).get("kickoff")
        deadlines[game.key] = None
        if not yahoo or not nfl or utc(yahoo) != utc(nfl):
            continue
        lock = stamp(utc(yahoo) - timedelta(minutes=store.league.lock_minutes))
        if game.visibility == "revealed" and group_at and utc(group_at) < utc(lock):
            continue
        prior_lock = (settled or {}).get(game.key, {}).get("reconciled_lock")
        deadlines[game.key] = min(lock, prior_lock or lock)
    return deadlines


def period_ready(view, results):
    return view.status == "final" and not any(code in CONFLICTS for code, _ in view.issues) and all(
        results.get(game.key, {}).get("status") == "confirmed" for game in view.games
    ) and all(
        result["status"] == "confirmed" for result in results.values() if result["week"] == view.week
    )


def activate(store, cohort, view, cutoff):
    if cohort["started_at"]:
        return cohort
    if cohort["code_version"] != implementation_version():
        raise DataError("Implementation changed before enrollment could start. Enroll a new cohort.")
    if view.week != cohort["first_week"]:
        raise DataError(f"Cohort {cohort['id']} needs pre-lock captures for its starting week {cohort['first_week']}")
    now = stamp()
    deadlines = lock_deadlines(store, view)
    if not view.performance or not view.schedule or not view.distribution or not view.games or any(
        game.status != "upcoming" or (deadlines[game.key] or "") <= now for game in view.games
    ) or any(code in CONFLICTS | {"line", "distribution"} for code, _ in view.issues):
        raise DataError("Enrollment requires a reconciled scoring period before its first lock")
    if view.week > 1:
        prior = point_in_time(store, view.week - 1, cutoff)
        if prior.status != "final" or any(code in CONFLICTS for code, _ in prior.issues):
            raise DataError("Enrollment requires a reconciled final capture for the preceding period")
    opening = view.before[store.league.my_pick_set]
    with store.transaction():
        store.db.execute("""
            UPDATE strategy_cohorts SET started_at=?, opening_points=?, opening_snapshot=?
            WHERE id=? AND started_at IS NULL
        """, (stamp(), opening, view.performance["id"], cohort["id"]))
    return store.query("SELECT * FROM strategy_cohorts WHERE id=?", (cohort["id"],))[0]


def settle(store, cohort, through, cutoff):
    """Freeze choices at the lock and append only changed result evidence."""
    if not cohort["started_at"]:
        return
    known = ledger.results(store, cohort)
    policies = ledger.versions(store, cohort)
    own = store.league.my_pick_set
    for week in range(cohort["first_week"], through + 1):
        if not store.latest("group", week, as_of=cutoff, available_by=cutoff):
            continue
        view = point_in_time(store, week, cutoff)
        deadlines = lock_deadlines(store, view, known)
        conflicts = sorted({code for code, _ in view.issues if code in CONFLICTS})
        changes = {}
        with store.transaction():
            for game in view.games:
                lock = deadlines[game.key]
                if lock and utc(lock) > utc(cutoff):
                    continue
                if lock:
                    for policy in policies:
                        ledger.freeze(store, policy["id"], game.key, lock, cutoff)
                complete = lock is not None and game.status in ("graded", "push") and not conflicts
                cell = game.cells[own]
                evidence = {
                    "week": week, "sources": source_ids(view), "lock": lock, "spread": game.spread,
                    "reconciled_lock": lock or known.get(game.key, {}).get("reconciled_lock"),
                    "favorite": game.favorite, "winner": game.resolved_winner if complete else None,
                    "actual": cell["team"] if game.visibility == "revealed" else None,
                    "actual_correct": bool(cell["mark"] == "correct") if complete else None,
                    "status": "confirmed" if complete else "provisional",
                    "conflicts": conflicts if lock else [*conflicts, "unresolved lock"],
                }
                changes[game.key] = evidence
            current_keys = {game.key for game in view.games}
            for key, previous in known.items():
                if previous["week"] == week and key not in current_keys:
                    changes[key] = {**previous, "sources": source_ids(view), "status": "provisional",
                                    "winner": None, "actual_correct": None, "conflicts": ["missing matchup"]}
            store.db.executemany("""
                INSERT INTO strategy_results(cohort_id, game_key, recorded_at, evidence) VALUES (?, ?, ?, ?)
            """, [(cohort["id"], key, stamp(), json.dumps(evidence, sort_keys=True))
                  for key, evidence in changes.items() if known.get(key) != evidence])


def frozen_picks(store, version):
    return {row["game_key"]: row for row in store.query("""
        SELECT f.game_key, f.lock_at AS frozen_lock, p.lock_at, p.team, p.favorite, p.spread, p.forecast,
               b.cutoff, b.recorded_at
        FROM strategy_frozen f LEFT JOIN strategy_picks p ON p.batch_id=f.batch_id AND p.game_key=f.game_key
        LEFT JOIN strategy_batches b ON b.id=f.batch_id WHERE f.version_id=?
    """, (version,))}


def eligible_team(pick, result):
    return pick["team"] if pick is not None and ledger.eligible_pick(pick, result["lock"]) else None


def hypothetical_view(view, own, cohort, settled, picks):
    before, weekly = cohort["opening_points"], 0
    for key, result in settled.items():
        if result["status"] != "confirmed" or result["week"] > view.week:
            continue
        team = eligible_team(picks.get(key), result)
        if team and team == result["winner"]:
            if result["week"] == view.week:
                weekly += 1
            else:
                before += 1
    games = []
    for game in view.games:
        pick = picks.get(game.key)
        result = settled.get(game.key)
        team = eligible_team(pick, result) if result and game.status == "locked" else None
        games.append(replace(game, cells={**game.cells, own: {**game.cells[own], "team": team}}))
    return replace(view, people={**view.people, own: {**view.people[own], "points": weekly}},
                   before={**view.before, own: before}, games=games)


def random_team(seed, season, game, version=""):
    digest = sha256(f"{seed}:{season}:{game.key}:{version}".encode()).digest()
    return sorted((game.favorite, game.underdog))[digest[0] & 1]


def generate(store, cohort, week, cutoff):
    view = point_in_time(store, week, cutoff)
    if not view.schedule or not view.performance or any(code in CONFLICTS | {"line", "distribution"}
                                                        for code, _ in view.issues):
        raise DataError("Prospective decisions require a reconciled slate")
    settled = ledger.results(store, cohort)
    deadlines = lock_deadlines(store, view, settled)
    edit = [game for game in view.games if game.status == "upcoming"
            and (deadlines[game.key] or "") > stamp(cutoff) and game.visibility != "revealed"]
    if not edit:
        return 0, []
    config = json.loads(cohort["config"])
    if config["league"] != json.loads(json.dumps(asdict(store.league))):
        raise DataError("League settings changed since enrollment. Enroll a new cohort for the revised rules.")
    if cohort["code_version"] != implementation_version():
        raise DataError("Strategy implementation changed. Enroll a new cohort for prospective picks.")
    own = store.league.my_pick_set
    history = list(historical_views(store, week, cutoff, available_by=cutoff))
    field = train(sorted(view.people), [(item.week, item.games) for item in history])
    warnings = []
    try:
        market = fit_from_store(store, view.schedule, store.league.season)
    except DataError as exc:
        market = None
        warnings.append(str(exc))
    quote_map = current_quotes(store, cutoff, available_by=cutoff)
    prices = {}
    for game in view.games:
        if game.status == "locked" and deadlines[game.key]:
            prelock = min(utc(cutoff), utc(deadlines[game.key]) - timedelta(microseconds=1))
            quotes = current_quotes(store, prelock, available_by=prelock).get(game.key, [])
        elif game in edit:
            quotes = quote_map.get(game.key, [])
        else:
            continue
        if quotes and market is not None:
            prices[game.key] = at_yahoo(market, game, quotes)
    priced = [game for game in edit if game.key in prices]
    policies = ledger.versions(store, cohort)
    benchmarks = baselines(priced, prices, field, own)
    inputs = {"sources": source_ids(view), "history": [[item.week, source_ids(item)] for item in history],
              "odds": {key: price["odds_snapshot_ids"] for key, price in prices.items()}}
    count = 0
    forecast = None
    for policy in sorted(policies, key=lambda item: item["policy"] == "optimizer"):
        name = policy["policy"]
        priced_mask = benchmarks.get(name)
        candidates = priced if name != "random" else edit
        provenance = inputs
        if name in ("optimizer", "opponent challenger"):
            pending = [game for game in view.games if game.status in ("locked", "upcoming")]
            blocked = (any(game.status in ("awaiting_yahoo", "awaiting_reveal", "unknown") for game in view.games)
                       or any(game.key not in prices for game in pending)
                       or any(result["status"] != "confirmed" for result in settled.values()
                              if result["week"] < week))
            blocked |= any(
                not store.latest("group", period, as_of=cutoff, available_by=cutoff)
                or not period_ready(point_in_time(store, period, cutoff), settled)
                for period in range(cohort["first_week"], week)
            )
            if blocked:
                warnings.append("Optimizer skipped because of unresolved prior results, lock state, or pre-lock odds")
                continue
            counterfactual = hypothetical_view(view, own, cohort, settled, frozen_picks(store, policy["id"]))
            pending = [game for game in counterfactual.games if game.status in ("locked", "upcoming")]
            if config["objective"] == "weekly" and not any(store.league.payout(week)):
                warnings.append("Optimizer skipped because this period has no weekly prize")
                continue
            provenance = {**inputs, "weekly": counterfactual.people[own]["points"],
                          "prior": counterfactual.before[own],
                          "locked": {g.key: g.cells[own]["team"] for g in pending if g.status == "locked"},
                          "result_sources": {key: result["sources"] for key, result in settled.items()}}
            simulation_options = {}
            branch_benchmarks = benchmarks
            if name == "opponent challenger":
                from .opponent_forecast import CHALLENGER, build_forecast
                forecast = forecast or build_forecast(store, view, priced, history, prices, cutoff, field=field)
                forecast_meta = {k: v for k, v in forecast.metadata.items() if k != "cutoff"}
                provenance = {**provenance, "opponent_model": {"name": CHALLENGER, **forecast_meta}}
                selections = forecast.selections(CHALLENGER, field)
                simulation_options["selections"] = selections
                branch_benchmarks = baselines(priced, prices, field, own, selections)
            serialized = json.dumps(provenance, sort_keys=True)
            if all(
                (previous := ledger.latest_pick(store, policy["id"], game.key, deadlines[game.key]))
                and previous["inputs"] == serialized and previous["lock_at"] == deadlines[game.key]
                for game in candidates
            ):
                continue
            if config["objective"] == "accuracy":
                priced_mask = branch_benchmarks["highest cover"]
            else:
                requested = config["optimization_simulations"]
                draws = search_simulations(len(edit), config["objective"], config["search"],
                                           COHORT_DEFAULT_DRAWS if requested is None else requested)
                scenarios = simulate(store.league, counterfactual, pending, prices, field,
                                     list(future_periods(store, view)), draws, config["seed"], **simulation_options)
                starts = [mask for label, mask in branch_benchmarks.items() if label != "saved picks"]
                priced_mask, _, _ = optimize(scenarios, config["objective"], starts, search=config["search"])
        picks = []
        for index, game in enumerate(candidates):
            if name == "random":
                selected = random_team(config["seed"], store.league.season, game, cohort["code_version"])
            else:
                selected = game.underdog if priced_mask & (1 << index) else game.favorite
            probabilities = prices.get(game.key, {}).get("probabilities")
            picks.append((game.key, selected, game.favorite, game.spread, deadlines[game.key], probabilities))
        count += ledger.record_batch(store, policy["id"], week, cutoff, provenance, picks)
    if len(priced) < len(edit):
        warnings.append(f"{len(edit) - len(priced)} editable games lack eligible market prices")
    return count, warnings


def run_tracking(store, through, directory, *, make_picks=False, cutoff=None):
    from .strategy_report import markdown
    from .update import atomic_write

    at = utc(cutoff)
    complete = True
    for cohort in ledger.cohorts(store):
        if through < cohort["first_week"]:
            continue
        warnings = []
        try:
            if json.loads(cohort["config"])["league"] != json.loads(json.dumps(asdict(store.league))):
                raise DataError("League settings differ from enrollment. Use the original configuration to settle this cohort.")
            policy = (archived_policy(cohort["code_version"])
                      if make_picks and cohort["code_version"] in ARCHIVES else None)
            if not cohort["started_at"] and make_picks:
                if policy:
                    cohort = policy.activate(store, cohort, policy.point_in_time(store, through, at), at)
                else:
                    cohort = activate(store, cohort, point_in_time(store, through, at), at)
            if not cohort["started_at"]:
                print(f"Prospective cohort {cohort['id']} is waiting for its pre-lock starting captures")
                continue
            settle(store, cohort, through, at)
            if make_picks:
                try:
                    started = perf_counter()
                    generator = policy.generate if policy else generate
                    recorded, warnings = generator(store, cohort, through, at)
                    print(f"Prospective cohort {cohort['id']} recorded {recorded} new decisions "
                          f"in {perf_counter() - started:.2f}s")
                except ValueError as exc:
                    warnings.append(str(exc))
            report_at = utc()
            path = directory / f"prospective-{cohort['season']}-cohort{cohort['id']}-{report_at:%Y%m%dT%H%M%S%fZ}.md"
            report = markdown(store, cohort, through, at)
            if warnings:
                complete = False
                report += "\n## Tracking warnings\n\n" + "".join(f"- {warning}\n" for warning in warnings)
            atomic_write(path, report)
            print(f"Prospective report: {path}")
            for warning in warnings:
                print(f"Prospective warning: {warning}")
        except ValueError as exc:
            if not make_picks:
                raise
            complete = False
            print(f"Prospective cohort {cohort['id']} paused: {exc}")
    return complete


def strategy_command(store, args):
    from .update import update_lock

    with update_lock(store.path.resolve()):
        if args.strategy_action == "enroll":
            cohort = enroll(store, args)
            print(f"Prospective cohort {cohort['id']} enrolled for week {cohort['first_week']}")
        elif args.strategy_action == "picks":
            cohort = next((row for row in ledger.cohorts(store) if row["id"] == args.cohort), None)
            if cohort is None:
                raise DataError("Unknown cohort for this league")
            week = store.league.check_week(args.week)
            print(json.dumps(ledger.pick_history(store, cohort, week), indent=2))
        else:
            if not ledger.cohorts(store):
                raise DataError("Enroll a prospective strategy cohort first")
            through = store.league.check_week(args.through or store.active_week())
            run_tracking(store, through, args.report_dir)
    return 0
