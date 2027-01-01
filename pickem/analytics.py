"""Report contract v1. Compute from the decision evaluation and immutable forecast evidence."""
from dataclasses import asdict
import json

import numpy as np

from . import opponent_ledger, strategy_report, strategy_store
from .decision import as_mask, baselines, future_periods
from .domain import DataError, stamp
from .journal import digest
from .opponent_evaluation import binary
from .opponent_features import history_at, deadlines, visible_result
from .opponent_forecast import MODEL_IDS, build_forecast, model_digest, training_examples
from .opponent_relevance import relevance
from .opponents import train
from .probability import at_yahoo, fit_from_store
from .simulate import simulate
from .state import historical_views
from .strategy import implementation_version, source_ids
from .update import decision_quotes


def outlook(scenarios, mask):
    hits = scenarios.hits(mask)
    summary = scenarios.summarize(hits)
    summary["combined_ev"] = summary["weekly_ev"] + summary["season_ev"]
    for scope in ("season", "weekly"):
        summary[scope + "_any"] = float((scenarios.values(hits, scope) > 0).mean())
    return summary


def position(league, view):
    own = league.my_pick_set
    scores = {pid: view.before[pid] + p["points"] for pid, p in view.people.items()}
    points = scores[own]
    return dict(
        rank=1 + sum(s > points for s in scores.values()),
        points=points,
        gap=points - max(scores.values()),
        weekly_rank=view.people[own]["yahoo_rank"],
        weekly_points=view.people[own]["points"],
        entries=len(scores),
        remaining=sum(g.status in ("locked", "upcoming") for g in view.games),
        official=view.cumulative[own]["yahoo_rank"],
        official_points=view.cumulative[own]["points"],
    )


def rate(hits, n):
    return float(hits / n) if n else None


def rival_rows(league, view, field, records, pilot, capture, reference, threshold):
    info = relevance(league, view, field, pilot, capture, reference, (threshold,))
    own = league.my_pick_set
    hits = pilot.hits(reference)
    result = []
    for i, pid in enumerate(field.pids):
        if pid == own:
            continue
        made, played, fav, cons, cons_n, _, home, home_n, wins, graded, *_ = records.totals[pid]
        row = dict(
            id=str(pid),
            name=view.people[pid]["name"],
            favorite=rate(fav, made),
            consensus=rate(cons, cons_n),
            home=rate(home, home_n),
            submission=rate(made, played),
            ats=rate(wins, graded),
            n=int(made),
            graded=int(graded),
        )
        for scope in ("season", "weekly"):
            scores = capture[scope]
            difference = scores[:, field.pids.index(own)] + hits - scores[:, i]
            points = {
                p: person["points"] + (view.before[p] if scope == "season" else 0)
                for p, person in view.people.items()
            }
            rel = info.get(scope, {}).get("probabilities", {}).get(pid, 0.0)
            row[scope] = dict(
                rank=1 + sum(v > points[pid] for v in points.values()),
                points=points[pid],
                gap=points[pid] - points[own],
                relevance=rel,
                show=rel >= threshold or (scope == "season" and points[pid] >= points[own]),
                beat=float((difference > 0).mean()),
                tie=float((difference == 0).mean()),
            )
        result.append(row)
    return result


def evaluate(league, view, pending, prices, field, records, future, choices, args, selections=None):
    """Replay the independent evaluation stream exactly, including locked game outcomes."""
    edit = [g for g in pending if g.status == "upcoming"]
    mask = as_mask(choices[g.key]["chosen"] == g.underdog for g in edit)
    capture={}
    scenarios = simulate(
        league,
        view,
        pending,
        prices,
        field,
        future,
        args.simulations,
        args.seed + 1,
        selections=selections, capture=capture,
    )
    summary = outlook(scenarios, mask)
    if edit and choices:
        from .competitive import compare
        args.competition=compare((league,view,pending,prices,field,future),edit,selections,args,mask,scenarios,capture)
    if hasattr(args, "tie_config"):
        from .tiebreak import exposure
        try:
            args.tie_context = exposure(league, view.week, field.pids.index(league.my_pick_set),
                                        capture, scenarios.hits(mask), args.objective, args)
        except Exception as exc:
            args.tie_warning = f"Competitive conditioning unavailable ({type(exc).__name__})"
    del scenarios,capture
    pilot_capture = {}
    pilot = simulate(
        league, view, pending, prices, field, future, 6000, args.seed + 200_000, capture=pilot_capture
    )
    reference = baselines(edit, prices, field, league.my_pick_set)["highest cover"]
    rivals = rival_rows(
        league, view, field, records, pilot, pilot_capture, reference, args.relevance_threshold
    )
    return summary, rivals


def strategies(store, week, cutoff):
    groups = []
    for cohort in strategy_store.cohorts(store):
        if cohort["first_week"] > week or not cohort["started_at"]:
            continue
        rows, _, _, bands, warnings = strategy_report.performance(store, cohort, week, cutoff)
        groups.append(
            dict(
                id=cohort["id"],
                start=cohort["first_week"],
                opening=cohort["opening_points"],
                version=cohort["code_version"],
                rows=rows,
                warnings=warnings,
                cover=[tuple(x) for band in bands.values() for x in band],
            )
        )
    return groups


def quality(store, week, cohorts):
    records, coverage = opponent_ledger.settled_examples(store, week)
    models = {}
    for name in MODEL_IDS:
        p, y, actual, predicted = [], [], [], []
        for ex, block in records:
            if not block or any(name not in row for row in block.values()):
                continue
            known = [pid for pid, pick in ex.outcome.items() if pick is not None and pid in block]
            if not known:
                continue
            p.extend(block[pid][name] for pid in known)
            y.extend(ex.outcome[pid] for pid in known)
            actual.append(sum(ex.outcome[pid] for pid in known) / len(known))
            predicted.append(
                np.average(
                    [row[name] for row in block.values()],
                    weights=[row["submission"] for row in block.values()],
                )
            )
        models[name] = dict(
            binary(p, y),
            predicted=float(np.mean(predicted)) if predicted else None,
            actual=float(np.mean(actual)) if actual else None,
        )
    # Each cohort already deduplicates shared game predictions. Never pool overlapping cohorts.
    cover = {
        str(group["id"]): binary(*zip(*group["cover"])) if group["cover"] else {"n": 0} for group in cohorts
    }
    return dict(coverage=coverage, weeks=len({ex.week for ex, _ in records}), models=models, cover=cover)


def game_row(league, game, choice, predictions, evidence=None):
    own = league.my_pick_set
    opponents = [pid for pid in game.cells if pid != own]
    revealed = visible_result(game, opponents)
    cells = {}
    for pid in opponents:
        cell = game.cells[pid]
        state = (
            ("actual" if cell["team"] else "no entry")
            if revealed is not None
            else ("hidden" if cell["cell_state"] == "mask" else "unknown")
        )
        cells[str(pid)] = dict(
            state=state, team=cell["team"] if revealed is not None else None, **predictions.get(str(pid), {})
        )
    return dict(
        key=game.key,
        favorite=game.favorite,
        dog=game.underdog,
        spread=game.spread,
        status=game.status,
        kickoff=game.kickoff,
        lock=game.closes,
        winner=game.resolved_winner,
        saved=game.cells[own]["team"],
        saved_state=game.pick_state(own, own),
        chosen=choice.get("chosen"),
        delta=choice.get("delta"),
        cells=cells,
        forecast=evidence,
    )


def archived_games(store, view, choices):
    locks = deadlines(store, view)
    rows = []
    for game in view.games:
        key = game.key
        deadline = locks.get(key)
        if deadline:
            deadline = min(deadline, opponent_ledger.prior_deadline(store, key) or deadline)
        record = opponent_ledger.latest(store, key, deadline) if deadline else None
        block, evidence = {}, None
        if record:
            data = json.loads(record["payload"])
            if (data["favorite"], data["underdog"]) == (game.favorite, game.underdog):
                block = data["predictions"]
                evidence = dict(
                    id=record["id"],
                    cutoff=record["cutoff"],
                    recorded=record["recorded_at"],
                    spread=data["spread"],
                    model=data["models"].get("code"),
                )
        row = game_row(store.league, game, choices.get(key, {}), block, evidence)
        if deadline:
            row["lock"] = deadline
        rows.append(row)
    return rows


def replay_inputs(view, pending, prices, field, pooled=None):
    """Freeze simulator inputs, excluding draws, timestamps of retries and raw captures."""
    from .opponent_forecast import CHALLENGER
    return dict(
        people=[(pid, view.people[pid]["name"], view.people[pid]["points"], view.before[pid])
                for pid in field.pids],
        field={k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in asdict(field).items()},
        games={g.key: dict(national=g.national_fav, **{
            k: prices[g.key][k] for k in ("probabilities", "home", "market_home_threshold")
        }) for g in pending},
        pooled={k: v.tolist() for k, v in pooled.selections(CHALLENGER, field).items()} if pooled else {},
        metadata={k: pooled.metadata.get(k) for k in ("code", "fallback", "training_sources",
                                                       "training_odds_sources")} if pooled else {},
    )


def build(store, args, *, view, pending, cutoff, games, run_id, overall, pooled=None):
    league = store.league
    week = view.week
    history = list(historical_views(store, week, cutoff, available_by=cutoff))
    field = train(sorted(view.people), [(w.week, w.games) for w in history])
    prices = dict(games)
    locked = [g for g in pending if g.status == "locked"]
    if locked:
        quotes = decision_quotes(store, locked, cutoff, args)
        if any(quotes.values()):
            margin = fit_from_store(store, view.schedule, league.season)
            for game in locked:
                if quotes[game.key]:
                    prices[game.key] = at_yahoo(margin, game, quotes[game.key])
    future = list(future_periods(store, view))
    choices = overall.get("opponent_model", {})
    assumptions = dict(
        model=args.opponent_model,
        engine=implementation_version(),
        opponent=model_digest(),
        objective=args.objective,
        draws=args.simulations,
        seed=args.seed,
        pilot_draws=6000,
        threshold=args.relevance_threshold,
        ties="fractional",
        fallback=choices.get("fallback"),
        search=args.search,
        optimization_draws=args.optimization_simulations,
        optimization_mode=args.optimization_mode,
        candidates=args.candidates,
        validation_draws=args.validation_simulations,
    )
    selections = None
    if args.opponent_model != "legacy" and games:
        edit = [g for g in pending if g.key in games]
        forecast = build_forecast(store, view, edit, history, prices, cutoff, field=field)
        selections = forecast.selections(args.opponent_model, field)
        pooled = forecast
        records = forecast.history
    else:
        records = history_at(store, history, field.pids, training_examples(store, week, stamp(cutoff)))
    metrics, rivals = {}, []
    issues = [code for code, _ in view.issues]
    if len(prices) == len(pending):
        metrics, rivals = evaluate(
            league, view, pending, prices, field, records, future, games, args, selections
        )
        for key, value in overall.get("selected_metrics", {}).items():
            if not np.isclose(metrics[key], value, atol=1e-9, rtol=1e-10):
                raise DataError("Report evaluation disagrees with the saved decision")
    else:
        issues.append("missing frozen pregame prices")
    cohorts = strategies(store, week, cutoff)
    source = source_ids(view)
    odds = {key: p["odds_snapshot_ids"] for key, p in prices.items()}
    snapshots = [source_ids(w) for w in history]
    series = digest([asdict(league), assumptions])
    return dict(
        schema=1, competition=getattr(args,"competition",None) if games else None,
        replay=replay_inputs(view, pending, prices, field, pooled) if metrics else None,
        league=asdict(league),
        week=week,
        cutoff=stamp(cutoff),
        generated=stamp(),
        series=series,
        run_id=run_id,
        decision_at=overall.get("decision_at"),
        assumptions=assumptions,
        optimization=overall.get("optimization"),
        sources=source,
        observed={k: getattr(view, k)["observed_at"] for k in source},
        history_sources=snapshots,
        odds=odds,
        future=future,
        training=choices.get("training_sources", []),
        status=view.status,
        issues=issues,
        position=position(league, view),
        metrics=metrics,
        games=archived_games(store, view, games),
        rivals=rivals,
        cohorts=cohorts,
        quality=quality(store, week, cohorts),
        synthetic=False,
    )
