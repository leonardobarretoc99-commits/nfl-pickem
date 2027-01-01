"""Decision sensitivity and paired policy comparisons for the private document."""
from statistics import mean

from pickem.monitor_views import pct, pp
from .impact import CANDIDATES, SEEDS, SEARCH, EVAL, OBJECTIVES


def fmt(x):
    return f"{x:+.3f}"


def bounds(v):
    return f"{fmt(v[0])} [{fmt(v[1])}, {fmt(v[2])}]"


def slate(d, mask):
    return " ".join(g[1 + ((mask >> i) & 1)] for i, g in enumerate(d["games"]))


def consistent_gain(result, model):
    """Every paired lower limit must be positive against the matched Legacy policy."""
    return all(result["matrix"][world][model][2] > 0 for world in CANDIDATES)


def decision_report(book, detail, situations, confirmation, names):
    book.heading("E · Competitive consequences", major=True)
    if not situations:
        book.note("No stored decisions passed reconstruction.")
        return {}
    book.note(
        "One latest live run per week and distinct editable width. Each passed a replay of the saved "
        "slate’s original evaluation metrics at the original seed and budget. Decision counts reuse weeks, "
        "markets, people and objectives. Treat change frequencies as descriptions of these cases."
    )
    book.note(
        f"Production simulate, optimize, baselines, paired and payout rules. Search {SEARCH:,} draws per "
        f"model and objective with seeds {SEEDS}, independent evaluation at seed + 1 with {EVAL:,} draws. "
        "All selectors and evaluators see identical prices, shared NFL paths, standings, submissions, tail, "
        "prizes and budgets at a given seed. Exhaustive through 11 games, production multistart coordinate "
        "above that to bound runtime across seven objectives. Multiple local optima are possible."
    )
    book.note(
        "M1 means the matched Legacy search, the production model in these records. The original saved slate "
        "is shown separately. Shift adds a game-level intercept to Legacy logits to match M2's submission-weighted "
        "league share. Shift vs M2 isolates redistribution at a fixed aggregate, subject to search noise. "
        "M5 was chosen after seeing the exploratory folds. Changes to its recommendations are sensitivity tests."
    )
    book.grid(
        (
            "Run",
            "Revision",
            "Week",
            "Decision UTC",
            "Open",
            "Weekly deficit",
            "Season deficit",
            "Search",
            "Seconds",
        ),
        [
            (
                d["run"],
                d["rev"],
                d["week"],
                d["at"],
                len(d["games"]),
                *d["gaps"],
                d["search"],
                round(d["seconds"], 2),
            )
            for d in situations
        ],
    )
    contests = [(d, i, obj, r) for d in situations for i, s in enumerate(d["runs"]) for obj, r in s.items()]

    def changed(r, m, ref="M1"):
        return r["masks"][m] != r["masks"][ref]

    def summarize(label, subset):
        return (
            label,
            len(subset),
            *(sum(changed(r, m) for r in subset) for m in CANDIDATES[1:]),
            sum(changed(r, "M2", "Shift") for r in subset),
            sum(changed(r, "M5", "M2") for r in subset),
        )

    book.grid(
        ("Objective", "Trials", "M0 vs M1", "M2 vs M1", "M5 vs M1", "Shift vs M1", "M2 vs Shift", "M5 vs M2"),
        [summarize(o, [r for _, _, k, r in contests if k == o]) for o in OBJECTIVES]
        + [summarize("All", [r for *_, r in contests])],
    )
    points = []
    for o in OBJECTIVES:
        subset = [r for _, _, k, r in contests if k == o]
        if subset:
            points.append((o, len(subset), [mean(changed(r, m) for r in subset) for m in ("M0", "M2", "M5")]))
    book.chart(("National", "Pooled", "Hinge"), points)
    table = []
    for obj in OBJECTIVES:
        cases = [r for _, _, o, r in contests if obj == o and changed(r, "M2")]
        if cases:
            table.append(
                [
                    obj,
                    len(cases),
                    *(fmt(mean(r["matrix"][m]["M2"][1] for r in cases)) for m in ("M1", "M2", "M5")),
                    sum(r["matrix"]["M2"]["M2"][2] > 0 for r in cases),
                    sum(consistent_gain(r, "M2") for r in cases),
                    sum(r["matrix"]["M1"]["M2"][3] < 0 for r in cases),
                ]
            )
    book.heading("Value of changed Pooled-history slates vs Legacy")
    book.grid(
        (
            "Objective",
            "Changes",
            "Mean Δ M1 world",
            "Δ M2 world",
            "Δ M5 world",
            "M2 CI above 0",
            "All five above 0",
            "M1 CI below 0",
        ),
        table,
    )
    book.note(
        "Money uses configured currency. Probability deltas are percentage points. First place is fractional "
        "tie share. Prize means a positive split. The mean summarizes changed trials only. "
        "MC intervals describe paired evaluation noise conditional on each selected pair, excluding search "
        "noise, forecast uncertainty and multiple comparisons. No alternative world is known to be true."
    )
    trials = len(contests)
    diff = sum(changed(r, "M2") for *_, r in contests)
    seed_trials = [(a[o], b[o]) for d in situations for a, b in [d["runs"]] for o in a]
    instability = [sum(a["masks"][m] != b["masks"][m] for a, b in seed_trials) for m in ("M1", "M2")]
    book.heading("Does a gain survive a change of search seed?")
    book.grid(
        (
            "Selector vs M1",
            "Case–objective pairs",
            "Changed either seed",
            "Changed both",
            "Gain either seed",
            "Gain both",
        ),
        [
            (
                m,
                len(seed_trials),
                *(sum(test(changed(r, m) for r in pair) for pair in seed_trials) for test in (any, all)),
                *(
                    sum(test(consistent_gain(r, m) for r in pair) for pair in seed_trials)
                    for test in (any, all)
                ),
            )
            for m in CANDIDATES[1:]
        ],
    )
    book.note(
        "A gain requires a positive paired lower limit against matched Legacy in every evaluation model. "
        "The two seeds repeat the same decision and objective. The chosen picks can differ between seeds. "
        "This is a stability check across simulations of the same games."
    )
    book.note(
        f"Changing only the search seed changes {instability[0]}/{len(seed_trials)} Legacy and "
        f"{instability[1]}/{len(seed_trials)} Pooled-history slates. "
        f"Changing the model at fixed seed changes {diff}/{trials}. "
        "A changed mask alone is weak evidence for a different economic decision."
    )
    close = []
    for scope, index in (("weekly", 0), ("season", 1)):
        for near in (True, False):
            subset = [r for d, _, o, r in contests if o.startswith(scope) and (d["gaps"][index] <= 1) == near]
            close.append(
                (
                    scope,
                    "0–1" if near else "2+",
                    len(subset),
                    sum(changed(r, "M2") for r in subset),
                    pct(mean(changed(r, "M2") for r in subset)) if subset else "N/A",
                )
            )
    book.grid(("Scope", "Deficit to leader", "Trials", "Changed", "Rate"), close)
    book.note(
        "These contexts are concentrated near the leaders. Width, week, playoff horizon and price mix "
        "also change, so the close-race contrast cannot establish an effect of closeness."
    )
    if confirmation:
        book.heading("Higher-budget check · last eligible stored situation")
        book.note(
            f"Run {confirmation['run']}. Two matched total-EV coordinate searches at 20,000 draws, "
            "each judged on 50,000 new paths (seed + 100001). Saved uses the original recommendation. "
            "The last two contrasts compare directly with M2. Each cell is paired Δ [95% MC interval]."
        )
        for row in confirmation["results"]:
            book.grid(
                ("Seed", "Selector", "Picks", "Changed vs M1"),
                [
                    (row["seed"], m, slate(situations[-1], v), (v ^ row["masks"]["M1"]).bit_count())
                    for m, v in row["masks"].items()
                ],
            )
            book.grid(
                ("Evaluator", "Saved", "M2", "M5", "Shift", "M5 vs M2", "Shift vs M2"),
                [
                    (
                        m,
                        *(
                            bounds(scores[k][1:])
                            for k in ("Saved", "M2", "M5", "Shift", "M5 vs M2", "Shift vs M2")
                        ),
                    )
                    for m, scores in row["comparisons"].items()
                ],
            )
    detail.heading("Policy matrices and switch diagnostics", major=True)
    detail.note(
        "Every selector's EV and first-place shares use its own independent evaluation world. "
        "Objective values are in currency or percent including prize probability where optimized. "
        "The matrix uses evaluator rows and selector columns. Add the paired difference to the M1 value "
        "for absolute scores. All brackets are paired 95% MC intervals."
    )
    detail.note(
        "Switch margins compare the entire selected slate to reverting just that game under the named "
        "evaluation model. Margins need not sum to the policy change. Rival deltas list conditional "
        "probability shifts of ≥5 pp against M1 within the union of the contemporaneous pilots. "
        "Camp Δ is the change in submission-weighted favorite share. For M2, an aligned Shift pick "
        "is consistent with an aggregate mechanism. A different Shift pick points to individual allocation "
        "or optimization noise. M0 and M5 combine both channels. NFL probabilities are fixed throughout."
    )
    for d in situations:
        detail.heading(f"Run {d['run']} · W{d['week']} · saved total slate {slate(d,d['saved'])}")
        for scope, pids in d["groups"].items():
            detail.note(scope + " pilot · " + (", ".join(names[x] for x in pids) or "None at threshold"))
        for seed, result in zip(SEEDS, d["runs"]):
            detail.heading(f"Run {d['run']} · search seed {seed}")
            slate_rows, matrix, margins = [], [], []
            for o, r in result.items():
                for m, mask in r["masks"].items():
                    weekly, season, total, wf, sf = r["scores"][m]
                    slate_rows.append(
                        (
                            o,
                            m,
                            slate(d, mask),
                            (mask ^ r["masks"]["M1"]).bit_count(),
                            *(round(x, 2) for x in (weekly, season, total)),
                            pct(wf),
                            pct(sf),
                            round(r["matrix"][m][m][0], 4),
                        )
                    )
                for m, world in r["matrix"].items():
                    matrix.append(
                        (o, m, round(world["M1"][0], 4), *(bounds(world[k][1:]) for k in CANDIDATES[1:]))
                    )
                for key, worlds in r["margins"].items():
                    m, i = key.split(".")
                    i = int(i)
                    k, fav, dog = d["games"][i]
                    bit = 1 << i
                    choice = dog if bit & r["masks"][m] else fav
                    shift = dog if bit & r["masks"]["Shift"] else fav
                    delta, changes = d["changes"][key]
                    people = ", ".join(f"{names[pid]} {pp(v)}" for pid, v in changes if abs(v) >= 0.05)
                    margins.append(
                        (
                            o,
                            m,
                            fav + "–" + dog,
                            choice,
                            shift,
                            pp(delta),
                            people or "—",
                            *(bounds(worlds[k]) for k in dict.fromkeys(["M1", "Shift", m])),
                            *(["—"] if m == "Shift" else []),
                        )
                    )
            detail.grid(
                (
                    "Goal",
                    "Model",
                    "Slate",
                    "Δ picks",
                    "Weekly",
                    "Season",
                    "Total",
                    "Week first",
                    "Season first",
                    "Goal value",
                ),
                slate_rows,
            )
            detail.grid(("Goal", "World", "M1", "M0 Δ", "M2 Δ", "M5 Δ", "Shift Δ"), matrix)
            detail.grid(
                (
                    "Goal",
                    "Model",
                    "Fav–dog",
                    "Pick",
                    "Shift pick",
                    "Camp Δ",
                    "Rival Δ",
                    "M1 margin",
                    "Shift margin",
                    "Own margin",
                ),
                margins,
            )
    return dict(
        trials=trials,
        diff=diff,
        seed=instability[0],
        pairs=len(seed_trials),
        changed_shift=sum(changed(r, "M2", "Shift") for *_, r in contests),
        changed_hinge=sum(changed(r, "M2", "M5") for *_, r in contests),
        robust=sum(consistent_gain(r, "M2") for *_, r in contests),
        repeated=sum(all(consistent_gain(r, "M2") for r in pair) for pair in seed_trials),
    )
