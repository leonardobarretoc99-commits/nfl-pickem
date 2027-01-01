"""Offline matched slate selection, independent cross-evaluation and marginal effects."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

import numpy as np

from pickem.decision import as_mask, baselines, future_periods, validate_objective, validate_week
from pickem.domain import DataError, utc
from pickem.opponent_features import deadlines, examples_for_view, source_ids
from pickem.opponent_impact import aggregate_shift
from pickem.opponent_relevance import relevance
from pickem.policy_archive import archived_policy
from pickem.probability import current_quotes
from pickem.simulate import PROBABILITIES, optimize, paired, simulate
from pickem.state import make_week
from pickem.strategy import implementation_version
from .forecast import training, predict

SEEDS = (30101, 40103)
SEARCH, EVAL = 6000, 16000
OBJECTIVES = ("total", "weekly", "weekly-first", "weekly-prize", "season", "season-first", "season-prize")
CANDIDATES = ("M1", "M0", "M2", "M5", "Shift")


def require(condition, message):
    if not condition:
        raise DataError(message)


def verify_revision(revision, field, view, prices, models, future):
    version = revision["assumptions"]["engine"]
    if version != implementation_version():
        archived_policy(version)
        root = Path(sys.modules["pickem"].__file__).parent
        with ZipFile(root / "policy_archive" / (version + ".zip")) as z:
            for name in (
                "simulate",
                "opponents",
                "opponent_models",
                "opponent_features",
                "opponent_forecast",
                "state",
            ):
                require(
                    z.read(f"_pickem_frozen/{name}.py") == (root / (name + ".py")).read_bytes(),
                    "Different archived simulator or model",
                )
    replay = revision["replay"]
    require(
        all(np.allclose(value, replay["field"][k], rtol=0, atol=1e-10) for k, value in asdict(field).items()),
        "Field mismatch",
    )
    require(
        all(
            (view.people[pid]["points"], view.before[pid]) == (points, before)
            for pid, _, points, before in replay["people"]
        ),
        "Score mismatch",
    )
    require(revision["future"] == [list(x) for x in future], "Future mismatch")
    for key, price in prices.items():
        frozen = replay["games"][key]
        require(
            price["probabilities"] == frozen["probabilities"]
            and price["national_favorite"] == frozen["national"],
            "Price mismatch",
        )
        require(np.allclose(models["M2"][key], replay["pooled"][key], atol=1e-8, rtol=0), "Pooled mismatch")
        models["M2"][key] = np.array(replay["pooled"][key])


def reconstruct(store, journal, run):
    league = store.league
    own = league.my_pick_set
    t, w = run["decision_at"], run["week"]
    meta = json.loads(run["metadata_json"])
    require(
        not meta["preview"] and meta.get("opponent_model", {}).get("name", "legacy") == "legacy",
        "Requires a live Legacy reference",
    )
    view = make_week(store, w, t, available_by=t)
    require(source_ids(view) == meta["source_ids"], "Source mismatch")
    pending, edit = validate_week(league, view, meta["objective"], meta["simulations"])
    prices = {
        key: json.loads(raw)
        for key, raw in store.query(
            "SELECT game_key,report_json FROM model_games WHERE run_id=?", (run["id"],)
        )
    }
    require(len(pending) == len(edit) == len(prices), "Incomplete game evidence")
    quotes = current_quotes(store, utc(t), available_by=utc(t))
    locks = deadlines(store, view)
    for g in edit:
        v = prices[g.key]
        require(
            locks.get(g.key) == g.closes == v["closes"] and t < g.closes and g.visibility != "revealed",
            "Ineligible lock",
        )
        require(
            g.national_fav is not None
            and g.national_fav == v["national_favorite"]
            and (g.favorite, g.underdog, g.spread) == (v["favorite"], v["underdog"], v["spread"]),
            "Line mismatch",
        )
        ids = set(v["odds_snapshot_ids"])
        require(ids and ids <= {sid for _, sid in quotes[g.key]}, "Price timestamps unavailable")
    history, field, records = training(store, w, t)
    future = list(future_periods(store, view))
    require(
        field.games == meta["historical_opponent_games"]
        and [list(x) for x in future] == meta["future_periods"],
        "History mismatch",
    )
    test = examples_for_view(store, view, field.pids, records, prices, t, edit, locks)
    for ex in test:
        ex.common["hinge"] = max(0.0, ex.common["consensus"])
    pairs, est = predict(history, field, test, own, ("M0", "M1", "M2", "M5"))
    models = {m: {g.key: np.full(len(field.pids), 0.5) for g in edit} for m in est}
    for i, (ex, pid) in enumerate(pairs):
        for m in est:
            models[m][ex.game.key][field.pids.index(pid)] = est[m][i]
    rev = None
    for (raw,) in journal.execute("SELECT data FROM reports WHERE run_id=? ORDER BY id DESC", (run["id"],)):
        d = json.loads(raw)
        if d.get("replay"):
            verify_revision(d, field, view, prices, models, future)
            rev = d["revision"]
            break
    models["Shift"] = aggregate_shift(field, models["M1"], models["M2"], own)
    saved = as_mask([prices[g.key]["chosen"] == g.underdog for g in edit])
    check = simulate(league, view, pending, prices, field, future, meta["simulations"], meta["seed"] + 1)
    verified = check.summarize(check.hits(saved))
    require(
        all(abs(v - meta["selected_metrics"][k]) < 1e-7 for k, v in verified.items()), "Saved MC mismatch"
    )
    return view, edit, field, prices, future, models, saved, rev


def compare(sc, mask, reference, obj):
    a, b = sc.hits(mask), sc.hits(reference)
    scale = 100 if obj in PROBABILITIES else 1
    result = paired(scale * sc.values(a, obj), scale * sc.values(b, obj))
    return [float(scale * sc.values(a, obj).mean()), result["difference"], *result["mc_95"]]


def experiment(profile, store, journal, run):
    start = time.perf_counter()
    view, edit, field, prices, future, models, saved, rev = reconstruct(store, journal, run)
    own = profile.league.my_pick_set
    threshold = profile.settings["relevance"]
    league = profile.league
    width = len(edit)
    objectives = []
    for obj in OBJECTIVES:
        try:
            validate_objective(league, view.week, obj)
            objectives.append(obj)
        except DataError:
            continue

    def sample(m, n, seed, capture=None):
        return simulate(
            league, view, edit, prices, field, future, n, seed, selections=models[m], capture=capture
        )

    starts = {m: baselines(edit, prices, field, own, p) for m, p in models.items()}
    captured = {}
    pilot = sample("M1", 6000, (209000 + 345), captured)
    rel = relevance(league, view, field, pilot, captured, starts["M1"]["highest cover"], (threshold,))
    groups = {k: v["thresholds"][threshold]["relevant"] for k, v in rel.items()}
    rivals = sorted(set().union(*groups.values()))
    search = "exhaustive" if width <= 11 else "coordinate"
    runs = []
    for seed in SEEDS:
        masks = {obj: {} for obj in objectives}
        for m in CANDIDATES:
            sc = sample(m, SEARCH, seed)
            for obj in objectives:
                masks[obj][m] = optimize(sc, obj, starts[m].values(), search=search)[0]
        results = {obj: dict(masks=masks[obj], scores={}, matrix={}, margins={}) for obj in objectives}
        for m in CANDIDATES:
            sc = sample(m, EVAL, seed + 1)
            for obj, chosen in masks.items():
                record = results[obj]
                baseline = chosen["M1"]
                scores = sc.summarize(sc.hits(chosen[m]))
                record["scores"][m] = [
                    scores[k] for k in ("weekly_ev", "season_ev", "total_ev", "weekly_first", "season_first")
                ]
                record["matrix"][m] = {
                    name: compare(sc, mask, baseline, obj) for name, mask in chosen.items()
                }
                for name, mask in chosen.items():
                    if name == "M1":
                        continue
                    for i, g in enumerate(edit):
                        bit = 1 << i
                        if (baseline ^ mask) & bit:
                            record["margins"].setdefault(f"{name}.{i}", {})[m] = compare(
                                sc, mask, mask ^ bit, obj
                            )[1:]
        runs.append(results)
    changes = {}
    for i, g in enumerate(edit):
        key = g.key
        weights = field.submitted.copy()
        weights[field.pids.index(own)] = 0
        for m in CANDIDATES[1:]:
            delta = models[m][key] - models["M1"][key]
            differences = [(pid, float(delta[field.pids.index(pid)])) for pid in rivals]
            changes[f"{m}.{i}"] = [
                float(np.average(delta, weights=weights)),
                sorted(differences, key=lambda p: -abs(p[1])),
            ]
    scores = [view.before[pid] + view.people[pid]["points"] for pid in field.pids]
    weekly = [view.people[pid]["points"] for pid in field.pids]
    return dict(
        run=run["id"],
        rev=rev,
        week=view.week,
        at=run["decision_at"],
        groups=groups,
        games=[[g.key, g.favorite, g.underdog] for g in edit],
        saved=saved,
        search=search,
        gaps=[max(x) - x[field.pids.index(own)] for x in (weekly, scores)],
        changes=changes,
        runs=runs,
        seconds=time.perf_counter() - start,
    )


def situations(store):
    records = store.query(
        """SELECT r.*,count(g.game_key) width FROM model_runs r JOIN model_games g
        ON r.id=g.run_id WHERE r.season=? AND league_id=? GROUP BY r.id ORDER BY r.id""",
        store.identity,
    )
    # Latest observation per distinct decision width in each week.
    latest = {(r["week"], r["width"]): r for r in records}
    return sorted(latest.values(), key=lambda r: r["id"])


def confirm(profile, store, journal, run):
    """Larger-budget total-EV comparison against the actual saved slate and matched Legacy."""
    start = time.perf_counter()
    view, edit, field, prices, future, models, saved, rev = reconstruct(store, journal, run)
    league = profile.league
    results = []
    for seed in ((9000 + 345), (59000 + 345)):
        masks = {"Saved": saved}
        for m in ("M1", "M2", "M5", "Shift"):
            starts = baselines(edit, prices, field, league.my_pick_set, models[m])
            sc = simulate(league, view, edit, prices, field, future, 20000, seed, selections=models[m])
            masks[m] = optimize(sc, "total", starts.values(), search="coordinate")[0]
        comparisons = {}
        for m in ("M1", "M2", "M5", "Shift"):
            sc = simulate(
                league, view, edit, prices, field, future, 50000, seed + 100001, selections=models[m]
            )
            comparisons[m] = {name: compare(sc, mask, masks["M1"], "total") for name, mask in masks.items()}
            for k in ("M5", "Shift"):
                comparisons[m][k + " vs M2"] = compare(sc, masks[k], masks["M2"], "total")
        results.append(dict(seed=seed, masks=masks, comparisons=comparisons))
    return dict(run=run["id"], seconds=time.perf_counter() - start, results=results)
