from collections import Counter
from time import perf_counter

import numpy as np

from .domain import DataError, stamp, utc
from .opponents import train
from .probability import at_yahoo, current_quotes, fit_from_store
from .simulate import PROBABILITIES, optimize, paired, resolve_search, simulate
from .state import historical_views, make_week

DEFAULT_OPTIMIZATION_SIMULATIONS = 6000
MAX_OPTIMIZATION_SIMULATIONS = 50_000


def benchmark_comparison(selected, benchmark):
    comparison = paired(selected, benchmark)
    difference = comparison["difference"]
    low, high = comparison["mc_95"]
    classification = (
        "benchmark ahead, interval excludes zero" if high < 0 else
        "benchmark ahead, inconclusive" if difference < 0 else
        "selected ahead" if difference > 0 else "tied"
    )
    return {
        **comparison,
        "selected_value": float(selected.mean()),
        "benchmark_value": float(benchmark.mean()),
        "absolute_difference": abs(difference),
        "benchmark_ahead": difference < 0,
        "excludes_zero": high < 0 or low > 0,
        "classification": classification,
    }


def future_periods(store, view):
    league = store.league
    counts = Counter(row["week"] for row in store.query("""
        SELECT g.week FROM schedule s JOIN games g USING(game_key)
        WHERE s.snapshot_id=? AND g.season=? AND g.week>?
    """, (view.schedule["id"], league.season, view.week)))
    for week in range(view.week + 1, league.periods + 1):
        count = counts[week]
        if not count and week > league.regular_weeks:
            count = league.playoff_games[week - league.regular_weeks - 1]
        if not count:
            raise DataError(f"Missing regular-season game count for future week {week}; refresh the schedule")
        yield week, count


def as_mask(choices):
    return sum((int(choice) << i) for i, choice in enumerate(choices))


def baselines(games, markets, field, my_pick_set, selections=None):
    correct, national, league, contrarian, line, existing = [], [], [], [], [], []
    opponents = [pid != my_pick_set for pid in field.pids]
    for game in games:
        model = markets[game.key]
        a, b, push = model["probabilities"]
        best = a < b
        public = game.national_fav if game.national_fav is not None else 0.5
        favorite = selections[game.key] if selections is not None else field.choices(game.national_fav)
        crowd = float(np.average(favorite[opponents], weights=field.submitted[opponents]))
        correct.append(best)
        national.append(public < 0.5 if public != 0.5 else best)
        league.append(crowd < 0.5)
        contrarian.append(crowd >= 0.5 if abs(a - b) <= 0.10 * (1 - push) else best)
        moved = model["market_home_threshold"] - (game.home_threshold or 0)
        if game.favorite != model["home"]:
            moved = -moved
        line.append(moved < 0 if moved else best)
        chosen = game.cells[my_pick_set]["team"]
        existing.append(chosen == game.underdog if chosen else best)
    return {"highest cover": as_mask(correct), "national majority": as_mask(national),
            "league majority": as_mask(league), "selective contrarian": as_mask(contrarian),
            "line movement": as_mask(line), "saved picks": as_mask(existing)}


class ObjectiveError(DataError):
    """Safe configuration error for the profile runner to display."""


def validate_objective(league, week, objective):
    weekly = any(league.payout(week))
    season = any(league.final)
    if objective in ("weekly", "weekly-prize") and not weekly:
        raise ObjectiveError(f"Objective {objective} is unavailable because week {week} has no weekly payout")
    if objective in ("season", "season-prize") and not season:
        raise ObjectiveError(f"Objective {objective} requires a positive season prize")
    if objective == "total" and not (weekly or season):
        raise ObjectiveError(f"Objective total requires a weekly or season prize applicable in week {week}")


def validate_week(league, view, objective, n, *, preview=False, require_editable=True):
    fatal = {"roster", "join", "grade", "score", "rank", "timestamp"}
    problems = [message for code, message in view.issues if code in fatal]
    if problems:
        raise DataError("; ".join(problems))
    if not view.performance or not view.schedule:
        raise DataError("Import Weekly Performance and nflverse schedule before making a decision")
    if not preview and (not view.group["observed_at"] or not view.performance["observed_at"]):
        raise DataError("Current Yahoo files need known capture times. Save fresh copies or use --preview.")
    if not preview and any(code == "line" for code, _ in view.issues):
        raise DataError("Yahoo distribution lines disagree with the pool; refresh the pages after Yahoo sets official lines")
    awaiting = [g.key for g in view.games if g.status in ("awaiting_yahoo", "awaiting_reveal", "unknown")]
    if awaiting:
        raise DataError("Refresh Group Picks or its schedule to resolve: " + ", ".join(awaiting))
    pending = [g for g in view.games if g.status in ("upcoming", "locked")]
    edit = [g for g in pending if g.status == "upcoming"]
    if not edit and require_editable:
        raise DataError("There are no remaining editable games in this week")
    if any(not game.closes for game in edit):
        raise DataError("Kickoff/lock times are needed for all editable games")
    if n < 1000:
        raise DataError("Use 1,000 or more evaluation simulations")
    if edit or require_editable:
        validate_objective(league, view.week, objective)
    return pending, edit


def search_simulations(width, objective, search, requested_n):
    if requested_n is not None and requested_n < 1000:
        raise DataError("Use 1,000 or more optimization simulations")
    if requested_n is not None and requested_n > MAX_OPTIMIZATION_SIMULATIONS:
        raise DataError(f"Use at most {MAX_OPTIMIZATION_SIMULATIONS:,} optimization simulations")
    if objective == "accuracy":
        return 0
    count = requested_n if requested_n is not None else DEFAULT_OPTIMIZATION_SIMULATIONS
    resolve_search(width, count, search)
    return count


def decide(store, week, objective="total", n=16000, seed=9345, *, preview=False, as_of=None,
           search="auto", optimization_simulations=None, opponent_model="legacy"):
    clock = utc(as_of)
    available = clock if opponent_model != "legacy" else None
    observed = available if available is not None else as_of
    view = make_week(store, week, observed, clock=clock, available_by=available)
    pending, edit = validate_week(store.league, view, objective, n, preview=preview)
    history = list(historical_views(store, week, observed, available_by=available))
    quote_map = current_quotes(store, clock, available_by=available)
    mode = "preview" if preview else "replay" if as_of else "live"
    return evaluate_slate(store, view, pending, edit, history, quote_map, clock, objective, n, seed, mode,
                          search, optimization_simulations, opponent_model)


def evaluate_slate(store, view, pending, edit, history, quote_map, clock, objective, n, seed, mode,
                   search="auto", optimization_simulations=None, opponent_model="legacy", forecast=None):
    league = store.league
    week = view.week
    preview = mode == "preview"
    if view.distribution and not view.distribution["observed_at"] and not preview:
        for game in pending:
            game.national_fav = None
    historical = [(prior.week, prior.games) for prior in history]
    field = train(sorted(view.people), historical)
    market = fit_from_store(store, view.schedule, league.season)
    prices = {g.key: at_yahoo(market, g, quote_map.get(g.key, []), preview) for g in pending}
    future = list(future_periods(store, view))
    model_metadata = {"name": opponent_model, "version": "legacy-24/v1", "cutoff": stamp(clock),
                      "training_periods": [prior.week for prior in history], "prior_strength": 24}
    simulator_options = {}
    if opponent_model != "legacy":
        from .opponent_forecast import build_forecast
        forecast = forecast or build_forecast(store, view, edit, history, prices, clock,
                                               names=(opponent_model,), field=field)
        model_metadata.update(forecast.metadata)
        simulator_options["selections"] = forecast.selections(opponent_model, field)
    selections = simulator_options.get("selections")
    baselines_mask = baselines(edit, prices, field, league.my_pick_set, selections)
    train_n = search_simulations(len(edit), objective, search, optimization_simulations)
    started = perf_counter()
    if objective == "accuracy":
        selected, method, searched = baselines_mask["highest cover"], "exact marginal probabilities", 1
    else:
        training = simulate(league, view, pending, prices, field, future, train_n, seed, **simulator_options)
        selected, method, searched = optimize(training, objective, list(baselines_mask.values()), search=search)
        del training
    optimization_seconds = perf_counter() - started
    evaluate = simulate(league, view, pending, prices, field, future, n, seed + 1, **simulator_options)
    hits = evaluate.hits(selected)
    def diagnostic(sample, scores):
        values = sample.values(scores, objective)
        return 100 * values if objective in PROBABILITIES else values

    objective_values = diagnostic(evaluate, hits)
    strategies = {}
    for label, mask in baselines_mask.items():
        alternative = evaluate.hits(mask)
        strategies[label] = {**evaluate.summarize(alternative),
                             "difference": benchmark_comparison(objective_values, diagnostic(evaluate, alternative))}
    rng = np.random.default_rng(seed + 2)
    random_hits = (evaluate.outcomes == rng.integers(0, 2, size=evaluate.outcomes.shape)).sum(axis=1)
    strategies["random"] = {**evaluate.summarize(random_hits),
                            "difference": benchmark_comparison(objective_values, diagnostic(evaluate, random_hits))}
    tests = {}
    for stress in (-1, 1):
        stressed = simulate(league, view, pending, prices, field, future, n, seed + 1, stress=stress, **simulator_options)
        own_values = diagnostic(stressed, stressed.hits(selected))
        tests[stress] = [
            paired(own_values, diagnostic(stressed, stressed.hits(selected ^ (1 << i))))["difference"]
            for i in range(len(edit))
        ]
    games = {}
    opponents = [pid != league.my_pick_set for pid in field.pids]
    for i, game in enumerate(edit):
        alt = evaluate.hits(selected ^ (1 << i))
        result = paired(objective_values, diagnostic(evaluate, alt))
        is_dog = bool(selected & (1 << i))
        favorite = selections[game.key] if selections is not None else field.choices(game.national_fav)
        crowd = np.average(favorite[opponents], weights=field.submitted[opponents])
        stress_range = [tests[-1][i], tests[1][i]]
        games[game.key] = {
            **prices[game.key], "favorite": game.favorite, "underdog": game.underdog,
            "closes": game.closes, "national_favorite": game.national_fav,
            "estimated_league_favorite": float(crowd),
            "chosen": game.underdog if is_dog else game.favorite,
            "alternative": game.favorite if is_dog else game.underdog,
            "benchmark_picks": {label: game.underdog if mask & (1 << i) else game.favorite
                                for label, mask in baselines_mask.items()},
            "alternative_metrics": evaluate.summarize(alt),
            "delta": result, "stress_deltas": stress_range, "negative_increment": result["difference"] < 0,
            "robust": result["mc_95"][0] > 0 and min(stress_range) > 0,
        }
    overall = {
        "season": league.season, "league_id": league.id, "league_name": league.name,
        "week": week, "decision_at": stamp(clock), "preview": preview, "objective": objective,
        "mode": mode, "opponent_model": model_metadata,
        "source_ids": {kind: getattr(view, kind)["id"] if getattr(view, kind) else None
                       for kind in ("group", "performance", "distribution", "schedule")},
        "observed_at": {kind: getattr(view, kind)["observed_at"] if getattr(view, kind) else None
                        for kind in ("group", "performance", "distribution", "schedule")},
        "seed": seed, "simulations": n, "search_simulations": train_n, "search": method,
        "search_configuration": {"method": search, "optimization_simulations": optimization_simulations},
        "possible_combinations": 1 << len(edit), "optimization_seconds": optimization_seconds,
        "candidate_count": searched, "historical_opponent_games": field.games,
        "historical_national_games": field.paired_public_games,
        "weekly_points": view.people[league.my_pick_set]["points"],
        "weekly_yahoo_rank": view.people[league.my_pick_set]["yahoo_rank"],
        "prior_points": view.before[league.my_pick_set],
        "cumulative_points": view.before[league.my_pick_set] + view.people[league.my_pick_set]["points"],
        "cumulative_yahoo_rank": view.cumulative[league.my_pick_set]["yahoo_rank"],
        "game_state_counts": dict(Counter(g.status for g in view.games)),
        "locked_games": [g.key for g in pending if g.status == "locked"],
        "future_periods": future, "selected_metrics": evaluate.summarize(hits),
        "rank_distributions": evaluate.rank_dist(hits), "baselines": strategies,
        "data_notes": [message for _, message in view.issues],
    }
    if objective in PROBABILITIES:
        overall["diagnostic_units"] = "percentage points"
        overall["objective_probability"] = float(objective_values.mean() / 100)
    return overall, games
