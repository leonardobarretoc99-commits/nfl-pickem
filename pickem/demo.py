"""Deterministic, fictional leagues. No user files, browser, live providers or mail transport."""
from dataclasses import asdict, replace
from datetime import timedelta
from types import SimpleNamespace

import numpy as np

from . import analytics, dashboard, notifications
from .domain import League, game_key, stamp, utc
from .journal import encode
from .opponent_evaluation import binary
from .opponent_features import History
from .opponents import train
from .simulate import simulate, optimize
from .state import Match, WeekView
from .update import atomic_write

CLUBS = (
    "Northstar",
    "Blue Harbor",
    "Copper City",
    "Altimeter",
    "Icehouse",
    "Night Shift",
    "West End",
    "Red Cedar",
    "Orchard",
    "Pacific",
    "Avalanche",
    "Daybreak",
    "Granite",
    "Sundown",
)
SLATE = [
    ("DET", "CHI", 4.5, 0.63),
    ("BAL", "CLE", 6, 0.73),
    ("SEA", "ARI", 3, 0.45),
    ("BUF", "MIA", 3.5, 0.70),
    ("KC", "DEN", 4, 0.81),
    ("PHI", "DAL", 7, 0.56),
    ("GB", "MIN", 2.5, 0.33),
    ("ATL", "WAS", 2, 0.43),
    ("CIN", "PIT", 3.5, 0.49),
    ("LAR", "SF", 1.5, 0.29),
    ("HOU", "TEN", 6.5, 0.68),
    ("LAC", "LV", 3, 0.59),
]


def cohorts(rng):
    policies = ["Optimizer", "Opponent challenger", "Highest cover", "National majority", "Random", "actual"]
    rows = []
    for i, name in enumerate(policies):
        points = 47
        for week in range(7, 13):
            graded = 1 if week == 12 else 14
            n = int(rng.binomial(graded, [0.58, 0.56, 0.54, 0.53, 0.50, 0.55][i]))
            points += n
            award = (90, 180) if n >= 10 else (0, 0)
            rows.append(
                dict(
                    policy=name,
                    week=week,
                    points=n,
                    incorrect=graded - n,
                    missing=0,
                    total=points,
                    total_rank=None,
                    weekly_prize=award if week < 12 else None,
                    season_prize=None,
                    archived=12 if name != "actual" else None,
                    slate_size=12,
                )
            )
    return [
        dict(
            id=1,
            start=7,
            opening=47,
            version="synthetic-v1",
            rows=rows,
            warnings=["Illustrative policy outcomes · week 12 still open"],
        )
    ]


def sample(league):
    rng = np.random.default_rng(league.id)
    cutoff = utc("2026-11-29T16:00Z")
    pids = [league.my_pick_set + i for i in range(league.participants)]
    own = pids[0]
    before = dict(zip(pids, [91, 94, 93, 92, 91, 90, 89, 88, 88, 87, 86, 84, 83, 81]))
    records, prior, games, prices = History(), [], [], {}
    for i, (fav, dog, line, share) in enumerate(SLATE):
        when = cutoff + timedelta(hours=(-70 if i == 0 else -1 if i == 1 else 2 + 3 * (i // 5)))
        status = "graded" if i == 0 else "locked" if i == 1 else "upcoming"
        key = game_key(league.season, 12, fav, dog)
        cells = {
            pid: dict(
                team=(fav if j % 3 == 0 else dog) if i < 2 or j == 0 else None,
                cell_state="visible" if i < 2 or j == 0 else "mask",
                mark="correct" if i == 0 and j % 3 == 0 else None,
            )
            for j, pid in enumerate(pids)
        }
        g = Match(
            key,
            fav,
            dog,
            line,
            "revealed" if i < 2 else "masked",
            status,
            fav if i == 0 else None,
            fav if i == 0 else None,
            stamp(when),
            stamp(when - timedelta(minutes=5)),
            share,
            {"home": fav},
            cells,
        )
        games.append(g)
        push = 0.055 if int(line) == line else 0.0
        p = float(rng.uniform(0.43, 0.57)) - push / 2
        prices[key] = dict(probabilities=[p, 1 - p - push, push], home=fav, market_home_threshold=line)
    for week in range(1, 12):
        history = []
        for game in games:
            winner = rng.choice([game.favorite, game.underdog])
            cells = {}
            for j, pid in enumerate(pids):
                side = (
                    game.favorite
                    if rng.random() < game.national_fav + 0.08 * ((j % 5) - 2)
                    else game.underdog
                )
                cells[pid] = dict(
                    team=side, cell_state="visible", mark="correct" if side == winner else "incorrect"
                )
            past = replace(game, cells=cells, status="graded", visibility="revealed", resolved_winner=winner)
            records.add(past, pids, game.national_fav, game.favorite)
            history.append(past)
        prior.append((week, history))
    field = train(pids, prior)
    people = {
        pid: dict(
            name=CLUBS[j], points=int(j % 3 == 0), yahoo_rank=1 if j % 3 == 0 else 1 + (len(pids) + 2) // 3
        )
        for j, pid in enumerate(pids)
    }
    scores = {pid: p["points"] + before[pid] for pid, p in people.items()}
    cumulative = {
        pid: dict(points=x, yahoo_rank=1 + sum(v > x for v in scores.values())) for pid, x in scores.items()
    }
    view = WeekView(12, {}, None, None, None, people, before, cumulative, games, [], "active")
    pending, edit = games[1:], games[2:]
    future = [(w, 14) for w in range(13, 19)] + [(19, 6), (20, 4), (21, 2), (22, 1)]
    args = SimpleNamespace(simulations=6000, seed=271, relevance_threshold=0.05, optimization_simulations=3000)
    search = simulate(league, view, pending, prices, field, future, 3000, args.seed)
    mask, _, _ = optimize(search, "total", [0])
    choices = {g.key: dict(chosen=g.underdog if mask & (1 << i) else g.favorite) for i, g in enumerate(edit)}
    args.tie_config = {12: True}
    args.objective = "total"
    metrics, rivals = analytics.evaluate(
        league, view, pending, prices, field, records, future, choices, args
    )
    from .tiebreak import forecast
    training = [(h, a, 3, 45) for h in range(10, 36) for a in range(10, 36)]
    from .weekly_scores import rank, sample as sample_scores
    from .tiebreak import distribution
    team_scores = {"DET": np.full(args.simulations, 28), "CHI": np.full(args.simulations, 17)}
    score_rng = np.random.default_rng([args.seed, 110])
    for g in pending:
        model = distribution(training, g.spread, 45, .5, g.spread, prices[g.key]["probabilities"])
        pair = sample_scores(model, args.tie_outcomes[g.key], score_rng)
        team_scores[g.favorite], team_scores[g.underdog] = pair.T
    weights = args.tie_weights if args.tie_context["ess"] >= 400 else None
    extremes = dict(draws=args.simulations, **rank(team_scores, weights))
    examples = []
    for g in (edit[0], edit[4]):
        chosen = choices[g.key]["chosen"]
        scores = forecast(training, g.spread, 45, .5, g.spread, prices[g.key]["probabilities"],
                          int(chosen == g.underdog), args.tie_context["shares"].get(g.key),
                          args.tie_context["ess"])
        examples.append(dict(home=g.favorite, away=g.underdog, lock=g.closes, chosen=chosen,
                             yahoo=g.spread, quote=dict(total=45, book="Example", snapshot=1), **scores))
    rows = []
    for g in games:
        prefs = field.choices(g.national_fav)
        block = {
            str(pid): dict(legacy=float(prefs[j]), submission=float(field.submitted[j]))
            for j, pid in enumerate(pids)
        }
        rows.append(analytics.game_row(league, g, choices.get(g.key, {}), block))
    history = []
    for i in range(8):
        earlier = {
            k: min(0.99, max(0.01, v * (0.72 + 0.035 * i + 0.13 * np.sin(i))))
            for k, v in metrics.items()
            if k.endswith(("_any", "_first", "_second"))
        }
        history.append(dict(at=stamp(cutoff - timedelta(days=(8 - i) * 3)), week=9 + i // 2, values=earlier))
    history.append(dict(at=stamp(cutoff), week=12, values=metrics))
    truth = rng.uniform(0.1, 0.9, 88 * (len(pids) - 1))
    y = rng.binomial(1, truth)
    models = {}
    for name, noise in (("legacy", 0.10), ("pooled-history", 0.08)):
        forecasts = np.clip(truth + rng.normal(0, noise, len(y)), 0.01, 0.99)
        models[name] = dict(binary(forecasts, y), predicted=float(forecasts.mean()), actual=float(y.mean()))
    return dict(
        schema=1,
        synthetic=True,
        league=asdict(league),
        week=12,
        cutoff=stamp(cutoff),
        generated=stamp(),
        competition=args.competition,
        tiebreakers=dict(games=examples, context=args.tie_context, teams=extremes),
        assumptions=dict(model="legacy", engine="demo-v1", draws=6000, threshold=0.05, objective="total"),
        status="active",
        issues=["Fictional inputs, histories, policy outcomes and monitoring samples"],
        run_id="demo",
        revision=1,
        sources={"synthetic": 1},
        games=rows,
        rivals=rivals,
        metrics=metrics,
        position=analytics.position(league, view),
        history=history,
        previous=dict(week=12, metrics=earlier),
        observed={
            k: stamp(cutoff - timedelta(minutes=i + 2))
            for i, k in enumerate(("Group", "Distribution", "Performance", "Schedule", "Odds"))
        },
        cohorts=cohorts(rng),
        quality=dict(
            coverage=dict(forecast_games=100, revealed_games=88, scored_games=88),
            weeks=7,
            models=models,
            cover={"1": binary(truth[:88], y[:88])},
        ),
        health=dict(
            started=stamp(cutoff),
            success=stamp(cutoff),
            duration="8.4 s",
            accepted=39,
            rejected=1,
            checks="Passed",
            missing="None",
            tracking="Synthetic",
            quota=412,
            odds="11/11",
            publication="Local demo",
            mail="Preview only",
        ),
    )


def demo(directory):
    for slug, league in (
        (
            "coast",
            League(
                2026, 101, "Coastal Conference", 110, 14, 18, (6, 4, 2, 1), 5, (180, 90), (1250, 625, 250)
            ),
        ),
        ("summit", League(2026, 202, "Summit League", 270, 7, 18, (6, 4, 2, 1), 5, (0, 0), (750, 0))),
    ):
        data = sample(league)
        root = directory / slug
        atomic_write(root / "synthetic.json", encode(data), replace=True)
        print(dashboard.publish(data, root))
        alert = notifications.Alert("outlook", "demo", "Your league outlook", notifications.summary(data))
        notifications.preview(data, alert, root)
        notifications.preview(data, notifications.analytical("demo"), root)
