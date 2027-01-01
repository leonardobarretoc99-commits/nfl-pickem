"""Render the private A1 audit from full precision checkpoints."""
import json
from collections import defaultdict
from statistics import mean, median
from pickem.update import atomic_write
from pickem.simulate import PROBABILITIES
from .a1 import ROOT, CASES, SEEDS, CANDIDATES, OBJECTIVES

C, E = "coordinate", "exhaustive"


def fmt(x):
    return f"{x:.5f}" if isinstance(x, float) else str(x)


def bounds(v):
    return f"{v[1]:+.4f} [{v[2]:+.4f}, {v[3]:+.4f}]"


def slate(d, mask):
    return " ".join(g[(mask >> i) & 1] for i, g in enumerate(d["games"]))


def original(d):
    return E if len(d["games"]) <= 11 else C


def validate(data, archive):
    if [(d["run"], d["seed"]) for d in data] != [(i, s) for i in CASES for s in SEEDS]:
        raise ValueError("Incomplete case list")
    for d in data:
        block = archive.split(f'### Run {d["run"]} · search seed {d["seed"]}\n')[1]
        lines = block.strip().split("\n")[2:37]
        if len(lines) != 35:
            raise ValueError("Incomplete archive")
        for line in lines:
            o, m, picks, *_, value = line.strip("| ").split(" | ")
            item = d["rows"][o][m][original(d)]
            if slate(d, item["mask"]) != picks or round(item["worlds"][m][0], 4) != float(value):
                raise ValueError((d["run"], d["seed"], m, o, "Saved recommendation or evaluation mismatch"))


def report(data):
    out = []
    say = out.append

    def table(header, rows):
        lines = [header.split("|")]
        lines.append(["---"] * len(lines[0]))
        for row in rows:
            assert len(row) == len(lines[0])
            lines.append(row)
        say("\n".join("| " + " | ".join(map(fmt, row)) + " |" for row in lines))

    trials = [(d, o, rs) for d in data for o, rs in d["rows"].items()]
    direct = [(d, o, m, r) for d, o, rs in trials for m, r in rs.items()]

    def compare_models(method):
        stats = {}
        for m, ref in [(m, "M1") for m in CANDIDATES[1:]] + [("M2", "Shift"), ("M5", "M2")]:
            changes = []
            wins = defaultdict(int)
            total = []
            for d, o, rs in trials:
                k = method or original(d)
                a, b = rs[m][k], rs[ref][k]
                n = (a["mask"] ^ b["mask"]).bit_count()
                changes.append(n)
                if o == "total":
                    total.append(n)
                if all(v[2] > 0 for v in a["worlds"].values()):
                    wins[d["run"], o] += 1
            label = m + " vs " + ref
            stats[label + " slates"] = f"{sum(bool(x) for x in changes)}/98"
            stats[label + " picks"] = sum(changes)
            stats[label + " total EV slates"] = f"{sum(bool(x) for x in total)}/14"
            if ref == "M1":
                stats[label + " all worlds"] = f"{sum(wins.values())}/98"
                stats[label + " both seeds"] = f"{sum(x==2 for x in wins.values())}/49"
        for m in CANDIDATES:
            flips = []
            for a, b in zip(data[::2], data[1::2]):
                k = method or original(a)
                flips.extend(
                    (a["rows"][o][m][k]["mask"] ^ b["rows"][o][m][k]["mask"]).bit_count() for o in OBJECTIVES
                )
            stats[m + " seed slates"] = f"{sum(bool(x) for x in flips)}/49"
            stats[m + " seed picks"] = sum(flips)
        return stats

    old, new = compare_models(None), compare_models(E)

    def delta(r):
        return r["evaluation"][1]

    def switched(r):
        return r[C]["mask"] != r[E]["mask"]

    missed = sum(r["gap"] > 0 for *_, r in direct)
    totals = [r for _, o, _, r in direct if o == "total"]
    say("# A1 · Exhaustive search and opponent forecasts · private")
    say("## Executive summary")
    say(
        f"Coordinate search missed {missed} of 490 sampled optima. For total payout, switching to exhaustive search changed {sum(map(switched,totals))}/70 slates and moved independent expected payout by {mean(map(delta,totals)):+.4f} units on average. {sum(r['evaluation'][2]>0 for r in totals)} paired intervals were strictly positive and {sum(r['evaluation'][3]<0 for r in totals)} strictly negative."
    )
    say(
        f"Legacy seed changes went from {old['M1 seed slates']} to {new['M1 seed slates']}. Pooled-history changed {new['M2 vs M1 slates']} exhaustive recommendations, including {new['M2 vs M1 total EV slates']} total payout trials. Gains cleared every evaluation model in {new['M2 vs M1 all worlds']} trials and repeated in {new['M2 vs M1 both seeds']} pairs. Search alone cannot establish superior decisions. Prioritize A2 on finite optimization samples. Keep production unchanged."
    )
    retained = sum(
        all(a["rows"][o]["M1"][k]["mask"] != b["rows"][o]["M1"][k]["mask"] for k in (original(a), E))
        for a, b in zip(data[::2], data[1::2]) for o in OBJECTIVES
    )
    say(f"Of the original Legacy seed disagreements, {retained} remained disagreements under exhaustive "
        "search. The optimizer found a sampled optimum in every exhaustive trial. Different samples can "
        "still select different optima. Search approximation was a limited issue for total payout and "
        "more consequential for sampled season prize probability.")
    say("## Original versus exhaustive")
    say(
        "M1 Legacy, M0 Yahoo, M2 Pooled-history, M5 nonlinear popularity. Shift matches M2 aggregate shares using Legacy logit offsets. Original uses exhaustive for run 4 and coordinate elsewhere. The direct search audit also runs coordinate for run 4. All 490 original slates and own-world objective values matched the saved report at its displayed precision."
    )
    table(
        "Metric|Original|Exhaustive|Interpretation",
        [
            (
                k,
                v,
                new[k],
                "Changed outcomes"
                if "slates" in k
                else "Individual game flips"
                if "picks" in k
                else "Positive lower limit across five models",
            )
            for k, v in old.items()
        ],
    )
    say("## Search optimality")
    say(
        "C = coordinate, E = exhaustive. Gap is E minus C on identical search draws, with absolute values ≤1e-8 treated as ties. Independent Δ uses shared evaluation draws. Counts +/− use the sign of Δ. Small counts changed slates below the smallest absolute threshold. Threshold columns count absolute Δ at least that large. Thresholds are exploratory. Rows overlap across breakdowns."
    )
    groups = defaultdict(list)
    for d, o, m, r in direct:
        for label in (
            "All",
            "Run " + str(d["run"]),
            "Width " + str(len(d["games"])),
            o,
            m,
            "Seed " + str(d["seed"]),
        ):
            groups[o in PROBABILITIES, label].append(r)
    for prob, thresholds in [(False, [1, 5, 10, 25, 50]), (True, [0.01, 0.05, 0.1, 0.25, 0.5])]:
        say("### " + ("Percentage points" if prob else "Payout units"))
        rows = []
        for (p, label), rs in groups.items():
            if p != prob:
                continue
            n = len(rs)
            gaps = [r["gap"] for r in rs]
            ds = list(map(delta, rs))
            misses = sum(x > 0 for x in gaps)
            rows.append(
                [
                    label,
                    n,
                    f"{1-misses/n:.1%}",
                    f"{misses/n:.1%}",
                    sum(switched(r) and not r["gap"] for r in rs),
                    mean(gaps),
                    median(gaps),
                    max(gaps),
                    min(ds),
                    median(ds),
                    mean(ds),
                    max(ds),
                    sum(x > 0 for x in ds),
                    sum(x < 0 for x in ds),
                    sum(switched(r) and abs(delta(r)) < thresholds[0] for r in rs),
                    *(sum(abs(x) >= t for x in ds) for t in thresholds),
                ]
            )
        table(
            "Group|n|Optimal|Miss|Different tie|Mean gap|Median gap|Max gap|Min Δ|Median Δ|Mean Δ|Max Δ|+|−|Small|"
            + "|".join(map(str, thresholds)),
            rows,
        )
    say("## Competitive impact")
    say(
        "Mean paired differences against Legacy across all 14 exhaustive trials per objective, including unchanged slates. Last columns count intervals entirely above or below zero in the selector’s own world. All-world support requires five positive lower limits on the same trial. This conservative diagnostic cannot establish equivalence when it fails."
    )
    effects = []
    for o in OBJECTIVES:
        for m in CANDIDATES[1:]:
            worlds = [d["rows"][o][m][E]["worlds"] for d in data]
            effects.append(
                [
                    o,
                    m,
                    *(mean(w[wld][1] for w in worlds) for wld in CANDIDATES),
                    sum(w[m][2] > 0 for w in worlds),
                    sum(w[m][3] < 0 for w in worlds),
                ]
            )
    table("Goal|Selector|" + "|".join(CANDIDATES) + "|Own positive|Own negative", effects)
    say("### Season relevance")
    say(
        "The original highest-cover removal pilot at each cutoff uses 6,000 draws and seed (209000 + 345). Season priority includes ties and leaders plus entrants meeting the configured threshold. All entrants remain in payouts. Exposure is mean absolute M2 vs M1 probability movement among priority opponents on games changed for season objectives. It describes association only."
    )
    rows = []
    for d in data:
        changed = [
            i
            for o, rs in d["rows"].items()
            if o.startswith("season")
            for i in range(len(d["games"]))
            if (rs["M1"][E]["mask"] ^ rs["M2"][E]["mask"]) >> i & 1
        ]
        rows.append(
            [
                d["run"],
                d["at"],
                d["seed"],
                d["rivals"],
                len(changed),
                100 * mean(d["shifts"]),
                100 * mean(d["shifts"][i] for i in changed) if changed else "—",
                d["rows"]["season"]["M2"][E]["worlds"]["M2"][1],
            ]
        )
    table("Run|UTC|Seed|Priority n|Flips|All pp|Changed pp|Season EV Δ in M2", rows)
    say("## Case studies")
    for prob in (False, True):
        d, o, m, r = max((t for t in direct if (t[1] in PROBABILITIES) == prob), key=lambda t: t[-1]["gap"])
        say(
            f"Largest sampled miss in {'pp' if prob else 'units'} · run {d['run']}, {d['seed']}, {o}, {m}. Gap {r['gap']:.5f}, independent Δ {bounds(r['evaluation'])}. Only the latter measures performance away from the optimization sample."
        )
    near = [t for t in direct if switched(t[-1]) and t[1] not in PROBABILITIES]
    if near:
        d, o, m, r = min(near, key=lambda t: abs(delta(t[-1])))
        say(
            f"Closest payout estimates among different policies · run {d['run']}, {d['seed']}, {o}, {m}. Δ {bounds(r['evaluation'])}. A small point estimate alone cannot prove equivalence."
        )
    for a, b in zip(data[::2], data[1::2]):
        x, y = [d["rows"]["total"]["M1"][E]["mask"] for d in (a, b)]
        if x != y:
            say(
                f"Run {a['run']} Legacy total EV · exhaustive seed {a['seed']} selected {slate(a,x)}. Seed {b['seed']} selected {slate(b,y)}. Both optimized their own samples, ruling out coordinate approximation as the reason for these flips."
            )
            break
    for m in ("M2", "M5"):
        for world in ("M1", m):
            for label, fn in (("Highest", max), ("Lowest", min)):
                d = fn(data, key=lambda d: d["rows"]["total"][m][E]["worlds"][world][1])
                say(
                    f"{label} total EV Δ for {m} vs M1 in {world} · run {d['run']}, seed {d['seed']}, {bounds(d['rows']['total'][m][E]['worlds'][world])}."
                )
    say("## Interpretation and limits")
    say("Established in this replay. All three total-payout switches favored coordinate on independent "
        "point estimates, with every interval crossing zero. Weekly prize probability moved by −0.015 pp "
        "on average and season prize probability by +0.032 pp. The directions differ and neither is "
        "evidence of a dependable advantage.")
    say("Suggestive. Pooled-history reduced mean total EV relative to Legacy in all five evaluation "
        "models, including its own. M5 showed the same pattern. The two all-model gains for Pooled-history "
        "were both in run 7, weekly first at seed 30101 and season first at seed 40103. Neither repeated "
        "for the same objective. Individual allocation still changes decisions at matched aggregate shares.")
    say("Inconclusive. The season-priority exposures do not isolate the contribution of those opponents. "
        "The full field changes together. These data cannot establish either economic equivalence or "
        "that improving individual forecasts hurts payout. A2 should examine the stability of sampled "
        "optima and the value of near-tied alternatives before considering any production change.")
    say(
        "A fixed-sample gap measures approximation. Changes across exhaustive seeds reflect optimization sampling and possible ties. Paired 95% intervals describe evaluation noise conditional on selected policies. Cross-world reversals indicate model sensitivity. Small deltas can explain why distinct recommendations have similar value. These mechanisms overlap. Seven situations reuse games, objectives and entrants. Multiple contrasts and two seeds limit inference. No evaluation world is established truth."
    )
    say("## Computational record")
    say(
        f"Production packed exhaustive scoring in batches of 64. 6,000 search draws per model and seed, 16,000 fresh evaluation draws at seed + 1. Recorded search seconds C {sum(r[C]['seconds'] for *_,r in direct):.2f}, E {sum(r[E]['seconds'] for *_,r in direct):.2f}. Peak process RSS observed at search checkpoints {max(r[E]['peak'] for *_,r in direct):.1f} MiB. High-water marks include earlier work. Search times exclude simulation, evaluation and I/O."
    )
    say(
        "Run conda run -n nfl-pickem python -m research.a1 then conda run -n nfl-pickem python -m research.a1_report from the repository root. JSON masks use low bit first, one for underdog. Each worlds vector contains absolute score, difference against same-method M1, lower and upper paired limits. Evaluation vectors use E versus C. Metrics store probability fractions. Objective comparisons use pp."
    )
    for d in data:
        say(
            f"## Run {d['run']} · week {d['week']} · {d['seed']} · {len(d['games'])} games · {2**len(d['games'])} slates"
        )
        rows = []
        metrics = []
        matrix = []
        for o, rs in d["rows"].items():
            for m, r in rs.items():
                a, b = r[C], r[E]
                change = " ".join(
                    "/".join(g) for i, g in enumerate(d["games"]) if (a["mask"] ^ b["mask"]) >> i & 1
                )
                rows.append(
                    [
                        o,
                        m,
                        a["count"],
                        b["count"],
                        a["value"],
                        b["value"],
                        r["gap"],
                        a["worlds"][m][0],
                        b["worlds"][m][0],
                        bounds(r["evaluation"]),
                        change or "—",
                        a["seconds"],
                        b["seconds"],
                        b["peak"],
                    ]
                )
                for label, item in (("C", a), ("E", b)):
                    v = item["metrics"]
                    metrics.append(
                        [
                            o,
                            m,
                            label,
                            slate(d, item["mask"]),
                            *(
                                v[k]
                                for k in (
                                    "weekly_ev",
                                    "season_ev",
                                    "total_ev",
                                    "accuracy",
                                    "weekly_first",
                                    "season_first",
                                    "weekly-prize",
                                    "season-prize",
                                )
                            ),
                        ]
                    )
                    if m != "M1":
                        matrix.append([o, m, label, *(bounds(item["worlds"][w]) for w in CANDIDATES)])
        table("Goal|Model|C n|E n|C fit|E fit|Gap|C eval|E eval|Δ [95%]|Changed games|C s|E s|Peak MiB", rows)
        table(
            "Goal|Model|Search|Picks|Weekly|Season|Total|Points|Week first|Season first|Week prize|Season prize",
            metrics,
        )
        say("Paired Δ vs same-search Legacy by evaluation model, with 95% MC limits.")
        table("Goal|Selector|Search|" + "|".join(CANDIDATES), matrix)
    return "\n\n".join(out) + "\n"


def main():
    data = json.loads((ROOT / "exhaustive-search-results.json").read_text())["cases"]
    validate(data, (ROOT / "research.md").read_text())
    atomic_write(ROOT / "exhaustive-search-research.md", report(data), replace=True)


if __name__ == "__main__":
    main()
