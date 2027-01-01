"""Generate A2 evidence tables and a self-contained graphical companion."""
from collections import Counter
from itertools import combinations
from statistics import mean, median
from math import ceil
import numpy as np
from pickem.update import atomic_write
from .a2 import ROOT, CASES, PILOTS, models, objectives, save
from .a2_eval import N, batches, load_run, read

BASE = ROOT / "simulation-stability-research"
LIMITS = (1, 5, 10, 25, 50)
PP = (0.01, 0.05, 0.1, 0.25, 0.5)


def distances(masks):
    return [(a ^ b).bit_count() for a, b in combinations(masks, 2)]


def thresholds(values, limits):
    return [sum(v <= t for v in values) for t in limits]


def interval(v):
    return f"{v['regret']:+.3f} [{v['lo']:+.3f}, {v['hi']:+.3f}]"


def stats(x):
    return [mean(x), median(x), float(np.percentile(x, 90)), max(x)]


def analyze(d, m, o, b):
    fits = d["fits"][m]
    draws = [f["rows"][o][b]["exhaustive"] for f in fits]
    masks = [a["mask"] for a in draws]
    scores = d["evaluation"][m]["rows"][o]["scores"]
    result = [scores[str(k)] for k in masks]
    losses = [v["regret"] for v in result]
    ev = [v["ev"] for v in result]
    h = distances(masks)
    scale = len(d["games"])
    freq = [mean((k >> j) & 1 for k in masks) for j in range(scale)]
    return dict(
        run=d["run"],
        model=m,
        goal=o,
        n=int(b),
        reps=len(fits),
        unique=len(set(masks)),
        mode=max(Counter(masks).values()) / len(masks),
        different=mean(x > 0 for x in h),
        h=mean(h),
        median=median(h),
        maximum=max(h),
        flip=mean(h) / scale,
        freq=freq,
        economic=mean(abs(a - b) for a, b in combinations(ev, 2)),
        range=max(ev) - min(ev),
        regret=stats(losses),
        losses=losses,
        ev=mean(ev),
        fit=mean(x["value"] for x in draws),
        optimism=mean(x["value"] for x in draws) - mean(ev),
        seconds=mean(x["seconds"] for x in draws),
        cover=mean(ev) - scores[str(d["benchmarks"][m]["highest cover"])]["ev"],
        within=thresholds(losses, PP if o == "season-prize" else LIMITS),
    )


def assemble():
    data = []
    for i in CASES:
        d = load_run(i)
        d["validation"] = {m: read(f"reference-{i}-{m}.json") for m in models(i)}
        d["evaluation"] = {m: read(f"final-{i}-{m}.json") for m in models(i)}
        d["streams"] = {
            stage: list(batches(i, stage, end))
            for stage, end in [("reference", N), ("final", 250000 if i in PILOTS else N)]
        }
        d["groups"] = [
            analyze(d, m, o, b)
            for m in models(i)
            for o in objectives(i, m)
            for b in d["fits"][m][0]["rows"][o]
        ]
        data.append(d)
    return data


def aggregate(groups):
    rows = []
    for m in ("M1", "M2", "M5"):
        for n in (3000, 6000, 12000, 20000, 50000):
            rs = [g for g in groups if g["model"] == m and g["goal"] == "total" and g["n"] == n]
            if not rs:
                continue
            rows.append(
                [
                    m,
                    n,
                    len(rs),
                    sum(g["reps"] for g in rs),
                    *[mean(g[k] for g in rs) for k in ("seconds", "different", "h", "economic")],
                    *stats([v for g in rs for v in g["losses"]]),
                    mean(g["cover"] for g in rs),
                    mean(g["optimism"] for g in rs),
                ]
            )
    return rows


def fmt(x):
    return f"{x:.4f}" if isinstance(x, float) else str(x)


def render(data, interpretation):
    groups = [g for d in data for g in d["groups"]]
    out = ["# A2 · Simulation stability and economic regret · private"]
    say = out.append

    def table(head, rows):
        lines = [head.split("|")]
        lines.append(["---"] * len(lines[0]))
        for row in rows:
            assert len(row) == len(lines[0]), (head, len(row))
            lines.append(row)
        say("\n".join("| " + " | ".join(map(fmt, row)) + " |" for row in lines))

    say(interpretation)
    say("## Experimental design and coverage")
    say(
        "Runs 4, 7 and 16 span 11, 14 and 16 editable games. These pilots cover close and wider races. All seven A1 cutoffs, game orientations and revisions were checked against the archive. Reconstruction uses the original decision prices and available observations. All entrants and shared outcomes remain in production simulation."
    )
    say(
        "Legacy M1 and Pooled-history M2 cover total EV everywhere. M5 nonlinear popularity is supplementary on run 4. Legacy weekly EV, season EV and season prize probability cover runs 4 and 7. The pilot indicated substantial cost for larger slates, so extra objectives and 20 repetitions concentrate on smaller cases. Other cells and later-week supplements were omitted. Production rejects 50k above 14 games. No coordinate fallback. A matched coordinate diagnostic uses 6k only."
    )
    say(
        "Each independent repetition draws the maximum eligible sample once and scores nested prefixes exhaustively. Seed = 80000000 + 1000000 × run + 100000 × stage + zero-based repetition or batch index. Stages 0/1/2 are search, validation and final. Models share underlying paths within stages. JSON lists seeds. Timing is search-only under concurrent load, excluding shared generation."
    )
    say(
        "Each goal pools unique recommendations across selectors, budgets and seeds, the coordinate diagnostic and production benchmarks. Each evaluation model separately selects the highest validation score on 100k common draws, breaking ties by smallest mask. The reference is fixed before 100k independent final draws, shared by all policies. Run 4 also has a separate all-2048 Legacy total analysis. No final maximum selects a reference."
    )
    say(
        "Regret = reference minus candidate. Negative values are retained. Intervals use the sample variance of paired per-draw differences and normal 95% limits. They condition on selected policies. All payout figures are in payout units. Season-prize uses percentage points. Rates are fractions. Within counts use signed regret ≤ threshold, including better candidates. Absolute closeness and interval containment are separate diagnostics."
    )
    say("## Optimization-budget comparison · total EV")
    say(
        "Measured costs by run. Generation covers the largest nested samples once per repetition and model. Search includes matched coordinate checks. Evaluation includes extra precision probes and full-space work. Times sum individual operations across concurrent processes. Peak is the largest recorded worker high-water mark, excluding other processes."
    )
    costs = []
    for d in data:
        fits = [f for fs in d["fits"].values() for f in fs]
        searches = [entry for f in fits for goal in f["rows"].values() for entry in goal.values()]
        costs.append(
            [
                d["run"],
                len(d["games"]),
                len(searches),
                sum(f["generation"] for f in fits),
                sum(row[k]["seconds"] for row in searches for k in ("exhaustive", "coordinate") if k in row),
                sum(v["seconds"] for v in d["validation"].values()),
                sum(v["seconds"] for v in d["evaluation"].values()),
                max([v["peak"] for v in d["evaluation"].values()] + [f["peak"] for f in fits]),
            ]
        )
    table("Run|Games|Exhaustive fits|Generate s|Search s|Validation s|Final s|Worker MiB", costs)
    say(
        "Search seconds, disagreement, Hamming, absolute pairwise EV distance, advantage over highest cover and optimism average cases equally. Regret summaries pool every repetition. The 50k subset has different coverage. Use the matched table for marginal returns."
    )
    header = "Model|Draws|Cases|Reps|Search s|Disagree|Hamming|Abs EV gap|Mean regret|Median|P90|Max|Cover Δ|Optimism"
    table(header, aggregate(groups))
    say("### Same three cases supporting 50k")
    table(header, aggregate([g for g in groups if g["run"] in (4, 5, 7)]))
    say("## Recommendation stability")
    say(
        "Pairs use all unordered distinct repetitions including identical masks. Flip = mean Hamming / game count. EV distance measures absolute differences of final point estimates and can be inflated by evaluation noise."
    )

    def key(g):
        return [g[k] for k in ("run", "model", "goal", "n")]

    table(
        "Run|Model|Goal|Draws|Reps|Unique|Mode share|Disagree|H mean|Median|Max|Flip|Mean abs EV distance|EV range",
        [
            key(g)
            + [
                g[k]
                for k in (
                    "reps",
                    "unique",
                    "mode",
                    "different",
                    "h",
                    "median",
                    "maximum",
                    "flip",
                    "economic",
                    "range",
                )
            ]
            for g in groups
        ],
    )
    say("## Economic regret and optimizer’s curse")
    say(
        "Optimism = fit minus final estimate. Each difference includes simulation noise and possible selection bias. T1–T5 count repetitions at thresholds 1/5/10/25/50 units or 0.01/0.05/0.10/0.25/0.50 pp."
    )
    table(
        "Run|Model|Goal|Draws|Search s|Fit|Final|Optimism|Cover Δ|Mean|Median|P90|Max|T1|T2|T3|T4|T5",
        [
            key(g) + [g[k] for k in ("seconds", "fit", "ev", "optimism", "cover")] + g["regret"] + g["within"]
            for g in groups
        ],
    )
    rows = []
    for d in data:
        for m, fits in d["fits"].items():
            for o in fits[0]["rows"]:
                scores = d["evaluation"][m]["rows"][o]["scores"]
                pairs = [f["rows"][o]["6000"] for f in fits]

                def optimism(k):
                    return mean(r[k]["value"] - scores[str(r[k]["mask"])]["ev"] for r in pairs)

                rows.append(
                    [
                        d["run"],
                        m,
                        o,
                        len(pairs),
                        sum(r["gap"] > 0 for r in pairs),
                        mean(r["gap"] for r in pairs),
                        optimism("coordinate"),
                        optimism("exhaustive"),
                    ]
                )
    table("Run|Model|Goal at 6k|n|Misses|Sample gap|Coordinate optimism|Exhaustive optimism", rows)
    say("## Near-optimal candidates")
    say(
        "Pool includes benchmarks and repeated policies only once. Full compares all feasible masks with its own validation winner. Absolute counts and contained intervals use ±5 units or ±0.05 pp, exploratory bands fixed before final evaluation. These pointwise intervals have no multiplicity correction. A zero crossing alone says little about practical equivalence."
    )
    rows = []
    for d in data:
        for m, ev in d["evaluation"].items():
            for o, r in ev["rows"].items():
                ref = d["validation"][m]["rows"][o]["reference"]
                vals = list(r["scores"].values())
                t = 0.05 if o == "season-prize" else 5
                rows.append(
                    [
                        d["run"],
                        m,
                        o,
                        len(vals),
                        ref,
                        r["scores"][str(ref)]["ev"],
                        *map(float, np.percentile([v["ev"] for v in vals], [0, 10, 50, 90, 100])),
                        *thresholds([v["regret"] for v in vals], PP if o == "season-prize" else LIMITS),
                        sum(abs(v["regret"]) <= t for v in vals),
                        sum(v["lo"] >= -t and v["hi"] <= t for v in vals),
                    ]
                )
    table(
        "Run|Model|Goal|Pool n|Ref mask|Ref EV|Min|P10|Median|P90|Max descriptive|T1|T2|T3|T4|T5|Abs|Contained incl ref",
        rows,
    )
    say("## Evaluation precision")
    say(
        "Probe = first 6k exhaustive policy differing from the reference, otherwise first different pool mask. Selection precedes final draws. Prefixes are nested. Only Legacy total pilots extend to a fixed 250k. 500k was omitted to limit cost. Seconds include all policies and objectives evaluated so far in that environment. Independent SE estimates unrelated samples from marginal variances. Required counts use (2.80 × paired SD / target)² for approximate 80% power at two-sided 5%, ignoring multiplicity. Targets are 5/10/25/50 payout units. No sequential claims."
    )
    rows = []
    for d in data:
        for m, ev in d["evaluation"].items():
            for o, r in ev["rows"].items():
                if o != "total":
                    continue
                for n, v in r["precision"].items():
                    rows.append(
                        [
                            d["run"],
                            m,
                            d["validation"][m]["rows"][o]["probe"],
                            n,
                            interval(v),
                            v["se"],
                            3.92 * v["se"],
                            v["independent"],
                            v["seconds"],
                            *[ceil(int(n) * (2.8 * v["se"] / t) ** 2) for t in LIMITS[1:]],
                        ]
                    )
    table("Run|Model|Probe|Draws|Regret [95%]|SE|Width|Unpaired SE|Seconds|N5|N10|N25|N50", rows)
    say("## Opponent forecasting implications and paired budget contrasts")
    say(
        "Positive Δ favors the selector. Each comparison averages repeated policies within each final draw before estimating paired limits. Intervals capture evaluation error only. The last column measures average within-selector regret in its own environment. A4 will need independent evidence of model validity."
    )
    rows = []
    for d in data:
        for world, ev in d["evaluation"].items():
            for g in d["groups"]:
                if g["goal"] != "total":
                    continue
                m = g["model"]
                rows.append(
                    [
                        d["run"],
                        world,
                        m,
                        g["n"],
                        *[interval(ev["contrasts"][f"{m}-{g['n']}-{k}"]) for k in ("legacy", "6k", "cover")],
                        g["regret"][0],
                    ]
                )
    table("Run|World|Selector|Draws|vs Legacy|vs own 6k|vs cover|Own regret", rows)
    say("## Selection frequencies")
    say(
        "Underdog selection fractions across search repetitions. These measure sensitivity to simulation draws. They have no interpretation as NFL cover probabilities."
    )
    for d in data:
        say(f"### Run {d['run']} · {d['at']}")
        rows = []
        for g in d["groups"]:
            rows.append([g["model"], g["goal"], g["n"], *g["freq"]])
        table("Model|Goal|Draws|" + "|".join(f"{b} vs {a}" for a, b in d["games"]), rows)
    say("## Per-repetition paired estimates")
    say(
        "Exhaustive policies in their own evaluation model. Bit zero corresponds to the first game in the frequency table. Set bits select underdogs. JSON includes all validation and final scores, benchmarks, streams, counts, seconds and coordinate diagnostics."
    )
    for d in data:
        say(f"### Run {d['run']}")
        rows = []
        for m, fits in d["fits"].items():
            for f in fits:
                for o, budgets in f["rows"].items():
                    for n, entry in budgets.items():
                        e = entry["exhaustive"]
                        v = d["evaluation"][m]["rows"][o]["scores"][str(e["mask"])]
                        rows.append(
                            [
                                m,
                                o,
                                n,
                                f["seed"],
                                e["mask"],
                                e["value"],
                                v["ev"],
                                e["value"] - v["ev"],
                                interval(v),
                            ]
                        )
        table("Model|Goal|Draws|Seed|Mask|Fit|Final|Optimism|Regret [95%]", rows)
    return "\n\n".join(out) + "\n"


def main():
    from .a2_charts import charts

    data = assemble()
    save(
        ROOT / "simulation-stability-results.json",
        dict(cases=data, pilots={i: read(f"pilot-{i}.json") for i in PILOTS}),
    )
    from .a2_findings import findings

    text = findings(data)
    atomic_write(BASE.with_suffix(".md"), render(data, text), replace=True)
    atomic_write(BASE.with_suffix(".html"), charts(data), replace=True)


if __name__ == "__main__":
    main()
