"""Point-in-time prize comparisons. Selection never uses the evaluation bank."""
from types import SimpleNamespace
from itertools import product
import numpy as np
from .decision import as_mask, baselines, search_plan
from .simulate import simulate, paired, optimize
from .frontier import surface, pareto
from .domain import DataError
from .opponent_relevance import relevance
from .target_report import Report


def position(scores, own, pending, future, awards):
    ids = [i for i in scores if i != own]
    gaps = np.array([scores[own] - scores[i] for i in ids])
    free = sum(g.status == "upcoming" for g in pending) + future
    locks = [g for g in pending if g.status == "locked"]
    # Keep only componentwise maximal or minimal joint outcomes for each lock.
    best_cases, worst_cases = [], []
    for g in locks:
        teams = np.array([g.cells[i]["team"] for i in ids], dtype=object)
        mine = g.cells[own]["team"]
        paths = [int(t == mine) - (teams == t).astype(int) for t in (g.favorite, g.underdog)]
        if float(g.spread).is_integer():
            paths.append(np.zeros(len(ids), int))
        for cases, sign in [(best_cases, 1), (worst_cases, -1)]:
            cases.append(
                [
                    x
                    for i, x in enumerate(paths)
                    if not any(
                        np.all(sign * y >= sign * x) and (j < i or np.any(x != y))
                        for j, y in enumerate(paths)
                    )
                ]
            )
    best = min(int(sum(gaps + sum(x) + free < 0)) for x in product(*best_cases))
    worst = max(int(sum(gaps + sum(x) - free <= 0)) for x in product(*worst_cases))
    outright = any(np.all(gaps + sum(x) + free > 0) for x in product(*best_cases))
    paid = sum(p > 0 for p in awards)
    cutoff = sorted(scores.values(), reverse=True)[paid - 1] if paid else 0
    left = free + len(locks)
    return dict(
        points=scores[own],
        rank=1 + int(sum(gaps < 0)),
        ties=int(sum(gaps == 0)),
        ahead=int(sum(gaps < 0)),
        gap=int(min(gaps)),
        second=int(sorted(gaps)[1]) if len(ids) > 1 else None,
        left=left,
        normalized=float(-min(gaps) / left) if left else None,
        near=[int(sum(abs(gaps) <= j)) for j in (1, 2, 3, 5)],
        density=sum(int(abs(scores[i] - cutoff) <= 1) for i in ids) if paid else None,
        first="unreachable" if best else "outright possible" if outright else "tie only",
        paid=list(range(best + 1, min(worst + 1, paid) + 1)),
        secured=worst < paid,
    )


def select(common, edit, sel, args, selected, frontier, weight):
    league, view, _, prices, field, _ = common
    starts = baselines(edit, prices, field, league.my_pick_set, sel)
    mode = getattr(args, "optimization_mode", "single")
    k = getattr(args, "candidates", 10)
    val = getattr(args, "validation_simulations", 50000)
    n, method, _ = search_plan(
        len(edit),
        "total",
        getattr(args, "search", "auto"),
        getattr(args, "optimization_simulations", None),
        mode,
        k,
        val,
    )
    goals = ["total"]
    if any(league.payout(view.week)):
        goals.append("weekly")
    if any(league.final):
        goals.append("season")
    train = simulate(*common, n, args.seed, selections=sel)
    pools = {}
    candidates = set()
    if method == "exhaustive":
        w, s = surface(train)
        for g, a in zip(["weekly", "season", "total"], [w, s, w + s]):
            if g in goals:
                pools[g] = np.argsort(-a.round(9), kind="stable")[
                    : k if mode == "consolidated" else 1
                ].tolist()
        if frontier:
            front = pareto(np.column_stack([w, s]).round(9))[0]
            # Flat prizes can leave every mask tied. Bound validation work.
            if len(front) > 256:
                method = "exhaustive (restricted validation)"
                front = [front[i] for i in np.linspace(0, len(front) - 1, 256, dtype=int)]
            candidates.update(front)
            for lam in (0.1, 0.5, 1, 2, 10):
                candidates.update(np.argsort(-(lam * w + s))[:10].tolist())
    else:
        for g in goals:
            pools[g] = [int(optimize(train, g, starts.values(), search=method)[0])]
        if frontier:
            for lam in (0.1, 0.5, 1, 2, 10, weight):
                if lam is not None:
                    candidates.add(
                        int(optimize(train, f"weighted:{lam}", starts.values(), search=method)[0])
                    )
    del train
    choices = {
        "Recommendation": selected,
        "Always Favorite": 0,
        **{g: starts[g] for g in ("highest cover", "national majority", "saved picks")},
    }
    candidates.update(choices.values())
    candidates.update(m for pool in pools.values() for m in pool)
    intervals = {}
    if frontier or mode == "consolidated":
        bank = simulate(*common, val, args.seed + 3, selections=sel)

        def score(m):
            h = bank.hits(m)
            return [float(bank.values(h, g).mean()) for g in ("weekly", "season", "total")]

        values = {m: score(m) for m in sorted(candidates)}
        for g, pool in pools.items():
            j = ["weekly", "season", "total"].index(g)
            pool.sort(key=lambda m: (-values[m][j], m))
        if frontier:
            ids = list(values)
            f, h = pareto(np.array(list(values.values()))[:, :2])
            hull = [ids[i] for i in h]
            cuts = [
                (values[i][1] - values[j][1]) / (values[j][0] - values[i][0])
                for i, j in zip(hull, hull[1:])
            ]
            for i, m in enumerate(hull):
                intervals[m] = [0 if not i else cuts[i - 1], cuts[i] if i < len(cuts) else None]
            for i in f:
                choices[f"Front {ids[i]}"] = ids[i]
            if weight is not None:
                choices["Preference"] = hull[sum(weight > x for x in cuts)]
            choices["Weekly endpoint"] = hull[-1]
    for g, pool in pools.items():
        choices[g] = selected if getattr(args, "objective", "total") == g else pool[0]
    return choices, intervals, method


def compare(common, edit, sel, args, selected, sc, cap, frontier=False, weight=None):
    league, view, pending, prices, field, future = common
    own = league.my_pick_set
    choices, intervals, method = select(common, edit, sel, args, selected, frontier, weight)
    threshold = args.relevance_threshold
    rel = relevance(league, view, field, sc, cap, choices["highest cover"], (threshold,))
    pos = {}
    for scope, awards in [("weekly", league.payout(view.week)), ("season", league.final)]:
        scores = {
            i: int(view.people[i]["points"] + (view.before[i] if scope == "season" else 0))
            for i in field.pids
        }
        pos[scope] = position(
            scores, own, pending, sum(n for _, n in future) if scope == "season" else 0, awards
        )
    prob = np.array([sel[g.key] if sel is not None else field.choices(g.national_fav) for g in edit])
    others = np.array(field.pids) != own
    idx = field.pids.index(own)

    def payout(m, g):
        return sc.values(sc.hits(m), g)

    ref = choices["total"]
    rows = []
    for label, m in choices.items():
        h = sc.hits(m)
        z = sc.summarize(h)
        dog = sc.choices(m).astype(bool)
        match = np.where(dog[:, None], 1 - prob, prob)
        pop = np.average(match[:, others], axis=1, weights=field.submitted[others])
        public = [
            1 - g.national_fav if d else g.national_fav
            for d, g in zip(dog, edit)
            if g.national_fav is not None
        ]
        p = np.array([prices[g.key]["probabilities"][int(d)] for d, g in zip(dog, edit)])
        rivals = []
        for scope in ("weekly", "season"):
            z[scope + "_any"] = float((sc.values(h, scope) > 0).mean())
            if scope not in rel:
                continue
            info = rel[scope]
            for pid in info["thresholds"][threshold]["relevant"]:
                j = field.pids.index(pid)
                gap = int(info["current"][own] - info["current"][pid])
                final = cap[scope][:, idx] + h - cap[scope][:, j]
                inc = final - gap
                rivals.append(
                    [
                        scope,
                        view.people[pid].get("name", str(pid)),
                        int(info["current"][pid]),
                        gap,
                        info["probabilities"][pid],
                        float(match[:, j].mean() * field.submitted[j]),
                        float(inc.mean()),
                        *[float(x.mean()) for x in (inc >= 1, inc >= 2, inc < 0, final > 0, final == 0)],
                        float(final.var()),
                    ]
                )
        rows.append(
            dict(
                label=label,
                mask=m,
                teams=[g.underdog if d else g.favorite for g, d in zip(edit, dog)],
                metrics=z,
                vsT=paired(sc.values(h, "total"), payout(ref, "total")),
                edits=(m ^ ref).bit_count(),
                change=(m ^ selected).bit_count(),
                cost=paired(payout(selected, "total"), sc.values(h, "total")),
                dogs=int(dog.sum()),
                public=float(np.mean(public)) if len(public) == len(edit) else None,
                minority=sum(x < 0.3 for x in public) if len(public) == len(edit) else None,
                league=float(pop.mean()),
                low=int(sum(pop < 0.3)),
                variance=float((p * (1 - p)).sum()),
                rivals=rivals,
                interval=intervals.get(m),
            )
        )
    capture = {}
    if "weekly" in choices and "season" in choices:
        for a, b in [("weekly", "season"), ("season", "weekly")]:
            den = paired(payout(choices[a], a), payout(choices[b], a))
            gain = paired(payout(ref, a), payout(choices[b], a))
            capture[a] = dict(
                spread=den,
                gain=gain,
                ratio=gain["difference"] / den["difference"]
                if den["difference"] >= 1 and den["mc_95"][0] > 0
                else None,
            )
    return dict(
        rows=rows,
        position=pos,
        capture=capture,
        threshold=threshold,
        method=method,
        frontier=frontier,
        weight=weight,
    )


def offline(profile, data, weight):
    from .target import restore

    if weight is not None and not 0 <= weight <= 1e100:
        raise DataError("Invalid weekly weight")
    a = data["assumptions"]
    league = profile.league
    try:
        view, field, pending, edit, sel = restore(league, data, a["model"])
    except (KeyError, TypeError, IndexError) as exc:
        raise DataError("Incomplete frozen revision") from exc
    if "optimization_draws" not in a:
        raise DataError("Missing frozen optimization settings")
    if set(view.people) != profile.roster or not edit or not data["run_id"]:
        raise DataError("No compatible editable revision")
    if not any(league.final) or not any(league.payout(view.week)):
        raise DataError("Frontier requires both prizes")
    common = (league, view, pending, data["replay"]["games"], field, data["future"])
    saved = {g["key"]: g["chosen"] for g in data["games"]}
    if any(saved[g.key] not in (g.favorite, g.underdog) for g in edit):
        raise DataError("Missing archived picks")
    mask = as_mask(saved[g.key] == g.underdog for g in edit)
    cap = {}
    sc = simulate(*common, a["draws"], a["seed"] + 1, selections=sel, capture=cap)
    if any(
        not np.isclose(data["metrics"][k], v, rtol=1e-10) for k, v in sc.summarize(sc.hits(mask)).items()
    ):
        raise DataError("Frozen evaluation mismatch")
    args = SimpleNamespace(
        **a,
        relevance_threshold=a["threshold"],
        optimization_simulations=a["optimization_draws"],
        validation_simulations=a.get("validation_draws", 50000),
    )
    return compare(common, edit, sel, args, mask, sc, cap, True, weight)


def ci(pair):
    a, b = pair["mc_95"]
    return f'{pair["difference"]:+.2f} [{a:+.2f}, {b:+.2f}]'


def fmt(x):
    return "—" if x is None else f"{x:.3f}" if isinstance(x, float) else str(x)


def render(data, html=False):
    from html import escape

    doc = Report(html)
    doc.title("Competitive position")
    if not data:
        doc.note("Unavailable without an editable slate and compatible frozen analysis.")
        return doc.render()
    rows = data["rows"]
    by = {r["label"]: r for r in rows}
    doc.note(
        "Rank counts strictly higher scores plus one. Signed gaps compare us with the best and second other scores. Density counts rivals within one point of the last paying score."
    )
    for scope in ("weekly", "season"):
        p = data["position"][scope]
        z = rows[0]["metrics"]
        doc.note(
            f'{scope.title()} · {p["points"]} points · rank {p["rank"]} · {p["ahead"]} ahead, {p["ties"]} tied · gaps {p["gap"]:+} / {fmt(p["second"])} · {p["left"]} remaining · deficit per game {fmt(p["normalized"])} · within 1/2/3/5 {p["near"]} · density {fmt(p["density"])}. First {p["first"]}. Reachable paid ranks {p["paid"]}. Secured {p["secured"]}.'
        )
        if p["first"] != "unreachable" and not z[scope + "_first"]:
            doc.note("First possible but unseen in the recommendation draws.")
        if p["paid"] and not z[scope + "_any"]:
            doc.note("Payment possible but unseen in the recommendation draws.")
    doc.title("Prize trade-offs")
    t = by["total"]["metrics"]
    goals = [g for g in ("weekly", "season", "total") if g in by]
    for g in ("weekly", "season"):
        if g not in by:
            doc.note(g.title() + " optimum unavailable without applicable prizes.")
            continue
        r = by[g]
        z = r["metrics"]
        doc.note(
            f'Total → {g} · weekly {z["weekly_ev"]-t["weekly_ev"]:+.2f} · season {z["season_ev"]-t["season_ev"]:+.2f} · total {ci(r["vsT"])} · {g} payment {100*(z[g+"_any"]-t[g+"_any"]):+.2f} pp'
        )
    if not data["capture"]:
        doc.note("Opportunity capture requires both weekly and season awards.")
    for g in ("weekly", "season"):
        if g not in data["capture"]:
            continue
        c = data["capture"][g]
        ratio = c["ratio"]
        desc = f"{ratio:.1%}" if ratio is not None else "unavailable (spread below one or uncertain)"
        doc.note(f'{g.title()} capture {desc} · gain {ci(c["gain"])} / opportunity {ci(c["spread"])}')
    doc.note(
        "First and second are fractional tied ranks. Any counts every positive split. None is its complement. Later weekly EV is invariant. ΔT is unweighted EV minus Total with paired 95% simulation intervals. Holdout results never replace the recommendation."
    )
    if not data["frontier"]:
        doc.note("Explore weights offline with pickem report --frontier.")
    if any(r["vsT"]["difference"] > 1e-8 for r in rows):
        doc.note("Another slate leads Total on evaluation. Search and sampling uncertainty remain.")

    def table(cols, body):
        doc.table(cols, [[fmt(x) for x in row] for row in body])

    table(
        "Strategy Mask Week Season Later Total W1 W2 S1 S2 W-any W-none S-any S-none Points Δpicks ΔT".split(),
        (
            [
                r["label"],
                r["mask"],
                *[
                    z[k]
                    for k in "weekly_ev season_ev future_weekly_ev total_ev weekly_first weekly_second season_first season_second".split()
                ],
                z["weekly_any"],
                1 - z["weekly_any"],
                z["season_any"],
                1 - z["season_any"],
                z["accuracy"],
                r["edits"],
                ci(r["vsT"]),
            ]
            for r in rows
            for z in [r["metrics"]]
        ),
    )
    picks = list(zip(*(by[g]["teams"] for g in goals)))
    doc.note("● marks disagreements. Saved picks use highest cover for empty editable slots.")
    table(["", *goals], (["●" if len(set(p)) > 1 else "", *p] for p in picks))
    if data["frontier"]:
        doc.title("Weekly versus season frontier")
        doc.note(
            "λ weights this week's payout in the preference score λW + S. Zero favors season alone. One gives equal monetary weight. Total estimates below always use actual prizes."
        )
        doc.note(
            (
                "Exhaustive discovery"
                if data["method"] == "exhaustive"
                else "Exhaustive discovery, restricted validation"
                if data["method"].startswith("exhaustive")
                else "Restricted coordinate discovery"
            )
            + " · validation over pooled candidates. Front labels mark validation nondominance. Weight intervals identify supported points. Select an interval to inspect its holdout estimates. Boundary ties allow either adjacent slate."
        )
        if data["weight"] is not None:
            doc.note(f'Offline preference λ = {data["weight"]}. Actual payouts unchanged.')
        if html:

            def axis(k):
                a = [r["metrics"][k + "_ev"] for r in rows]
                return [(x - min(a)) / (max(a) - min(a) or 1) for x in a]

            dots = []
            tags = {
                "weekly": "W",
                "season": "S",
                "total": "T",
                "highest cover": "H",
                "national majority": "N",
                "saved picks": "P",
            }
            labels = {}
            for i, (x, y, r) in enumerate(zip(axis("weekly"), axis("season"), rows)):
                if r["label"] in tags:
                    labels.setdefault((x, y), []).append(tags[r["label"]])
            for i, (x, y, r) in enumerate(zip(axis("weekly"), axis("season"), rows)):
                color = (
                    "#58e4bc"
                    if r["interval"]
                    else "#ffc579"
                    if r["label"].startswith("Front")
                    else "#7ebaff"
                )
                dots.append(
                    f'<a href="#option{i}"><circle cx="{36+x*290}" cy="{195-y*165}" r="5" fill="{color}"><title>{escape(r["label"])}</title></circle></a>'
                )
            for (x, y), names in labels.items():
                dots.append(
                    f'<text x="{36+x*290}" y="{189-y*165}" fill="white" text-anchor="middle" font-size="10">{"/".join(names)}</text>'
                )
            doc.note("W weekly · S season · T total · H highest cover · N national · P saved")
            doc.parts.append(
                '<svg viewBox="0 0 360 225" style="width:100%;max-width:620px;background:#102233"><text fill="white" x="8" y="18">Season EV ↑</text><text fill="white" x="208" y="218">Weekly EV →</text>'
                + "".join(dots)
                + "</svg>"
            )
            doc.note(
                "Holdout points · mint supported, gold other efficient, blue reference. Identical slates overlap."
            )
        for i, r in sorted(enumerate(rows), key=lambda item: item[1]["interval"] or [1e200]):
            bounds = r["interval"]
            title = r["label"] + " · " + str(r["mask"])
            if bounds:
                title += f" · λ {bounds[0]:.5g} to " + (
                    "weekly only" if bounds[1] is None else f"{bounds[1]:.5g}"
                )
            if html:
                doc.parts.append(f'<details id="option{i}"><summary>{escape(title)}</summary>')
            else:
                doc.title(title, 3)
            doc.note(
                " · ".join(r["teams"]) + f' · {r["change"]} edits vs recommendation · cost {ci(r["cost"])}'
            )
            if html:
                z = r["metrics"]
                doc.note(
                    " · ".join(
                        k + " " + fmt(v)
                        for k, v in dict(
                            **z, weekly_none=1 - z["weekly_any"], season_none=1 - z["season_any"]
                        ).items()
                    )
                )
                doc.parts.append("</details>")
    doc.title("Strategic profile")
    doc.note(
        "Public and league shares are conditional on submission. Minority means below 30%. Own variance covers editable hits. Underdogs can be popular."
    )
    n = len(picks)
    table(
        "Strategy Favorites Dogs Public League Public<30 League<30 Points Sacrifice Variance".split(),
        (
            [
                r["label"],
                f"{n-d} ({1-d/n:.0%})",
                f"{d} ({d/n:.0%})",
                r["public"],
                r["league"],
                r["minority"],
                r["low"],
                r["metrics"]["accuracy"],
                by["highest cover"]["metrics"]["accuracy"] - r["metrics"]["accuracy"],
                r["variance"],
            ]
            for r in rows
            for d in [r["dogs"]]
        ),
    )
    doc.note(
        f'Full field retained. Removal threshold {data["threshold"]:.1%} plus mandatory season contenders. Agreement includes blanks as mismatches. Relative gains and variance include unresolved locks and, for season, all future games. Above and tied refer to the end of that horizon.'
    )
    table(
        "Strategy Horizon Rival Points Gap Relevance Agreement Gain P≥1 P≥2 Loss Above Tied Variance".split(),
        ([r["label"], *x] for r in rows if not r["label"].startswith("Front") for x in r["rivals"]),
    )
    return doc.render()
