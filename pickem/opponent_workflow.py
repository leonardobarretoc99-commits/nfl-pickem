"""Local research, forecast tracking, and report commands."""
from datetime import timedelta
import json
import sys

from .decision import baselines, future_periods, validate_week
from .domain import DataError, utc
from .opponent_evaluation import BASELINES, binary, metrics, research
from .opponent_forecast import CHALLENGER, EXPERIMENTS, build_forecast
from .opponent_impact import compare
from .opponent_ledger import Recording, installed, migrate, record, record_context, settle, settled_examples
from .opponent_relevance import THRESHOLDS, relevance
from .opponent_reports import evaluation_markdown, impact_markdown, rival_markdown
from .opponents import train
from .probability import at_yahoo, current_quotes, fit_from_store
from .simulate import simulate
from .state import historical_views, make_week


def publish_evaluations(directory, label, data):
    from .update import atomic_write

    for target in ("aggregate", "individual"):
        path = directory / f"opponents-{target}-{label}.md"
        atomic_write(path, evaluation_markdown(data, target))
        print(f"Opponent report: {path}")


def prospective_report(store, through, directory, label):
    examples, coverage = settled_examples(store, through)
    names = (*BASELINES, *EXPERIMENTS)
    # The fitted fallback is not an observed national share.
    missing_public = any(ex.public is None for ex, _ in examples)
    if missing_public:
        names = tuple(name for name in names if name != "national")
    data = {"mode": "prospective", "coverage": coverage, "missing_public": missing_public,
            "all_scored": metrics(examples, names, breakouts=True)}
    publish_evaluations(directory, label, data)


def forecast_reliability(store, week):
    summaries = {}
    examples, _ = settled_examples(store, week)
    for ex, block in examples:
        for pid, y in ex.outcome.items():
            if y is not None and CHALLENGER in block[pid]:
                p, actual = summaries.setdefault(pid, ([], []))
                p.append(block[pid][CHALLENGER])
                actual.append(y)
    return {pid: binary(p, y) for pid, (p, y) in summaries.items()}


def forecast_status(coverage, slate_size):
    games = f"{slate_size} editable " + ("game" if slate_size == 1 else "games")
    if coverage.reused == slate_size:
        covered = "the editable game" if slate_size == 1 else f"all {games}"
        return f"Opponent forecasts: no new forecasts needed. Reused eligible forecasts for {covered}."
    return (f"Opponent forecasts for {games}: {coverage.recorded} recorded, "
            f"{coverage.reused} reused, {coverage.retained} older eligible forecasts retained, "
            f"{coverage.missing} without an eligible forecast.")


def track_opponents(store, week, directory, cutoff, games=None, *, threshold=0.05, seed=9345, result=None):
    from .update import atomic_write

    try:
        if not installed(store):
            return
        label = f"week{week:02}-{utc():%Y%m%dT%H%M%S%fZ}"
        # Record pre-lock revisions before doing optional analyses.
        edit = []
        complete = True
        if games:
            view = make_week(store, week, cutoff, available_by=cutoff)
            edit = [game for game in view.games if game.key in games and game.status == "upcoming"]
            coverage = Recording()
            if edit:
                history = list(historical_views(store, week, cutoff, available_by=cutoff))
                field = train(sorted(view.people), [(v.week, v.games) for v in history])
                forecast = build_forecast(store, view, edit, history, games, cutoff, names=EXPERIMENTS, field=field)
                if result is not None:
                    result["pooled"] = forecast
                from .monitoring import annotate
                annotate(forecast, games)
                coverage = record(store, forecast.examples, forecast.blocks, forecast.metadata)
            coverage.missing += len(games) - len(edit)
            complete = not coverage.missing and not coverage.retained
            print(forecast_status(coverage, len(games)))
        settle(store, week, cutoff)
        prospective_report(store, week, directory, label)
        if games and edit:
            pending = [g for g in view.games if g.status in ("locked", "upcoming")]
            prices = dict(games)
            if any(g.status == "locked" for g in pending):
                market = fit_from_store(store, view.schedule, store.league.season)
                for game in pending:
                    if game.status == "locked":
                        at = min(utc(cutoff), utc(game.closes) - timedelta(microseconds=1))
                        quotes = current_quotes(store, at, available_by=at).get(game.key, [])
                        prices[game.key] = at_yahoo(market, game, quotes)
            future = list(future_periods(store, view))
            reference = baselines(edit, prices, field, store.league.my_pick_set)["highest cover"]
            captured = {}
            pilot = simulate(store.league, view, pending, prices, field, future, 6000, seed + 200_000, capture=captured)
            rivals = relevance(store.league, view, field, pilot, captured, reference,
                               tuple(sorted({*THRESHOLDS, threshold})),
                               remaining={"weekly": len(pending),
                                          "season": len(pending) + sum(count for _, count in future)})
            record_context(store, forecast.examples, rivals)
            path = directory / f"opponents-rivals-{label}.md"
            atomic_write(path, rival_markdown(store, view, prices, forecast, rivals, threshold,
                                              forecast_reliability(store, week)))
            print(f"Opponent report: {path}")
        return complete
    except Exception as exc:
        print(f"Opponent tracking incomplete: {exc}", file=sys.stderr)
        return False


def decision_impact(store, week, args):
    from .update import atomic_write

    clock = utc(args.as_of)
    view = make_week(store, week, clock, available_by=clock)
    pending, edit = validate_week(store.league, view, args.objective, args.simulations)
    market = fit_from_store(store, view.schedule, store.league.season)
    prices = {}
    for game in pending:
        at = min(clock, utc(game.closes) - timedelta(microseconds=1))
        quotes = current_quotes(store, at, available_by=at).get(game.key, [])
        prices[game.key] = at_yahoo(market, game, quotes)
    history = list(historical_views(store, week, clock, available_by=clock))
    field = train(sorted(view.people), [(v.week, v.games) for v in history])
    forecast = build_forecast(store, view, edit, history, prices, clock, names=EXPERIMENTS, field=field)
    result = compare(store, view, pending, edit, prices, field, forecast, objective=args.objective,
                     n=args.simulations, search=args.search, optimization_simulations=args.optimization_simulations,
                     seeds=tuple(args.seeds), relevance_threshold=args.relevance_threshold)
    stamp_label = f"week{week:02}-{utc():%Y%m%dT%H%M%S%fZ}"
    destination = args.report_dir / f"opponents-impact-{stamp_label}.md"
    names = {pid: row["name"].replace("|", "&#124;") for pid, row in view.people.items()}
    atomic_write(destination, impact_markdown(result, names))
    print(f"Opponent report: {destination}")
    pilot = result["results"][0]["relevance"]
    destination = args.report_dir / f"opponents-rivals-{stamp_label}.md"
    atomic_write(destination, rival_markdown(store, view, prices, forecast, pilot, args.relevance_threshold,
                                             forecast_reliability(store, week)))
    print(f"Opponent report: {destination}")


def command(store, args):
    from .cli import output
    from .update import update_lock

    action = args.opponent_action
    if action in ("enable", "settle"):
        with update_lock(store.path.resolve()):
            if action == "enable":
                migrate(store)
                print("Opponent forecast ledger enabled")
                return 0
            if not installed(store):
                raise DataError("Enable the opponent ledger before settlement")
            week = store.league.check_week(args.through or store.active_week())
            settle(store, week, utc())
    if action == "impact":
        week = store.league.check_week(args.week)
        decision_impact(store, week, args)
    elif action == "research":
        week = store.league.check_week(args.through or store.active_week())
        data = research(store, week, args.mode)
        if args.json or args.output:
            output(json.dumps(data, indent=2), args.output)
        else:
            publish_evaluations(args.report_dir, f"{args.mode}-through{week:02}-{utc():%Y%m%dT%H%M%S%fZ}", data)
    else:
        week = store.league.check_week(args.through or store.active_week())
        prospective_report(store, week, args.report_dir, f"through{week:02}-{utc():%Y%m%dT%H%M%S%fZ}")
    return 0
