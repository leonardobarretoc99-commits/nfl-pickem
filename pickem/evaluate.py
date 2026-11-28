"""Out-of-time NFL calibration and explicitly retrospective pool diagnostics."""
from collections import defaultdict
from dataclasses import replace
from math import comb
import json

import numpy as np

from .decision import baselines
from .opponents import logit, sigmoid, train
from .probability import Quote, at_yahoo, fit_from_store, indicative_quote
from .providers import decimal_price
from .simulate import optimize, simulate
from .state import historical_views, make_week


def losses(predictions, targets):
    probabilities = np.asarray(predictions)
    labels = np.asarray(targets, dtype=int)
    correct = probabilities[np.arange(len(labels)), labels]
    brier = ((probabilities - np.eye(probabilities.shape[1])[labels]) ** 2).sum(axis=1)
    return np.column_stack((-np.log(np.clip(correct, 1e-10, 1)), brier))


def block_bootstrap(differences, blocks, seed=9345, draws=2000):
    if len(blocks) < 2:
        return None
    d = np.asarray([np.sum(differences[i], axis=0) for i in blocks])
    sizes = np.array([len(i) for i in blocks])
    rng = np.random.default_rng(seed)
    sampled = rng.integers(len(blocks), size=(draws, len(blocks)))
    results = d[sampled].sum(axis=1) / sizes[sampled].sum(axis=1)[:, None]
    return np.quantile(results, (0.025, 0.975), axis=0).T.tolist()


def market_test(store):
    snapshot = store.latest("schedule")
    if not snapshot:
        return []
    trials = defaultdict(list)
    for year in range(2023, min(2026, store.league.season)):
        model = fit_from_store(store, snapshot, year)
        data = store.query("""
            SELECT g.week, s.home_score-s.away_score AS margin, s.home_threshold AS line,
                s.home_ats_price, s.away_ats_price
            FROM schedule s JOIN games g USING(game_key)
            WHERE s.snapshot_id=? AND g.season=? AND s.game_type='REG'
              AND s.home_score IS NOT NULL AND s.home_threshold IS NOT NULL
              AND s.home_ats_price IS NOT NULL AND s.away_ats_price IS NOT NULL
        """, (snapshot["id"], year))
        for row in data:
            h, a = decimal_price(row["home_ats_price"]), decimal_price(row["away_ats_price"])
            if h is None or a is None:
                continue
            q = Quote(row["line"], h, a, "source", "spreads")
            fair = Quote(row["line"], 2, 2, "balanced", "spreads")
            for shift in (-1, 0, 1):
                target = q.threshold + shift
                y = 0 if row["margin"] > target else 1 if row["margin"] < target else 2
                models = (model.probabilities(q, target), model.probabilities(q, target, plain=True),
                          model.probabilities(fair, target))
                trials[shift].append(((year, row["week"]), target, y, models))
    report = []
    for shift in sorted(trials):
        for subgroup, flags in (("all", lambda z: True), ("key numbers 3 or 7", lambda z: abs(z) in (3, 7))):
            examples = [example for example in trials[shift] if flags(example[1])]
            if not examples:
                continue
            blocks = defaultdict(list)
            for i, (week, _, _, _) in enumerate(examples):
                blocks[week].append(i)
            target = [r[2] for r in examples]
            predictions = np.asarray([r[3] for r in examples])
            errors = [losses(predictions[:, j], target) for j in range(3)]
            report.append({
                "target_shift": shift, "subset": subgroup, "n": len(examples),
                "blocks": len(blocks), "actual_push": target.count(2) / len(target),
                "discrete_push": float(predictions[:, 0, 2].mean()),
                "normal_push": float(predictions[:, 1, 2].mean()),
                "scores": [e.mean(axis=0).tolist() for e in errors],
                "discrete_minus_normal_95": block_bootstrap(errors[0] - errors[1], list(blocks.values())),
            })
    return report


def field_count_pmf(probabilities, shock_sd):
    """Integrate the Gaussian common game effect over the exact count distribution."""
    nodes, weights = np.polynomial.hermite.hermgauss(15) if shock_sd else ([0], [np.sqrt(np.pi)])
    probabilities = np.asarray(probabilities, dtype=float)
    weights = np.array(weights) / np.sqrt(np.pi)
    effects = np.sqrt(2) * np.array(nodes)[:, None] * shock_sd
    linear = logit(probabilities)
    # Preserve each mean so the experiment isolates dependence.
    if shock_sd:
        lo = np.full_like(linear, -1.0)
        hi = np.full_like(linear, 1.0)
        for _ in range(18):
            mid = (lo + hi) / 2
            below = weights @ sigmoid(linear + mid + effects) < probabilities
            lo, hi = np.where(below, mid, lo), np.where(below, hi, mid)
        linear += (lo + hi) / 2
    result = np.zeros(len(probabilities) + 1)
    for weight, p in zip(weights, sigmoid(linear + effects), strict=True):
        conditional = np.array([1.0])
        for value in p:
            conditional = np.convolve(conditional, (1 - value, value))
        result += weight * conditional
    return result


def field_test(store, through):
    pids = sorted(p["pid"] for p in store.query("SELECT pid FROM participants WHERE season=? AND league_id=?",
                                               store.identity) if p["pid"] != store.league.my_pick_set)
    results = []
    if not pids:
        return results
    for week in range(2, through + 1):
        if not store.latest("group", week):
            continue
        before = list(historical_views(store, week))
        if not before:
            continue
        field = train(pids, [(view.week, view.games) for view in before])
        heldout = make_week(store, week)
        examples = [game for game in heldout.games if game.visibility == "revealed"]
        # Compare on identical held-out games for models that require a public percentage.
        paired = [game for game in examples if game.national_fav is not None]
        if not examples:
            continue

        def run(games, with_public):
            models = ["coin", "pooled favorite", "player shrinkage"]
            if with_public:
                models += ["national", "national + player shrinkage"]
            evals, game_counts, observed_counts, submissions, p_submit = [], [], [], [], []
            count_losses = [[], []]
            for game in games:
                keep = np.array([game.cells[pid]["team"] is not None for pid in pids])
                target = np.array([game.cells[pid]["team"] == game.favorite for pid in pids], dtype=int)
                predictions = [np.full(len(pids), 0.5), np.full(len(pids), field.global_favorite), field.favorite]
                if with_public:
                    predictions += [np.full(len(pids), game.national_fav), field.choices(game.national_fav)]
                p = np.vstack(predictions)[:, keep]
                errors = [losses(np.column_stack((1 - c, c)), target[keep]).sum(axis=0) for c in p]
                evals.append(np.array(errors))
                game_counts.append(int(keep.sum()))
                actual = int(target[keep].sum())
                observed_counts.append(float(actual - p[-1].sum()))
                for items, shock in zip(count_losses, (0.0, 0.45), strict=True):
                    estimate = field_count_pmf(p[-1], shock)[actual]
                    items.append(-np.log(max(float(estimate), 1e-10)))
                submissions.extend(keep.tolist())
                p_submit.extend(field.submitted.tolist())
            n = sum(game_counts)
            if not n:
                return None
            by_game = np.array(evals)
            submission = np.array(p_submit)
            missing_metrics = losses(np.column_stack((1 - submission, submission)), np.array(submissions, dtype=int))
            return {
                "models": dict(zip(models, (by_game.sum(axis=0) / n).tolist(), strict=True)),
                "picks": n, "games": len(games), "submission_scores": missing_metrics.mean(axis=0).tolist(),
                "field_count_rmse": float(np.sqrt(np.mean(np.square(observed_counts)))),
                "field_count_model": models[-1],
                "count_log_loss": [float(np.mean(items)) for items in count_losses],
            }

        results.append({"week": week, "train_games": field.games, "all": run(examples, False),
                        "common_public": run(paired, True) if paired else None})
    return results


def counterfactual(store, through):
    schedule = store.latest("schedule")
    if schedule is None:
        return []
    model = fit_from_store(store, schedule, store.league.season)
    reports = []
    prior = []
    league = store.league
    for view in historical_views(store, through + 1):
        if view.week > league.regular_weeks:
            continue
        if any(indicative_quote(g.nfl) is None for g in view.games):
            prior.append((view.week, view.games))
            continue
        pids = sorted(view.people)
        field = train(pids, prior)
        prior.append((view.week, view.games))
        markets = {g.key: at_yahoo(model, g, [], preview=True) for g in view.games}
        open_games = [replace(game, status="upcoming") for game in view.games]
        slate_at_start = replace(view, people={pid: {"points": 0} for pid in pids},
                                 before={pid: 0 for pid in pids})
        strategies = baselines(open_games, markets, field, league.my_pick_set)
        strategies.pop("saved picks")
        if not all(g.national_fav is not None for g in open_games):
            strategies.pop("national majority")
        scenarios = simulate(league, slate_at_start, open_games, markets, field, [], 2500, 3900 + view.week)
        strategies["weekly EV search"], method, _ = optimize(scenarios, "weekly", list(strategies.values()))
        rivals = [r["points"] for pid, r in view.people.items() if pid != league.my_pick_set]
        scoring_games = [g for g in view.games if g.resolved_winner not in (None, "PUSH")]
        first, second = sorted(view.people.values(), key=lambda row: row["yahoo_rank"])[:2]
        first_money, second_money = league.payout(view.week)

        def counterfactual_payout(score):
            better = sum(r > score for r in rivals)
            tied = sum(r == score for r in rivals) + 1
            last = better + tied
            return ((first_money if better < 1 <= last else 0) + (second_money if better < 2 <= last else 0)) / tied

        scores = {}
        for label, mask in strategies.items():
            picks = [g.underdog if mask & (1 << i) else g.favorite for i, g in enumerate(view.games)]
            correct = sum(pick == game.resolved_winner for pick, game in zip(picks, view.games, strict=True))
            scores[label] = [correct, counterfactual_payout(correct)]
        count = len(scoring_games)
        scores["random"] = [count / 2, sum(comb(count, k) / 2**count * counterfactual_payout(k)
                                         for k in range(count + 1))]
        reports.append({"week": view.week, "method": method, "prizes": [[first["pid"], first["name"], first_money],
                        [second["pid"], second["name"], second_money]], "counterfactual": scores})
    return reports


def settled_runs(store):
    """Grade archived live policies against the latest reconciled final Yahoo results."""
    rows = store.query("""
        SELECT * FROM model_runs WHERE season=? AND league_id=? ORDER BY week, decision_at
    """, store.identity)
    done = []
    for row in rows:
        run = json.loads(row["metadata_json"])
        if run.get("mode") != "live":
            continue
        week = row["week"]
        latest = store.latest("group", week)
        if not latest:
            continue
        view = make_week(store, week)
        if view.status != "final" or any(code in ("grade", "score", "rank", "roster", "join")
                                         for code, _ in view.issues):
            continue
        end = {game.key: game for game in view.games}
        saved = {entry["game_key"]: json.loads(entry["report_json"]) for entry in store.query(
            "SELECT * FROM model_games WHERE run_id=?", (row["id"],))}
        initial_group = run["source_ids"]["group"]
        entry = store.league.my_pick_set
        frozen = store.query("SELECT game_key, team FROM picks WHERE snapshot_id=? AND pid=?",
                             (initial_group, entry))
        if set(end) != {p["game_key"] for p in frozen} or not saved.keys() <= end.keys():
            continue
        fixed = sum(p["team"] is not None and p["team"] == end[p["game_key"]].resolved_winner
                    for p in frozen if p["game_key"] not in saved)
        actual = view.people[entry]
        rivals = [p["points"] for pid, p in view.people.items() if pid != entry]
        prizes = store.league.payout(week)

        def rank_and_payout(points):
            first = sum(value > points for value in rivals) + 1
            last = first + sum(value == points for value in rivals)
            potential = [prizes[index - 1] if index <= 2 else 0 for index in range(first, last + 1)]
            return {"points": int(points), "rank_range": [first, last],
                    "tie_mean_payout": sum(potential) / len(potential),
                    "payout_range": [min(potential), max(potential)]}

        counts = defaultdict(int)
        probs, classes = [], []
        for key, choices in saved.items():
            game = end[key]
            true = game.resolved_winner
            counts["selected slate"] += choices["chosen"] == true
            for label, pick in choices["benchmark_picks"].items():
                counts[label] += pick == true
            probs.append(choices["probabilities"])
            classes.append(0 if true == choices["favorite"] else 1 if true == choices["underdog"] else 2)
        summaries = {label: rank_and_payout(fixed + total) for label, total in counts.items()}
        actual_rank = actual["yahoo_rank"]
        done.append({"run_id": row["id"], "decision_at": row["decision_at"], "week": week,
                     "objective": row["objective"], "results_snapshot": latest["id"],
                     "realized_yahoo_points": actual["points"], "realized_yahoo_rank": actual_rank,
                     "official_weekly_payout": prizes[actual_rank - 1] if actual_rank <= 2 else 0,
                     "n_scored": len(saved), "nfl_scores": losses(probs, classes).mean(axis=0).tolist(),
                     "alternative_policies": summaries})
    return done
