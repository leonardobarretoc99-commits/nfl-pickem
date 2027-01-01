"""A3 private results, common-draw contrasts and readable policy comparisons."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median
from math import sqrt
import numpy as np
from pickem.update import atomic_write
from .a3 import CASES, ROOT, MODELS, archive, goals, reps, save
from .a3_eval import read, selections

BASE = ROOT / "candidate-consolidation-research"
T = (5, 10, 25, 50)


def assemble():
    old = archive()
    cases = []
    for i in CASES:
        d = {k: old[i][k] for k in ("run", "week", "games", "at", "revision", "benchmarks")}
        d["search"] = {m: [read(f"search-{i}-{m}-{k}.json") for k in range(reps(i))] for m in MODELS}
        d["folds"] = []
        for f in range(2):
            selected = selections(i, f)
            refs = {m: read(f"ref-{i}-{m}-{f}.json") for m in MODELS}
            final = {m: read(f"final-{i}-{m}-{f}.json") for m in MODELS}
            for m in MODELS:
                ev = final[m]
                for k, run in selected[m].items():
                    for o, ps in run["rows"].items():
                        effects = ev["effects"][o]

                        def value(x):
                            return ev["metrics"][str(x)][o + "_ev"]

                        for name, p in ps.items():
                            x = p["mask"]
                            diff = effects[f"{x}/{ps['A']['mask']}"]
                            assert abs(diff["delta"] - (value(x) - value(ps["A"]["mask"]))) < 1e-7
                            p.update(
                                ref=refs[m]["refs"][o],
                                metrics=ev["metrics"][str(x)],
                                paired=diff,
                                regret=effects[f"ref/{x}"],
                                retrospective=max(map(value, p["ids"])) - value(x),
                            )
                            assert abs(p["regret"]["delta"] - (value(refs[m]["refs"][o]) - value(x))) < 1e-7
            d["folds"].append(dict(selected=selected, reference=refs, final=final))
        cases.append(d)
    return cases


def records(data):
    rows = []
    for d in data:
        for f, fold in enumerate(d["folds"]):
            for m, runs in fold["selected"].items():
                for k, run in runs.items():
                    for o, ps in run["rows"].items():
                        for name, p in ps.items():
                            ev = p["metrics"][o + "_ev"]
                            rows.append(
                                dict(
                                    i=d["run"],
                                    f=f,
                                    m=m,
                                    k=int(k),
                                    o=o,
                                    name=name,
                                    ev=ev,
                                    delta=p["paired"]["delta"],
                                    loss=p["regret"]["delta"],
                                    optimism=p["valid"] - ev,
                                    added=(p["valid"] - ev)
                                    - (ps["A"]["valid"] - ps["A"]["metrics"][o + "_ev"]),
                                    size=len(p["ids"]),
                                    search=p["generation"] + p["scoring"] + p["retention"],
                                    **p,
                                )
                            )
    return rows


def group(rows, key):
    result = defaultdict(list)
    for r in rows:
        result[key(r)].append(r)
    return result


def avg(rs, k):
    return mean(r[k] for r in rs)


def summary(rs):
    d = [r["delta"] for r in rs]
    loss = [r["loss"] for r in rs]
    return [
        len(rs),
        avg(rs, "ev"),
        mean(d),
        100 * mean(d) / (avg(rs, "ev") - mean(d)),
        median(d),
        mean(x > 0 for x in d),
        mean(x < -5 for x in d),
        mean(loss),
        median(loss),
        float(np.percentile(loss, 90)),
        max(loss),
        sum(v < 0 for v in loss),
        sum(v == 0 for v in loss),
        *(sum(x > t for x in loss) for t in T),
    ]


def stability(rs):
    counts = Counter(r["mask"] for r in rs)
    pairs = list(combinations(rs, 2))
    return [
        len(counts),
        max(counts.values()) / len(rs),
        mean(a["mask"] != b["mask"] for a, b in pairs),
        mean((a["mask"] ^ b["mask"]).bit_count() for a, b in pairs),
        mean(abs(a["ev"] - b["ev"]) for a, b in pairs),
    ]


def paired(rs, data, switch=False):
    # Each case and stream block has independent final draws. Repetitions within it share draws.
    items = []
    for (i, f, m, o, name), subset in group(
        rs, lambda r: (r["i"], r["f"], r["m"], r["o"], r["name"])
    ).items():
        case = next(d for d in data if d["run"] == i)
        effect = case["folds"][f]["final"][m]["effects"][o][("switch/" if switch else "mean/") + name]
        items.append((len(subset) / len(rs), effect))
    delta = sum(w * e["delta"] for w, e in items)
    half = 1.96 * sqrt(sum((w * e["se"]) ** 2 for w, e in items))
    if not switch:
        assert abs(delta - avg(rs, "delta")) < 1e-7
    return f"{delta:+.3f} [{delta-half:+.3f}, {delta+half:+.3f}]"


def fmt(v):
    return f"{v:.4f}" if isinstance(v, float) else str(v)


def interval(v):
    return f"{v['delta']:+.3f} [{v['lo']:+.3f}, {v['hi']:+.3f}]"


def main_rows(rows):
    return [r for r in rows if r["o"] == "total" and "@" not in r["name"] and not r["name"].startswith("E")]


def report(data, rows, findings):
    out = ["# A3 · Candidate consolidation · private", findings]
    say = out.append

    def table(header, items):
        lines = [header.split("|")]
        lines.append(["---"] * len(lines[0]))
        for item in items:
            assert len(lines[0]) == len(item), (header, len(item))
            lines.append(item)
        say("\n".join("| " + " | ".join(map(fmt, line)) + " |" for line in lines))

    say("## Methodology")
    say(
        "All seven A1/A2 frozen situations retained original cutoffs, game order, prices, field, future assumptions and benchmarks. Legacy M1 and Pooled-history M2 each use 10 independent repetitions per case, 20 for run 4. Total expected payout is primary. Weekly and season payout use run 4 only. No probability objectives. All entrants share the same NFL outcomes per draw."
    )
    say(
        "A retains the single 20k winner. C3/5/10/20 keep that many ranked slates from A. C5+ adds production benchmarks including saved picks. B2 and B4 retain one winner from each independent 10k or 5k block. D2 and D4 retain three per block. E50 uses one 50k search on runs 4/5/7. E30 adds an intermediate budget on run 7. Larger budgets beyond the production cap are excluded. No minimum-distance filter. Rankings use production packed batches of 64 and stable ascending mask ties."
    )
    say(
        "Models share streams. Each repetition uses fresh disjoint search blocks, then independent common validation draws across deduplicated policies. Highest validation mean wins with smallest mask on ties. A and E bypass validation. Their validation scores are diagnostic only. Default validation is 50k, with @25 and @100 nested checks on runs 4, 7 and 16. Scores from unrelated search blocks never determine a combined ranking."
    )
    say(
        "Each case has two blocks. The last two repetitions use separate reference and final draws for a replication check of prespecified C5. All other methods are exploratory. Each block pools both models’ generated candidates, eligible A2 search candidates and benchmarks for that objective. Each model independently ranks this union on 100k reference draws. The validation winners and reference are fixed before 100k common final draws. Regret is final reference minus policy. Negative values are retained. This empirical reference can lose."
    )
    say(
        "Seeds = 300000000 + run × 1000000 + stage × 100000 + index × 1000 + block. Stage 0 search, 1 validation, 2 reference, 3 final, 4 timing pilot. Index is repetition for search and validation or fold for reference and final. JSON includes stream IDs and all scores. Bit zero is the first listed game, with one indicating the underdog."
    )
    say("## Main comparison · total payout")
    say(
        "80 decisions per row, including replication. Run 4 contributes 20. Δ = policy minus A in payout units. Paired 95% normal limits aggregate policy differences on each common draw before combining independent case and fold variances. These measure final Monte Carlo noise conditional on selected policies. They omit variation across training seeds, cases and models. Runtime is per decision in seconds."
    )
    main = main_rows(rows)
    by = lambda r: (r["m"], r["name"])
    table(
        "Model|Method|Draws|Unique pool mean|Validation n|Δ [95%]|Mean regret|P90|Search s|Validation s|Total s",
        [
            (
                *key,
                20000,
                avg(rs, "size"),
                rs[0]["budget"],
                paired(rs, data),
                avg(rs, "loss"),
                summary(rs)[9],
                avg(rs, "search"),
                avg(rs, "validation"),
                avg(rs, "seconds"),
            )
            for key, rs in group(main, by).items()
        ],
    )
    say("## Economic tail risk")
    say(
        "Shares are fractions. Material downside is Δ below −5 units. Tail columns count regrets above each exploratory threshold. Δ% divides mean Δ by mean baseline EV. Max and percentiles describe observed estimates."
    )
    head = "n|EV|Mean Δ|Δ%|Median Δ|Positive|Below −5|Mean regret|Median|P90|Max|Negative|Zero|>5|>10|>25|>50"
    table("Model|Method|" + head, [(*key, *summary(rs)) for key, rs in group(main, by).items()])
    say("### Historical variation")
    table(
        "Run|Model|Method|Paired Δ [95%]|" + head,
        [
            (*key, paired(rs, data), *summary(rs))
            for key, rs in group(main, lambda r: (r["i"], *by(r))).items()
        ],
    )
    say("## Measured cost and larger single searches")
    say(
        "Each method pays for scenario generation and exhaustive scoring of its own blocks. Shared work is charged once per standalone policy. Top-K methods also pay for sorting the score vector. The observer collecting batch means is common. Validation cost includes measured generation plus time scoring each unique mask in the pool. Other candidates and final reporting draws are excluded. Deduplication and selection are timed separately. Concurrent timing and shared batch caching make these estimates approximate."
    )
    table(
        "Model|Method|Generate|Score|Retain|Dedup µs|Validation|Select µs|Total",
        [
            (
                *key,
                avg(rs, "generation"),
                avg(rs, "scoring"),
                avg(rs, "retention"),
                1e6 * avg(rs, "dedup"),
                avg(rs, "validation"),
                1e6 * avg(rs, "selection"),
                avg(rs, "seconds"),
            )
            for key, rs in group(main, by).items()
        ],
    )
    say(
        "Compare within run. The nearest observed monolithic cost can still be far away. A and E have zero validation cost. The three smaller cases alone support E50."
    )
    sub = [r for r in rows if r["i"] in (4, 5, 7) and r["o"] == "total" and "@" not in r["name"]]
    table(
        "Run|Model|Method|Seconds|Δ vs A|Mean regret|P90|Closest single|Cost ratio|EV vs closest",
        [
            (
                *key,
                avg(rs, "seconds"),
                paired(rs, data),
                avg(rs, "loss"),
                summary(rs)[9],
                name,
                avg(rs, "seconds") / avg(other, "seconds"),
                avg(rs, "ev") - avg(other, "ev"),
            )
            for (i, m), block in group(sub, lambda r: (r["i"], r["m"])).items()
            for key, rs in group(block, lambda r: (i, m, r["name"])).items()
            for name, other in [
                min(
                    group([r for r in block if r["name"][0] in "AE"], lambda r: r["name"]).items(),
                    key=lambda pair: abs(avg(pair[1], "seconds") - avg(rs, "seconds")),
                )
            ]
        ],
    )
    say("## Candidate generation, diversity and selection optimism")
    say(
        "Mean counts before and after deduplication, pairwise distance among unique candidates (zero for singletons), duplicate block winners and objective ranges. Fit range across independent blocks mixes sample noise with quality. Validation optimism is winning validation minus final EV. Excess subtracts the same gap for A. Hindsight gap is the highest final point estimate in the pool minus selected EV. It is upward biased and never used for selection. Ref present measures generation coverage. Chosen measures reference hits."
    )

    def diagnostics(rs):
        return [
            *[
                avg(rs, k)
                for k in (
                    "raw",
                    "size",
                    "hamming",
                    "duplicates",
                    "spread",
                    "range",
                    "optimism",
                    "added",
                    "retrospective",
                )
            ],
            mean(r["ref"] in r["ids"] for r in rs),
            mean(r["ref"] == r["mask"] for r in rs),
        ]

    dh = "Raw|Unique|Hamming|Repeated winners|Fit span|Validation span|Optimism|Excess|Hindsight gap|Ref present|Chosen"
    table("Model|Method|" + dh, [(*key, *diagnostics(rs)) for key, rs in group(main, by).items()])
    say("## Validation precision and pool size")
    val = [r for r in rows if r["i"] in (4, 7, 16) and r["budget"] and r["o"] == "total"]
    table(
        "Model|Method|Validation n|Δ [95%]|Mean regret|P90|Seconds|" + dh,
        [
            (*key, paired(rs, data), avg(rs, "loss"), summary(rs)[9], avg(rs, "seconds"), *diagnostics(rs))
            for key, rs in group(val, lambda r: (r["m"], r["name"].split("@")[0], r["budget"])).items()
        ],
    )
    say("## Stability across repetitions")
    table(
        "Run|Model|Method|Distinct|Mode share|Disagreement|Mean flips|Mean absolute EV gap|Optimism|Hindsight gap",
        [
            (*key, *stability(rs), avg(rs, "optimism"), avg(rs, "retrospective"))
            for key, rs in group(main, lambda r: (r["i"], *by(r))).items()
        ],
    )
    say("## Opponent sensitivity and replication")
    say(
        "Switch = M2-selected policy minus M1-selected policy in the named environment. The last two repetitions were held apart for C5, with fresh reference and final streams. Other split contrasts are descriptive."
    )
    table(
        "World|Method|Switch [95%]|Development Δ|Replication Δ|Cases with positive mean Δ",
        [
            (
                *key,
                paired(rs, data, True),
                *[paired([r for r in rs if r["f"] == f], data) for f in (0, 1)],
                sum(avg(z, "delta") > 0 for z in group(rs, lambda r: r["i"]).values()),
            )
            for key, rs in group(main, by).items()
        ],
    )
    say("## Secondary payout goals · run 4")
    table(
        "Goal|Model|Method|Δ [95%]|" + head,
        [
            (*key, paired(rs, data), *summary(rs))
            for key, rs in group(
                [r for r in rows if r["o"] != "total" and "@" not in r["name"]], lambda r: (r["o"], *by(r))
            ).items()
        ],
    )
    say("## Individual total payout comparisons")
    say(
        "Main 50k comparisons and unvalidated single winners. Final EV, paired difference and empirical regret with 95% MC intervals. The JSON also gives all component EVs, expected weekly points, first and prize probabilities, optimization scores, validation scores and supplementary policies."
    )
    for d in data:
        say(f"### Run {d['run']} · W{d['week']} · {d['at']}")
        say("Mask order · " + " ".join(a + "/" + b for a, b in d["games"]))
        table(
            "Model|Rep|Method|Mask|Pool|Final EV|Δ [95%]|Regret [95%]|Seconds",
            [
                (
                    r["m"],
                    r["k"],
                    r["name"],
                    r["mask"],
                    r["size"],
                    r["ev"],
                    interval(r["paired"]),
                    interval(r["regret"]),
                    r["seconds"],
                )
                for r in rows
                if r["i"] == d["run"] and r["o"] == "total" and "@" not in r["name"]
            ],
        )
    return "\n\n".join(out) + "\n"


def findings(data, rows):
    main = main_rows(rows)
    out = [
        "## Executive summary",
        "Recommendation C · Authorize an optional top-ten validation mode for total expected payout, "
        "with one 20k exhaustive search and a fresh 50k validation sample. Keep the current baseline available. "
        "The reason is a reduction in expensive misses across both models. The median improvement was zero "
        "and the mean advantage was about 0.1% of expected payout. The evidence does not warrant changing "
        "the default or the opponent model. Keep reporting evaluation independent of validation.",
    ]

    def subset(m, name):
        return [r for r in main if r["m"] == m and r["name"] == name]

    for m in MODELS:
        groups = group([r for r in main if r["m"] == m], lambda r: r["name"])
        winner = max(groups, key=lambda name: avg(groups[name], "delta"))
        rs = groups[winner]
        a = groups["A"]
        out.append(
            f"{m} · {winner} had the highest observed mean among equal-search methods. "
            f"Paired payout Δ {paired(rs,data)} vs A. Mean decision time {avg(rs,'seconds'):.2f} s vs "
            f"{avg(a,'seconds'):.2f} s. Mean regret moved from {avg(a,'loss'):.2f} to {avg(rs,'loss'):.2f}, "
            f"P90 from {summary(a)[9]:.2f} to {summary(rs)[9]:.2f}, and counts above 10 units from "
            f"{summary(a)[14]} to {summary(rs)[14]} of 80. Ranking the observed results is exploratory."
        )
        c = groups["C5"]
        out.append(
            f"{m} · Prespecified C5 replication on 14 fresh repetitions · {paired([r for r in c if r['f']],data)}. "
            f"Adding benchmarks changed {sum(x['mask']!=y['mask'] for x,y in zip(c,groups['C5+']))} of 80 choices."
        )
    out.append("## Production implications")
    for m in MODELS:
        c = subset(m, "C10")
        a = subset(m, "A")
        out.append(
            f"{m} · C10 gained {paired(c,data)} units with positive mean estimates in "
            f"{sum(avg(v,'delta')>0 for v in group(c,lambda r:r['i']).values())}/7 cases. "
            f"Regrets over ten fell from {summary(a)[14]} to {summary(c)[14]} per 80 decisions. "
            f"{summary(c)[5]:.1%} had positive estimates and {summary(c)[6]:.1%} lost more than five units. "
            f"Time rose from {avg(a,'seconds'):.2f} to {avg(c,'seconds'):.2f} seconds. "
            f"C20 added {avg(subset(m,'C20'),'delta')-avg(c,'delta'):+.2f} more units. "
            f"C10 included the empirical reference {mean(r['ref'] in r['ids'] for r in c):.1%} of the time "
            f"and selected it {mean(r['ref']==r['mask'] for r in c):.1%}. "
            f"Validation optimism relative to A was {avg(c,'added'):+.2f} units."
        )

        def small(name):
            return [
                r
                for r in rows
                if r["o"] == "total" and r["m"] == m and r["i"] in (4, 5, 7) and r["name"] == name
            ]

        out.append(
            f"{m} · Matched smaller cases, 40 repetitions. "
            + " ".join(
                f"{name} gained {avg(small(name),'delta'):+.2f} units in {avg(small(name),'seconds'):.2f} s."
                for name in ("C10", "D2", "E50")
            )
        )
    out.extend(
        [
            "The hybrid D2 and C20 are competitive. Their small mean advantages over C10 vary by model. "
            "C10 keeps one full search, captures most of the observed mean benefit and had only one "
            "regret above ten per model. Splitting into four searches with one winner each increased diversity "
            "without a dependable economic return. Benchmark inclusion did not change any C5 decision.",
            "On the validation subset, moving C10 from 50k to 100k added about eight seconds and gained "
            "roughly one unit or less under either model. The 25k to 50k gains were mixed. Pool size and "
            "validation precision are exploratory choices. C5 alone had a prespecified replication check. "
            "Positive replication for C5 supports the general approach without establishing an optimal K.",
            "C10 cross-model shifts were smaller than baseline mean regret. After consolidation the remaining "
            "regret and model effects are small enough that reference uncertainty matters. Defer model choice "
            "to A4. Independent future decisions are needed to judge real-world benefits.",
            "The primary run took 30 min 24 s for search and 14 min 14 s for validation, reference selection "
            "and final scoring. Peak observed individual worker RSS was 354 MiB rounded up. Aggregate RSS "
            "was not instrumented. Reproduction commands and cache assumptions are in research/A3.md.",
        ]
    )
    out.append("## Representative total-payout cases")
    out.append(
        "Extremes illustrate mechanisms and are selected retrospectively. Each interval is for the named policy versus A. They have no adjustment for examining many comparisons."
    )

    def example(label, r, extra=""):
        out.append(
            f"{label} · run {r['i']}, {r['m']}, repetition {r['k']}, {r['name']}. "
            f"Δ {interval(r['paired'])}. {extra}"
        )

    options = [r for r in main if r["budget"] and r["delta"]]
    example("Largest gain", max(options, key=lambda r: r["delta"]))
    example("Largest loss", min(options, key=lambda r: r["delta"]))
    example(
        "Smallest nonzero point difference",
        min(options, key=lambda r: abs(r["delta"])),
        "A small estimate does not establish equivalence.",
    )
    miss = max(options, key=lambda r: r["retrospective"])
    example(
        "Missed opportunity",
        miss,
        f"The best final estimate in this pool exceeded the selected policy by {miss['retrospective']:.2f} units. This diagnostic includes final-sample noise.",
    )
    for (i, m, k), rs in group(
        [r for r in rows if r["o"] == "total" and "@" not in r["name"]], lambda r: (r["i"], r["m"], r["k"])
    ).items():
        ps = {r["name"]: r for r in rs}
        if "E50" in ps and ps["E50"]["delta"] > 0 and ps["E50"]["ev"] > ps["C5"]["ev"]:
            example(
                "Larger single search",
                ps["E50"],
                f"It beat C5 by {ps['E50']['ev']-ps['C5']['ev']:.2f} on final estimates.",
            )
            break
    for x, y in zip(subset("M1", "C5"), subset("M1", "B4")):
        if x["ev"] > y["ev"] + 5:
            example(
                "Top five versus independent winners",
                x,
                f"It beat B4 by {x['ev']-y['ev']:.2f} on final estimates.",
            )
            break
    out.append("## Limitations")
    out.append(
        "The historical cases share games and participants and informed A1 and A2. Validation and the empirical reference each involve noisy maxima. Negative regret can reflect a weak reference or final sampling error. Neither evaluation world is known to be true. Replication uses new simulated draws for familiar cases. Prospective confirmation would require future data. No forecasting model was tuned or promoted."
    )
    return "\n\n".join(out)


def main():
    from .a3_charts import charts

    data = assemble()
    rows = records(data)
    save(
        ROOT / "candidate-consolidation-results.json",
        dict(cases=data, pilot={i: read(f"pilot-{i}.json") for i in (4, 7, 16)}),
    )
    atomic_write(BASE.with_suffix(".md"), report(data, rows, findings(data, rows)), replace=True)
    atomic_write(BASE.with_suffix(".html"), charts(rows), replace=True)


if __name__ == "__main__":
    main()
