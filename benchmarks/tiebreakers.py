"""Offline validation. Read only from a local backup, write aggregates under reports/."""
import csv
import json
from pathlib import Path
import sqlite3
import sys
import time
import tracemalloc
from itertools import combinations

import numpy as np

from pickem.domain import load_league, DataError
from pickem.providers import decimal_price
from pickem.probability import MarginModel, Quote
from pickem.tiebreak import distribution, optimum, forecast, exposure
from pickem.target import restore
from pickem.decision import as_mask
from pickem.simulate import simulate


def errors(pair, actual):
    u, v = np.subtract(pair, actual)
    d = abs(u + v)
    return [d, abs(u), abs(v), d * d, u + v, d == 0, d <= 1, d <= 3, d <= 7, u == v == 0]


def measures(rows):
    if not rows:
        return {}
    values = np.mean(rows, axis=0)
    values[3] **= 0.5
    keys = "total_MAE home_MAE away_MAE RMSE bias exact within1 within3 within7 exact_score".split()
    return dict(n=len(rows), **dict(zip(keys, values.tolist())))


def crps(x, p, actual):
    f = np.cumsum(np.bincount(x, weights=p, minlength=actual + 1))
    return float(np.square(f - (np.arange(len(f)) >= actual)).sum())


def football(raw):
    games = []
    coverage = dict(rows=0, totals_prices=0, spreads_prices=0)
    for r in csv.DictReader(raw.open()):
        year = int(r["season"])
        if not 2010 <= year <= 2025:
            continue
        coverage["rows"] += 1
        try:
            h, a = int(r["home_score"]), int(r["away_score"])
            line, total = float(r["spread_line"]), float(r["total_line"])
        except ValueError:
            continue

        def price(field):
            try:
                return decimal_price(float(r[field]))
            except ValueError:
                return None

        op, un = price("over_odds"), price("under_odds")
        hp, ap = price("home_spread_odds"), price("away_spread_odds")
        coverage["totals_prices"] += int(bool(op and un))
        coverage["spreads_prices"] += int(bool(hp and ap))
        games.append(
            [
                year,
                h,
                a,
                line,
                total,
                un / (op + un) if op and un else 0.5,
                hp if hp and ap else 2,
                ap if hp and ap else 2,
            ]
        )
    coverage["complete"] = len(games)
    x = np.array(games)
    tuning, scores, diagnostics, archetypes = {}, {}, [], []
    for year in range(2021, 2026):
        train = x[x[:, 0] < year, 1:5]
        model = MarginModel(train[:, 0] - train[:, 1], train[:, 2])
        for _, home, away, line, total, over, hp, ap in x[x[:, 0] == year]:
            ats = model.probabilities(Quote(line, hp, ap, "", ""), line)
            actual = int(home), int(away)
            if year <= 2022:
                for bw in [(2.5, 2.5), (3, 5), (5, 3), (5, 5), (8, 8)]:
                    h, a, _, p = distribution(train, line, total, over, line, ats, bw)
                    tuning.setdefault(str(tuple(map(float, bw))), []).append(
                        [crps(z, p, y) for z, y in zip((h + a, h, a), (sum(actual), *actual))]
                    )
                continue
            h, a, strata, p = distribution(train, line, total, over, line, ats)
            b = forecast(train, line, total, over, line, ats, 0, charts=False)["scores"]
            t = sum(b["B1"])
            exact = h + a == t
            if p[exact].sum():
                b["exact_secondary"] = optimum(h[exact], a[exact], p[exact] / p[exact].sum())
            for name, pair in b.items():
                for subset in ("all", "home_cover" if home - away > line else "other"):
                    scores.setdefault(subset + " " + name, []).append(errors(pair, actual))
            diagnostics.append(
                [
                    crps(h + a, p, sum(actual)),
                    crps(h, p, int(home)),
                    crps(a, p, int(away)),
                    p[abs(h + a - t) <= 7].sum(),
                    abs(sum(actual) - t) <= 7,
                    p[exact].sum(),
                    sum(actual) == t,
                    np.max(abs(np.bincount(strata, weights=p, minlength=3) - ats)),
                ]
            )
            if len(archetypes) < 80:
                archetypes.append(experiment(h, a, p, b))
    return (
        dict(
            coverage=coverage,
            tuning={k: np.mean(v, axis=0).tolist() for k, v in tuning.items()},
            scores={k: measures(v) for k, v in scores.items()},
            diagnostics=np.mean(diagnostics, axis=0).tolist(),
            max_ATS_error=max(d[-1] for d in diagnostics),
            archetypes=np.mean(archetypes, axis=0).tolist(),
        ),
        x[:, 1:5],
    )


def experiment(h, a, p, b):
    # Lexicographic head-to-head on one game, half credit if unresolved.
    u, v = b["B0"]
    familiar = [10, 14, 17, 20, 21, 24, 27, 28, 30, 31, 35, 38]
    conventional = tuple(min(familiar, key=lambda z: abs(z - y)) for y in (u, v))
    candidates = list(
        dict.fromkeys(
            [b["B1"], b["B0"], conventional]
            + [(u + i, v + j) for i in range(-3, 4) for j in range(-3, 4) if min(u + i, v + j) >= 0]
        )
    )

    def loss(pair):
        x, y = pair
        return 10000 * abs(h + a - x - y) + 100 * abs(h - x) + abs(a - y)

    matrix = np.array([loss(pair) for pair in candidates])
    out = []
    for rivals in [[b["B0"]], [conventional], [(u + i, v + j) for i in (-4, 0, 4) for j in (-4, 0, 4)]]:
        values = np.mean([np.sum(np.sign(loss(r) - matrix) * p, axis=1) / 2 + 0.5 for r in rivals], axis=0)
        out.extend([values.max() - values[0] > 1e-9, values.max() - values[0]])
    return out


def competitive(root, db, train):
    league = load_league(root / "league.toml")
    journal = readonly(root / "profile/default/journal.sqlite")
    results, comparisons, realized = [], [], {}
    skipped = 0
    for (blob,) in journal.execute("SELECT data FROM reports ORDER BY id"):
        d = json.loads(blob)
        try:
            view, field, pending, edit, sel = restore(league, d, d["assumptions"]["model"])
        except (DataError, KeyError):
            skipped += 1
            continue
        if not edit:
            continue
        saved = {g["key"]: g["chosen"] for g in d["games"]}
        prices = d["replay"]["games"]
        mask = as_mask(saved[g.key] == g.underdog for g in edit)
        own = field.pids.index(league.my_pick_set)
        contexts = []
        for seed in [61, 62, 63]:
            cap = {}
            sc = simulate(
                league, view, pending, prices, field, d["future"], 20000, seed, selections=sel, capture=cap
            )
            contexts.append(exposure(league, view.week, own, cap, sc.hits(mask), "total"))
        c = contexts[0]
        gap = view.people[league.my_pick_set]["points"] - max(
            p["points"] for i, p in view.people.items() if i != league.my_pick_set
        )
        results.append(
            dict(
                week=view.week,
                remaining=len(edit),
                weekly=c["weekly"],
                season=c["season"],
                gap=gap,
                ess=c["ess"],
            )
        )
        for g in edit:
            row = db.execute(
                """SELECT market_total FROM schedule WHERE game_key=? AND snapshot_id=?""",
                (g.key, d["sources"]["schedule"]),
            ).fetchone()
            if not row or not row[0]:
                continue
            pr = prices[g.key]
            pick = int(saved[g.key] != pr["home"])
            order = [0, 1, 2] if pr["home"] == g.favorite else [1, 0, 2]
            args = (
                train,
                pr["market_home_threshold"],
                row[0],
                0.5,
                g.home_threshold or 0,
                np.array(pr["probabilities"])[order],
                pick,
            )
            trials = [
                forecast(*args, np.array(ctx["shares"][g.key])[order], ctx["ess"], False)
                for ctx in contexts
                if g.key in ctx["shares"]
            ]
            if len(trials) != 3 or any(t["use"] != "B3" for t in trials):
                continue
            f = trials[0]
            b = f["scores"]
            diff = {}
            for i, j in combinations(("B1", "B2", "B3"), 2):
                diff[i + j + "Total"] = sum(b[i]) != sum(b[j])
                diff[i + j + "Pair"] = b[i] != b[j]
            comparisons.append(
                dict(
                    **diff,
                    gap=gap,
                    loss=f["grade"] == "loss",
                    push=f["grade"] == "push",
                    cover_shift=abs(f["stats"]["B3"][-1] - f["stats"]["B1"][-1]),
                    seed_change=any(t["scores"]["B3"] != b["B3"] for t in trials),
                    gain=f["mae"]["B1"] - f["mae"]["B3"],
                    seed_sd=float(np.std([t["stats"]["B3"][-1] for t in trials])),
                )
            )
            actual = db.execute(
                """SELECT home_score,away_score FROM schedule WHERE game_key=?
                                AND away_score IS NOT NULL ORDER BY snapshot_id DESC LIMIT 1""",
                (g.key,),
            ).fetchone()
            if actual:
                realized[g.key] = {k: errors(v, actual) for k, v in b.items()}

    def aggregate(rows):
        return {k: float(np.mean([r[k] for r in rows])) for k in rows[0]} if rows else {}

    return dict(
        revisions=results,
        skipped=skipped,
        proxies=len(comparisons),
        differences=aggregate(comparisons),
        by_gap={
            label: aggregate([r for r in comparisons if np.sign(r["gap"]) == i])
            for i, label in enumerate(["trailing", "level", "ahead"], -1)
        },
        matched={k: measures([r[k] for r in realized.values()]) for k in ("B0", "B1", "B2", "B3")},
    )


def readonly(path):
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)


def synthetic(train):
    from pickem.domain import League

    league = League(2026, 1, "Example", 1, 2, 18, (), 5, (1, 0), (2, 0))
    rows = {}
    for label, week, gap, same, remaining in [
        ("Opening slate", 1, 0, False, 16),
        ("Trailing", 17, -1, False, 1),
        ("Leading", 17, 1, False, 1),
        ("Matching", 18, 0, True, 1),
    ]:
        rng = np.random.default_rng(61)
        draws = rng.integers(2, size=(20000, remaining))
        hits = draws.sum(axis=1)
        weekly = np.column_stack([np.full(len(hits), 2 + gap), 2 + (hits if same else remaining - hits)])
        cap = dict(weekly=weekly, season=weekly, outcomes=dict(game=1 - draws[:, 0]))
        c = exposure(league, week, 0, cap, hits, "total")
        shares = c["shares"]["game"]
        f = forecast(train, 3.5, 45, 0.5, 3.5, [0.5, 0.5, 0], 0, shares, c["ess"], False)
        rows[label] = dict(
            weekly=c["weekly"], season=c["season"], cover=shares[0], scores=f["scores"], grade=f["grade"]
        )
    return rows


def publish(out, r):
    from pickem.target_report import Report

    doc = Report()
    doc.title("Private score study · v1.1.0", 1)
    doc.note(
        "Rolling prior seasons from 2010. Untimed closing lines are proxies for available prices. "
        "Missing pairs use even prices only for this study. Home is the fixed benchmark ATS pick."
    )
    doc.note(str(r["coverage"]))
    doc.title("2021–22 tuning · lower CRPS is better")
    doc.table(
        ["SD spread, total", "Total", "Home", "Away"],
        [[k, *map(lambda x: round(x, 4), v)] for k, v in r["tuning"].items()],
    )
    doc.title("2023–25 matched forecasts")
    doc.table(
        ["Sample", *r["scores"]["all B1"]],
        [[k, *[round(x, 4) for x in v.values()]] for k, v in r["scores"].items()],
    )
    t, h, a, within, actual, exact, hit, _ = r["diagnostics"]
    doc.note(
        f"CRPS total {t:.3f}, home {h:.3f}, away {a:.3f}. B1 within seven expected {within:.2%}, "
        f"observed {actual:.2%}. Exact total expected {exact:.2%}, observed {hit:.2%}. "
        f'Max ATS mass error {r["max_ATS_error"]:.2g}. B2 improves team errors when home covers '
        "and incurs large costs on other games. Exact-total secondary optimization increases overall home MAE."
    )
    doc.title("Prize exposure · proxy evidence")
    c = r["competitive"]
    doc.note(
        f'{len(c["revisions"])} editable replay revisions, {c["skipped"]} incompatible. '
        f'{c["proxies"]} game-revision proxies. Yahoo designations unknown. Archived schedule totals '
        "have no timed prices. No realized decision benefit can be inferred. Null season means unavailable."
    )
    for rev in c["revisions"]:
        doc.note(str(rev))
    doc.note(
        "Rates across eligible proxies. Pair means either team changed. Gain measures expected total "
        "MAE saved against B1 in the same B3 distribution. Seed change compares three 20,000-draw runs."
    )
    for k, v in c["differences"].items():
        doc.note(f"{k} · {v:.5f}")
    doc.note("Matched settled proxy games · " + str(c["matched"]))
    doc.note(
        "The replay gain is small compared with football error and sensitive to model choice. "
        "Discrete recommendations may move across seeds even when the score distributions are similar."
    )
    doc.title("Synthetic positions · independent of historical results")
    doc.table(
        ["Position", "Weekly", "Season", "Tie cover", "B1", "B3", "ATS result"],
        [
            [k, v["weekly"], v["season"], v["cover"], v["scores"]["B1"], v["scores"]["B3"], v["grade"]]
            for k, v in r["synthetic"].items()
        ],
    )
    doc.title("Hypothetical rivals · first 80 holdout games")
    doc.table(
        ["Rule", "Strict change rate", "Mean head-to-head gain"],
        [
            [name, *r["archetypes"][2 * i : 2 * i + 2]]
            for i, name in enumerate(["Market", "Familiar", "Noisy"])
        ],
    )
    doc.note(
        "Single-game grid search with split credit for unresolved ties. No actual opponent entries. "
        "Small gains depend on the assumed rule and do not establish a return from collecting data."
    )
    doc.note(
        f'Two games and one 100k × 20 weekly exposure calculation · {r["seconds"]:.4f}s average, '
        f'{r["peak_bytes"]:,} peak traced bytes, zero API credits. Excludes HTML, I/O and ATS work.'
    )
    doc.note("![Score validation](validation.svg)")
    (out / "research.md").write_text(doc.render())
    bars = []
    for i, (name, v) in enumerate(r["scores"].items()):
        y = 60 + i * 28
        bars.append(f'<text x="10" y="{y}">{name}</text>')
        for j, (metric, color) in enumerate(
            zip(["total_MAE", "home_MAE", "away_MAE"], ["#57d8b3", "#84bcff", "#ffc579"])
        ):
            x = 240 + j * 205
            bars.append(
                f'<rect x="{x}" y="{y-12}" width="{v[metric]*13}" height="13" fill="{color}"/>'
                f'<text x="{x+150}" y="{y}">{v[metric]:.2f}</text>'
            )
    (out / "validation.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 404" '
        'font-family="sans-serif" font-size="14" fill="white"><rect width="860" height="404" fill="#102037"/>'
        '<text x="10" y="25">Holdout MAE (points)</text><text x="240" y="25">Total</text>'
        '<text x="445" y="25">Home</text><text x="650" y="25">Away</text>' + "".join(bars) + "</svg>"
    )


def main(root):
    db = readonly(root / "data/pool.sqlite")
    raw = db.execute(
        "SELECT sha256 FROM snapshots WHERE kind='schedule' ORDER BY id DESC LIMIT 1"
    ).fetchone()[0]
    result, train = football(root / "data/raw" / (raw + ".csv"))
    result["synthetic"] = synthetic(train)
    result["source"] = raw
    result["competitive"] = competitive(root, db, train)
    cap = dict(weekly=np.zeros((100000, 20), dtype="int16"), outcomes={"a": np.arange(100000) % 2})
    league = load_league(root / "league.toml")

    def run():
        exposure(league, 1, 0, cap, np.zeros(100000, dtype=int), "total")
        for line in (3, 7):
            forecast(train, line, 45, 0.51, line, [0.45, 0.45, 0.1], 0, [0.6, 0.3, 0.1], 500)

    start = time.perf_counter()
    for _ in range(10):
        run()
    result["seconds"] = (time.perf_counter() - start) / 10
    tracemalloc.start()
    run()
    result["peak_bytes"] = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out = Path("reports/tiebreakers")
    out.mkdir(exist_ok=True, parents=True)
    (out / "results.json").write_text(json.dumps(result, indent=2))
    publish(out, result)
    print("Completed", len(result["competitive"]["revisions"]))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
