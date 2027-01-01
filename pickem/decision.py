from collections import Counter
from time import perf_counter

import numpy as np

from .domain import DataError, stamp, utc
from .opponents import train
from .probability import at_yahoo, current_quotes, fit_from_store
from .simulate import PROBABILITIES, exhaustive_limit_reason, optimize, paired, resolve_search, shortlist, simulate
from .state import historical_views, make_week

DEFAULT_OPTIMIZATION_SIMULATIONS = 20_000
DEFAULT_EVALUATION_SIMULATIONS = 100_000
DEFAULT_VALIDATION_SIMULATIONS = 50_000
DEFAULT_CANDIDATES = 10
MAX_OPTIMIZATION_SIMULATIONS = 50_000
MAX_VALIDATION_SIMULATIONS = 100_000
MAX_CANDIDATES = 100
OPTIMIZATION_DEFAULTS = dict(search="auto", optimization_mode="single",
                             optimization_simulations=DEFAULT_OPTIMIZATION_SIMULATIONS,
                             candidates=DEFAULT_CANDIDATES, validation_simulations=DEFAULT_VALIDATION_SIMULATIONS,
                             simulations=DEFAULT_EVALUATION_SIMULATIONS)


class OptimizationError(DataError):
    """Operator-facing error containing only numerical settings and supported choices."""


def optimization_options(args):
    return {name: getattr(args, name, default) for name, default in OPTIMIZATION_DEFAULTS.items()}


def validate_optimization(optimization_mode, search, candidates, validation_simulations, objective=None):
    if optimization_mode not in ("single", "consolidated"):
        raise OptimizationError("Choose single or consolidated optimization mode")
    if search not in ("auto", "exhaustive", "coordinate"):
        raise OptimizationError("Choose auto, exhaustive or coordinate search")
    if type(candidates) is not int or not 1 <= candidates <= MAX_CANDIDATES:
        raise OptimizationError(f"Use 1 to {MAX_CANDIDATES} candidates")
    if type(validation_simulations) is not int or not 1000 <= validation_simulations <= MAX_VALIDATION_SIMULATIONS:
        raise OptimizationError(f"Use 1,000 to {MAX_VALIDATION_SIMULATIONS:,} validation simulations")
    if optimization_mode == "consolidated":
        if objective not in (None, "total") and not objective.startswith("weighted:"):
            raise OptimizationError("Consolidated mode requires the total objective. "
                                    "Use --optimization-mode single for other objectives")
        if search == "coordinate":
            raise OptimizationError("Consolidated mode requires exhaustive search. "
                                    "Use --search auto or --search exhaustive")


def search_plan(width, objective, search, optimization_simulations, optimization_mode, candidates,
                validation_simulations):
    validate_optimization(optimization_mode, search, candidates, validation_simulations, objective)
    try:
        draws = search_simulations(width, objective, search, optimization_simulations)
    except DataError as exc:
        raise OptimizationError(str(exc)) from exc
    method = resolve_search(width, draws, search) if draws else "marginal"
    fallback = None
    if search == "auto" and method == "coordinate":
        fallback = exhaustive_limit_reason(width, draws)
        if optimization_mode == "consolidated":
            raise OptimizationError(f"Consolidated mode requires exhaustive search. {fallback}. "
                                    "Reduce --optimization-simulations or choose --optimization-mode single")
    return draws, method, fallback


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
    if objective.startswith("weighted:"):
        weight=float(objective.split(":")[1])
        if not 0 <= weight <= 1e100 or (weight and not weekly) or not season:
            raise ObjectiveError("Weight requires season prizes and, for positive weights, weekly prizes")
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
        raise OptimizationError("Use 1,000 or more evaluation simulations")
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


def decide(store, week, objective="total", n=DEFAULT_EVALUATION_SIMULATIONS, seed=9345, *, preview=False, as_of=None,
           search="auto", optimization_simulations=None, opponent_model="legacy", optimization_mode="single",
           candidates=DEFAULT_CANDIDATES, validation_simulations=DEFAULT_VALIDATION_SIMULATIONS):
    clock = utc(as_of)
    available = clock if opponent_model != "legacy" else None
    observed = available if available is not None else as_of
    view = make_week(store, week, observed, clock=clock, available_by=available)
    pending, edit = validate_week(store.league, view, objective, n, preview=preview)
    history = list(historical_views(store, week, observed, available_by=available))
    quote_map = current_quotes(store, clock, available_by=available)
    mode = "preview" if preview else "replay" if as_of else "live"
    return evaluate_slate(store, view, pending, edit, history, quote_map, clock, objective, n, seed, mode,
                          search, optimization_simulations, opponent_model, optimization_mode=optimization_mode,
                          candidates=candidates, validation_simulations=validation_simulations)


def select_slate(common, simulator_options, starts, objective, seed, plan, candidates, validation_simulations):
    """Return a fixed selection before generating any final evaluation scenarios."""
    draws, method, _ = plan
    started = perf_counter()
    if method == "marginal":
        winner, label, searched = starts["highest cover"], "exact marginal probabilities", 1
        ranking = [(winner, None)]
    else:
        training = simulate(*common, draws, seed, **simulator_options)
        if candidates is not None:
            ranking, searched = shortlist(training, objective, candidates)
            winner, label = ranking[0][0], "exhaustive"
        else:
            winner, label, searched = optimize(training, objective, starts.values(), search=method)
            ranking = [(winner, float(training.values(training.hits(winner), objective).mean()))]
        del training
    optimization_seconds = perf_counter() - started
    rows = [dict(rank=i, mask=mask, optimization=value, validation=None)
            for i, (mask, value) in enumerate(ranking, 1)]
    selected = rows[0]
    validation_seconds = 0.0
    if candidates is not None:
        started = perf_counter()
        # +1 is the existing holdout stream and +2 is reserved for the random benchmark.
        validation = simulate(*common, validation_simulations, seed + 3, **simulator_options)
        for row in rows:
            row["validation"] = float(validation.values(validation.hits(row["mask"]), objective).mean())
        selected = min(rows, key=lambda row: (-row["validation"], row["mask"]))
        validation_seconds = perf_counter() - started
    return selected["mask"], label, searched, rows, optimization_seconds, validation_seconds


def evaluate_slate(store, view, pending, edit, history, quote_map, clock, objective, n, seed, mode,
                   search="auto", optimization_simulations=None, opponent_model="legacy", forecast=None, *,
                   optimization_mode="single", candidates=DEFAULT_CANDIDATES,
                   validation_simulations=DEFAULT_VALIDATION_SIMULATIONS):
    league = store.league
    week = view.week
    plan = search_plan(len(edit), objective, search, optimization_simulations, optimization_mode,
                       candidates, validation_simulations)
    if seed < 0:
        raise OptimizationError("Use a nonnegative seed")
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
    train_n, effective_search, fallback = plan
    consolidated = optimization_mode == "consolidated"
    common = (league, view, pending, prices, field, future)
    selected, method, searched, rows, optimization_seconds, validation_seconds = select_slate(
        common, simulator_options, baselines_mask, objective, seed, plan,
        candidates if consolidated else None, validation_simulations)
    started = perf_counter()
    evaluate = simulate(*common, n, seed + 1, **simulator_options)
    hits = evaluate.hits(selected)

    def diagnostic(sample, scores):
        values = sample.values(scores, objective)
        return 100 * values if objective in PROBABILITIES else values

    objective_values = diagnostic(evaluate, hits)
    for row in rows:
        mask = row["mask"]
        row["slate"] = [g.underdog if mask & (1 << i) else g.favorite for i, g in enumerate(edit)]
        row["final"] = float(diagnostic(evaluate, evaluate.hits(mask)).mean())
        row["selected"] = mask == selected
    original = rows[0]["mask"]
    comparison = paired(objective_values, diagnostic(evaluate, evaluate.hits(original)))
    changes = [dict(game=g.key, original=rows[0]["slate"][i],
                    selected=g.underdog if selected & (1 << i) else g.favorite)
               for i, g in enumerate(edit) if (original ^ selected) & (1 << i)]
    strategies = {}
    for label, mask in baselines_mask.items():
        alternative = evaluate.hits(mask)
        strategies[label] = {**evaluate.summarize(alternative),
                             "difference": benchmark_comparison(objective_values, diagnostic(evaluate, alternative))}
    rng = np.random.default_rng(seed + 2)
    random_hits = (evaluate.outcomes == rng.integers(0, 2, size=evaluate.outcomes.shape)).sum(axis=1)
    strategies["random"] = {**evaluate.summarize(random_hits),
                            "difference": benchmark_comparison(objective_values, diagnostic(evaluate, random_hits))}
    selected_metrics = evaluate.summarize(hits)
    rank_distributions = evaluate.rank_dist(hits)
    games = {}
    opponents = [pid != league.my_pick_set for pid in field.pids]
    for i, game in enumerate(edit):
        alt = evaluate.hits(selected ^ (1 << i))
        result = paired(objective_values, diagnostic(evaluate, alt))
        is_dog = bool(selected & (1 << i))
        favorite = selections[game.key] if selections is not None else field.choices(game.national_fav)
        crowd = np.average(favorite[opponents], weights=field.submitted[opponents])
        games[game.key] = {
            **prices[game.key], "favorite": game.favorite, "underdog": game.underdog,
            "closes": game.closes, "national_favorite": game.national_fav,
            "estimated_league_favorite": float(crowd),
            "chosen": game.underdog if is_dog else game.favorite,
            "alternative": game.favorite if is_dog else game.underdog,
            "benchmark_picks": {label: game.underdog if mask & (1 << i) else game.favorite
                                for label, mask in baselines_mask.items()},
            "alternative_metrics": evaluate.summarize(alt),
            "delta": result, "negative_increment": result["difference"] < 0,
        }
    evaluation_seconds = perf_counter() - started
    del evaluate
    # Retain the original common random numbers for stress tests while releasing each
    # large scenario table before generating the next one.
    for stress in (-1, 1):
        stressed = simulate(*common, n, seed + 1, stress=stress, **simulator_options)
        own_values = diagnostic(stressed, stressed.hits(selected))
        for i, game in enumerate(edit):
            switch = diagnostic(stressed, stressed.hits(selected ^ (1 << i)))
            games[game.key].setdefault("stress_deltas", []).append(paired(own_values, switch)["difference"])
        del stressed
    for row in games.values():
        row["robust"] = row["delta"]["mc_95"][0] > 0 and min(row["stress_deltas"]) > 0
    overall = {
        "season": league.season, "league_id": league.id, "league_name": league.name,
        "week": week, "decision_at": stamp(clock), "preview": preview, "objective": objective,
        "mode": mode, "opponent_model": model_metadata,
        "source_ids": {kind: getattr(view, kind)["id"] if getattr(view, kind) else None
                       for kind in ("group", "performance", "distribution", "schedule")},
        "observed_at": {kind: getattr(view, kind)["observed_at"] if getattr(view, kind) else None
                        for kind in ("group", "performance", "distribution", "schedule")},
        "seed": seed, "simulations": n, "search_simulations": train_n, "search": method,
        "search_configuration": {"method": search, "optimization_simulations": optimization_simulations,
                                 "optimization_mode": optimization_mode, "candidates": candidates,
                                 "validation_simulations": validation_simulations, "simulations": n},
        "optimization": dict(requested_search=search, effective_search=effective_search, fallback=fallback,
                             requested_mode=optimization_mode, effective_mode=optimization_mode,
                             possible=1 << len(edit), evaluated=searched, retained=len(rows),
                             optimization_draws=train_n, validation_draws=validation_simulations if consolidated else 0,
                             evaluation_draws=n, optimization_seed=seed if train_n else None,
                             validation_seed=seed + 3 if consolidated else None, evaluation_seed=seed + 1,
                             optimization_seconds=optimization_seconds, validation_seconds=validation_seconds,
                             evaluation_seconds=evaluation_seconds, candidates=rows, original_mask=original,
                             selected_mask=selected, selected_rank=next(r["rank"] for r in rows if r["selected"]),
                             changes=changes, comparison=comparison),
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
        "future_periods": future, "selected_metrics": selected_metrics,
        "rank_distributions": rank_distributions, "baselines": strategies,
        "data_notes": [message for _, message in view.issues],
    }
    if objective in PROBABILITIES:
        overall["diagnostic_units"] = "percentage points"
        overall["objective_probability"] = float(objective_values.mean() / 100)
    if objective.startswith("weighted:"):
        overall["diagnostic_units"] = "preference points (weight × weekly EV + season EV)"
    return overall, games
