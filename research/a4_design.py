"""Frozen A4 inputs. Only the information treatments receive post-lock choices."""
from dataclasses import replace
import json
from types import SimpleNamespace
import numpy as np

from pickem.decision import baselines
from pickem.opponent_features import CONFLICTS, deadlines
from pickem.opponent_ledger import verified_choices
from pickem.opponent_relevance import relevance
from pickem.simulate import simulate
from pickem.state import make_week
from .a1 import CASES, ROOT, inputs
from .impact import reconstruct, require
from .a4_engine import Policy, BLANK, UNKNOWN, FAV, DOG, stream

MODELS = ("N0", "M1", "M2", "M5", "Shift", "O1")
THRESHOLDS = (0.01, 0.025, 0.05, 0.10)
FRACTIONS = (10, 25, 50, 75)


def inventory(store):
    rows = store.query(
        """SELECT r.*,count(g.game_key) width FROM model_runs r
        JOIN model_games g ON r.id=g.run_id WHERE r.season=? AND league_id=?
        GROUP BY r.id ORDER BY r.id""",
        store.identity,
    )
    live = [r for r in rows if not json.loads(r["metadata_json"])["preview"]]
    latest = {(r["week"], r["width"]): r["id"] for r in live}
    selected = set(CASES) | set(latest.values())
    exclusions = {
        r["id"]: "preview"
        if json.loads(r["metadata_json"])["preview"]
        else f'earlier duplicate week/width of {latest[r["week"],r["width"]]}'
        for r in rows
        if r["id"] not in selected
    }
    return {r["id"]: r for r in live if r["id"] in selected}, exclusions


def revealed(games, roster, final, locks):
    labels = np.full((len(games), len(roster)), UNKNOWN, dtype=np.int8)
    matches = {g.key: g for g in final.games}
    conflicts = any(code in CONFLICTS for code, _ in final.issues)
    for i, g in enumerate(games):
        actual = matches.get(g.key)
        if (
            not actual
            or locks.get(g.key) != g.closes
            or (actual.favorite, actual.underdog, actual.spread) != (g.favorite, g.underdog, g.spread)
        ):
            continue
        observed = final.group["observed_at"]
        if not observed:
            continue
        choices = verified_choices(actual, roster, g.closes, observed, observed, conflicts)
        if choices is not None:
            labels[i] = [BLANK if choices[p] is None else int(choices[p] == g.underdog) for p in roster]
    return labels


def priorities(c, ref, selections):
    cap = {}
    sc = simulate(
        c.league,
        c.view,
        c.games,
        c.market,
        c.field,
        c.future,
        6000,
        stream(c.id, "design", component=1),
        selections=selections,
        capture=cap,
    )
    rel = relevance(c.league, c.view, c.field, sc, cap, ref, THRESHOLDS)
    state = {}
    for scope in ("weekly", "season"):
        item = rel[scope]
        scores = np.array([item["current"][pid] for pid in c.field.pids])
        diff = scores[c.others] - scores[c.own]
        prob = np.array([item["probabilities"][c.field.pids[i]] for i in c.others])
        state[scope] = dict(
            rank=int(1 + (diff > 0).sum()),
            deficit=int(max(0, diff.max())),
            cushion=int(-diff[diff <= 0].max()) if (diff <= 0).any() else None,
            concentration=float(np.sort(prob)[-5:].sum() / prob.sum()) if prob.sum() else None,
            ahead=diff >= 0,
            probability=prob,
        )
    return state


def frozen(i):
    with inputs("default") as (p, s, j):
        row = inventory(s)[0][i]
        view, games, field, prices, future, estimates, _, revision = reconstruct(s, j, row)
        if i in CASES:
            prior = json.loads((ROOT / "candidate-consolidation-results.json").read_text())
            old = next(r for r in prior["cases"] if r["run"] == i)
            require(
                (view.week, len(games)) == CASES[i]
                and old["at"] == row["decision_at"]
                and old["revision"] == revision
                and old["games"] == [[g.favorite, g.underdog] for g in games],
                "A3 mismatch",
            )
        require(set(field.pids) == set(view.before) == set(view.people), "Roster mismatch")
        require(
            all(
                v["points"] == sum(g.cells[pid]["mark"] == "correct" for g in view.games)
                for pid, v in view.people.items()
            ),
            "Unreconciled weekly points",
        )
        timing = any(code == "timing" for code, _ in view.issues)
        if timing:
            prev = next(r for k, r in inventory(s)[0].items() if k < i and r["week"] == view.week)
            t = prev["decision_at"]
            prior = make_week(s, view.week, t, available_by=t)
            require(prior.before == view.before and not prior.issues, "Prior points not reconciled")
        own = field.pids.index(p.league.my_pick_set)
        other = [k for k in range(len(field.pids)) if k != own]
        starts = baselines(games, prices, field, p.league.my_pick_set, estimates["M1"])
        refs = {
            name: starts[name]
            for name in ("highest cover", "national majority", "selective contrarian", "saved picks")
        }
        c = SimpleNamespace(
            id=i,
            view=view,
            games=games,
            market=prices,
            future=future,
            field=field,
            league=p.league,
            own=own,
            others=other,
            refs=refs,
            at=row["decision_at"],
            timing=timing,
            revision=revision,
            filled=sum(g.cells[p.league.my_pick_set]["team"] is not None for g in games),
            prices=np.array([prices[g.key]["probabilities"] for g in games]),
        )
        c.models = {
            ("N0" if m == "M0" else m): np.array([values[g.key][other] for g in games])
            for m, values in estimates.items()
        }
        share = np.average(c.models["M2"], weights=field.submitted[other], axis=1)
        c.models["O1"] = np.broadcast_to(share[:, None], c.models["M2"].shape)
        c.state = priorities(c, starts["highest cover"], estimates["M1"])
        final = make_week(s, view.week)
        c.labels = revealed(games, [field.pids[k] for k in other], final, deadlines(s, final))
        return c


def reveal(base, labels, mask):
    known = mask & (labels != UNKNOWN)
    return Policy(
        np.where(known & (labels >= 0), labels == FAV, base.favorite),
        np.where(known, labels != BLANK, base.submit),
    )


def aggregate(labels):
    return tuple(
        None if UNKNOWN in row else (int(sum(row == FAV)), int(sum(row == BLANK))) for row in labels
    )


def nested(eligible, rng):
    order = rng.permutation(np.flatnonzero(eligible))
    ranks = np.full(eligible.size, eligible.size)
    ranks[order] = np.arange(len(order))
    return ranks.reshape(eligible.shape)


def quality(p, labels):
    ok = labels >= 0
    y = (labels[ok] == FAV).astype(float)
    if not len(y):
        return {}
    x = p[ok]
    correct = (x >= 0.5) == y
    bins = (x * 10).astype(int).clip(max=9)
    ece = sum(abs((x - y)[bins == i].sum()) for i in range(10)) / len(y)
    errors = [abs((a[v] - (b[v] == FAV)).mean()) for a, b, v in zip(p, labels, ok) if v.any()]
    return dict(
        n=len(y),
        accuracy=float(correct.mean()),
        balanced=float(np.mean([correct[y == z].mean() for z in np.unique(y)])),
        brier=float(np.mean((x - y) ** 2)),
        logloss=float(-np.log(np.maximum(np.where(y, x, 1 - x), 1e-15)).mean()),
        share_mae=float(np.mean(errors)),
        ece=float(ece),
        bias=float((x - y).mean()),
    )


def signal(base, labels, reliability, u):
    # Binary symmetric channel conditional on submission. No blank indicator conveyed.
    # For blanks, sample a latent side from the prior before making the signal.
    latent = np.where(labels >= 0, labels == FAV, u[0] < base.favorite)
    fav_signal = latent == (u[1] < reliability)
    likelihood = np.where(fav_signal, reliability, 1 - reliability)
    a = base.favorite * likelihood
    post = a / (a + (1 - base.favorite) * (1 - likelihood))
    return replace(base, favorite=np.where(labels == UNKNOWN, base.favorite, post))


def groups(state):
    s, w = state["season"], state["weekly"]
    for level in THRESHOLDS:
        tag = f"{100*level:g}"
        yield "season" + tag, s["probability"] >= level
        yield "weekly" + tag, w["probability"] >= level
        yield "union" + tag, (s["probability"] >= level) | (w["probability"] >= level) | s["ahead"]
    yield "ahead", s["ahead"]
    size = max(1, len(s["ahead"]) // 10)
    for name, score in (
        ("topS", s["probability"]),
        ("topW", w["probability"]),
        ("low", -np.maximum(s["probability"], w["probability"])),
    ):
        yield name, np.argsort(-score, kind="stable").argsort() < size


def design(c, extended=True, worlds=4):
    labels = c.labels
    known = labels != UNKNOWN
    policies, info = {}, {}
    submit = np.broadcast_to(c.field.submitted[c.others], labels.shape)
    for m, p in c.models.items():
        policies[m] = Policy(p, submit)
        info[m] = dict(quality=quality(p, labels))
    base = policies["M2"]
    for m in ("N0", "M1", "M2", "M5"):
        policies["equal" + m] = replace(policies[m], equal=True)
    if known.any():
        policies["O4"] = reveal(base, labels, known)
        policies["O2"] = replace(base, counts=aggregate(labels))
        info["O4"] = dict(quality=quality(policies["O4"].favorite, labels))
    if not extended or not known.all():
        return policies, info
    for r in range(worlds):
        rng = np.random.default_rng(stream(c.id, "design", r, component=2))
        simulated = np.where(
            rng.random(labels.shape) < submit,
            (rng.random(labels.shape) >= base.favorite).astype(int),
            BLANK,
        )
        policies[f"counts{r}"] = replace(base, counts=aggregate(simulated))
        policies[f"full{r}"] = reveal(base, simulated, known)
    for r in range(3):
        rng = np.random.default_rng(stream(c.id, "design", r, component=3))
        rank = nested(known, rng)
        for fraction in FRACTIONS:
            name = f"reveal{fraction}.{r}"
            pol = reveal(base, labels, rank < round(fraction * known.sum() / 100))
            policies[name] = pol
            info[name] = dict(quality=quality(pol.favorite, labels))
        u = rng.random((2, *labels.shape))
        for pct in (60, 75, 90):
            name = f"signal{pct}.{r}"
            pol = signal(base, labels, pct / 100, u)
            policies[name] = pol
            info[name] = dict(quality=quality(pol.favorite, labels))
        for name, group in groups(c.state):
            count = int(group.sum())
            if not r:
                policies[name] = reveal(base, labels, group[None, :])
                info[name] = dict(people=count, cells=count * len(labels))
            policies[f"random{count}.{r}"] = reveal(base, labels, rank < count * len(labels))
    return policies, info
