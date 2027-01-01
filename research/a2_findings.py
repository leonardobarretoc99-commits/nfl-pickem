"""Interpret the fixed A2 study with live numerical summaries from the checkpoints."""
from statistics import mean, median
from .a2_report import aggregate, interval


def findings(data):
    groups = [g for d in data for g in d["groups"] if g["goal"] == "total"]
    rows = {(r[0], r[1]): r for r in aggregate(groups)}
    matched = {(r[0], r[1]): r for r in aggregate([g for g in groups if g["run"] in (4, 5, 7)])}

    def at(n, m="M1"):
        return rows[m, n]

    def select(n, m="M1"):
        return [g for g in groups if g["model"] == m and g["n"] == n]

    def change(n):
        return sum(a["regret"][0] > b["regret"][0] for a, b in zip(select(6000), select(n)))

    def near(n):
        return sum(g["within"][2] for g in select(n))

    def pool(d):
        scores = d["evaluation"]["M1"]["rows"]["total"]["scores"]
        return sum(abs(v["regret"]) <= 5 for v in scores.values()) - 1, len(scores) - 1

    def precision(n):
        return [ev["rows"]["total"]["precision"][str(n)] for d in data for ev in d["evaluation"].values()]

    def support(n):
        p = precision(n)
        return ", ".join(f"{sum(2.8*v['se']<=t for v in p)}/{len(p)}" for t in (5, 10, 25, 50))

    def width(n):
        return median(3.92 * v["se"] for v in precision(n))

    def cross(m, n):
        return [d["evaluation"][m]["contrasts"][f"M2-{n}-legacy"]["regret"] for d in data]

    a, b, c = map(at, (6000, 12000, 20000))
    full = data[0]["evaluation"]["M1"]["rows"]["full"]["scores"]

    def inside(t):
        return sum(abs(v["regret"]) <= t for v in full.values()) - 1

    low = min(select(20000), key=lambda g: g["economic"])
    high = max(select(6000), key=lambda g: g["economic"])
    lines = [
        "## Executive summary",
        f"Under Legacy, 6k → 20k optimization draws lowered mean total payout regret from {a[8]:.2f} to {c[8]:.2f} units and the 90th percentile from {a[10]:.2f} to {c[10]:.2f}. Mean regret improved in {change(20000)}/7 cases. Across 80 repetitions, {80-near(6000)} at 6k and {80-near(20000)} at 20k trailed the reference by more than 10 units on final point estimates.",
        f"At 20k, {c[5]:.1%} of seed pairs still differed on average across cases. Mean absolute payout distance fell from {a[7]:.2f} to {c[7]:.2f} units. The distinct Legacy pools contained {sum(pool(d)[0] for d in data)} of {sum(pool(d)[1] for d in data)} nonreference candidates within ±5 units. The evidence supports testing consolidation in A3 while retaining a separate final evaluation.",
        "Use 20k optimization draws for consequential decisions and 100k paired evaluation draws for comparisons when time permits. Consider 12k search and 50k evaluation for quicker screening. Reserve 250k or a variance-based fixed design for close comparisons. These are research recommendations only.",
        "## Budget interpretation",
        f"Legacy 12k mean regret was {b[8]:.2f}. Moving from 12k to 20k cost {c[4]-b[4]:.2f} additional mean search seconds for {b[8]-c[8]:+.2f} units of estimated improvement. On the three smaller cases the 20k → 50k improvement was {matched['M1',20000][8]-matched['M1',50000][8]:+.2f} units. Higher-budget optimization can introduce candidates to the validation pool. All budgets share the resulting reference.",
        f"The median paired 95% width across probes was {width(12000):.2f} at 12k, {width(50000):.2f} at 50k and {width(100000):.2f} at 100k. For 5, 10, 25 and 50 units respectively, approximate 80% power was attainable in {support(12000)} comparisons at 12k and {support(100000)} at 100k. Increasing search can change decisions. Increasing final evaluation improves measurement. Choose the latter when distinguishing close fixed policies is the goal.",
        "## Representative case studies",
        f"Run {high['run']} had the largest Legacy 6k average pair distance in value, {high['economic']:.2f} units with {high['different']:.1%} slate disagreement. Run {low['run']} at 20k had {low['different']:.1%} disagreement with only {low['economic']:.2f} units of mean absolute distance.",
        f"Across all 2,048 run 4 slates, {inside(1)}, {inside(5)} and {inside(10)} alternatives had point estimates within ±1, ±5 and ±10 of the full-space validation winner. Only {sum(v['lo']>=-5 and v['hi']<=5 for v in full.values())-1} alternative intervals fit entirely inside ±5. The full-space check is specific to this small slate.",
        "Case changes below compare Legacy 6k → 20k. Positive paired Δ favors 20k. A reduction in disagreement measures stability separately from the economic contrast.",
    ]
    for d, x, y in zip(data, select(6000), select(20000)):
        v = d["evaluation"]["M1"]["contrasts"]["M1-20000-6k"]
        lines.append(
            f"Run {d['run']} · disagreement {x['different']:.1%} → {y['different']:.1%}, mean regret {x['regret'][0]:.2f} → {y['regret'][0]:.2f}, paired Δ {interval(v)}."
        )
    for d,x,y in zip(data,select(6000),select(12000)):
        if y["regret"][0]>x["regret"][0]:
            lines.append(f"Intermediate setback in run {d['run']}. Legacy 6k → 12k changed disagreement "
                         f"from {x['different']:.1%} to {y['different']:.1%}. Paired payout change "
                         f"{interval(d['evaluation']['M1']['contrasts']['M1-12000-6k'])}.")
    probe=data[0]["evaluation"]["M1"]["rows"]["full"]["precision"]["100000"]
    lines.append(f"Run 4 full-space probe · regret {interval(probe)}. Shared draws reduced the estimated "
                 f"SE from {probe['independent']:.2f} for unrelated samples to {probe['se']:.2f}. "
                 "That interval still extends beyond the five-unit band. No tested configuration selected "
                 "one identical slate on every repetition with positive mean estimated regret.")
    lines.append(f"Legacy apparent optimism fell from {a[13]:.2f} units at 6k to {c[13]:.2f} at 20k. "
                 "Selecting a winner among noisy estimates can inflate its fit. The coordinate comparison "
                 "below holds the draws fixed. Shared sample noise and the small set of cases prevent "
                 "attributing the entire difference to winner selection.")
    lines.append("## Implications for model comparison")
    for n in (6000, 20000):
        lines.append(
            f"At {n:,}, Legacy and Pooled-history averaged {at(n)[6]:.2f} and {at(n,'M2')[6]:.2f} flips per seed pair. Mean regrets were {at(n)[8]:.2f} and {at(n,'M2')[8]:.2f}. Switching to Pooled-history moved mean payout by {mean(cross('M1',n)):+.2f} under Legacy and {mean(cross('M2',n)):+.2f} under Pooled-history. Mean absolute case shifts were {mean(map(abs,cross('M1',n))):.2f} and {mean(map(abs,cross('M2',n))):.2f}. These policy contrasts average repetitions, whereas single-seed regret includes optimization noise."
        )
    lines.extend(
        [
            "## Recommendations for A3 and limitations",
            "Compare a single 20k search against multiple smaller independent searches under equal wall-time budgets. Deduplicate policies and use a fresh common validation sample for selection. Keep a separate fixed final sample and track tail regret, benchmark advantage and cost. Test whether any gain survives both behavioral models before investigating A4.",
            "Evaluation intervals omit reference selection, optimization and model uncertainty. A noisy validation winner can lose on final draws. Negative regret is meaningful. Overlapping historical games, participants and objectives limit generalization. Paired Monte Carlo errors do not describe real-world model error. No real-world confirmation or production change follows from this replay.",
        ]
    )
    return "\n\n".join(lines)
