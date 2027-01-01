"""Interpretation specific to the development sample. Reassess with new history."""
from statistics import mean
from .a4_stats import diff, flips
from .a4_stats import ci, effect
from .a1 import ROOT
import json


def a1(doc, cases):
    historical = json.loads((ROOT / "exhaustive-search-results.json").read_text())["cases"]
    ids = {row["run"] for row in historical}
    paired = [c for c in cases if c["id"] in ids]
    worlds = ["N0", "M1", "M2", "M5", "Shift"]
    changed = [x for c in paired for x in flips(c, "total", "M2", "M1")]
    robust = sum(all(diff(c, "total", "M2", "M1", w)["lo"] > 0 for w in worlds) for c in paired)
    old = sum(
        r["rows"]["total"]["M2"]["exhaustive"]["mask"] != r["rows"]["total"]["M1"]["exhaustive"]["mask"]
        for r in historical
    )
    doc.head("What changed since A1")
    doc.text(
        f"On the original seven decisions M2 differed from M1 on {old}/{len(historical)} A1 total slates "
        f"and {sum(x>0 for x in changed)}/{len(changed)} A4 slates. "
        f"A4 mean M2−M1 cleared zero by its paired lower bound in every original forecast world in {robust}/{len(paired)} cases. "
        "The new comparison averages three validation-selected policies per decision. A1 used two separate 6,000-draw optimizations. "
        "A difference in switching frequency cannot establish a better opponent model."
    )
    doc.table(
        ["Run", "M2 vs M1 flips", "N0", "M1", "M2", "M5", "Shift"],
        [
            [
                c["id"],
                str(flips(c, "total", "M2", "M1")),
                *[ci(diff(c, "total", "M2", "M1", w)) for w in worlds],
            ]
            for c in paired
        ],
    )


def interpretation(doc, cs, data):
    doc.head("Development decision")
    doc.text(
        "Prioritize targeted research and keep production unchanged. The economic ranking of the deployable models remains inconclusive."
    )
    weeks = sorted({c["week"] for c in cs})
    stats = data["summary"]
    total = stats["total"]
    doc.text(
        f"{len(cs)} complete decisions from {len(weeks)} weeks. "
        f'{len(data["cases"])-len(cs)} additional partial decisions are kept separate. '
        f'The sampled perfect-information policy gained {ci(total["O4-M2"])} payout units over pooled history on average. '
        f'The gain was {ci(total["O4-M1"])} over Legacy and {ci(total["O4-N0"])} over Yahoo. '
        f'M2−M1 was {ci(total["M2-M1"])} and M5−M2 was {ci(total["M5-M2"])}. '
        "These are conditional estimates for overlapping decisions. They cannot be added together."
    )
    for g in ("total", "weekly", "season"):
        d = stats[g]
        changes = [x for c in cs for x in flips(c, g, "O4")]
        doc.text(
            f'{g.title()} objective. Knowing counts added {ci(d["O2-M2"])}. '
            f'Knowing identities as well added {ci(d["O4-O2"])}. '
            f'The full gap was {ci(d["O4-M2"])}. The sampled oracle changed '
            f"{sum(x>0 for x in changes)}/{len(changes)} pooled slates, averaging {mean(changes):.2f} changes."
        )
    recommendation(doc, cs, data)
    doc.head("Where to focus", 3)
    states = {s["name"]: s for s in data["synthetic"]}

    def synthetic(name, goal):
        return mean(r["delta"] for r in states[name]["effects"][goal])

    doc.text(
        f'In the two-game synthetic chase the weekly gain averaged {synthetic("weekly chase","weekly"):.2f} units. '
        f'When the weekly prize was unreachable the gain was {synthetic("weekly out","weekly"):.2f} weekly, '
        f'but {synthetic("weekly out","season"):.2f} on the season objective. '
        f'In the safe-lead state the season gain was {synthetic("safe lead","season"):.2f}. '
        "Check both prizes before simplifying forecasts. A short slate alone is insufficient to decide whether detail pays."
    )
    doc.text(
        "The simulations use three independent optimization repetitions, three reveal permutations per historical decision, "
        "four simulated current fields per complete decision and twelve per synthetic state to limit runtime. "
        "Partial decisions contribute to coverage and baseline comparisons only. Their incomplete grids cannot support full reveal curves or targeting comparisons. "
        "No observed one-to-three-game or early-season contrast was possible. Probability objectives were outside scope."
    )
    doc.head("Sensitivity to overlap")
    doc.text(
        "Leaving out one week at a time removes all its related decisions. Equal-week means weight each week once. "
        "These are sensitivity checks, not confidence bounds on a future season."
    )
    rows = []
    for a, b in [("M2", "M1"), ("O2", "M2"), ("O4", "O2"), ("O4", "M2"), ("union2.5", "M2")]:
        groups = [[c for c in cs if c["week"] == w] for w in weeks]
        rows.append(
            [
                a + "−" + b,
                mean(effect(sub, "total", a, b)["mean"] for sub in groups),
                *[effect([c for c in cs if c["week"] != w], "total", a, b)["mean"] for w in weeks],
            ]
        )
    doc.table(["Contrast", "Equal week", *[f"Omit W{w}" for w in weeks]], rows)
    a1(doc, data["cases"])


def recommendation(doc, cs, data):
    from .a4_stats import contrast, average, pool, factorial

    doc.text(
        "Outcome E has the most support for deciding where to investigate next. "
        "Outcome F applies to deploying any change. Keep the current production choice. "
        "Prioritize a prospective test of targeted forecasts for prize-relevant rivals and an aggregate calibration baseline."
    )
    full = effect(cs, "total", "O4", "M2")["mean"]
    target = effect(cs, "total", "union2.5", "M2")["mean"]
    n = mean(c["info"]["union2.5"]["people"] for c in cs)
    gaps = []
    for c in cs:
        count = c["info"]["union2.5"]["people"]
        random = average([f"random{count}.{j}" for j in range(3)])
        gaps.append(contrast(c, "total", {"union2.5": 1, **{m: -v for m, v in random.items()}}))
    gain = pool(gaps)
    doc.text(
        f"At the illustrative 2.5% union threshold, revealing {n:.1f} competitors on average gained "
        f"{target:.2f} units or {100*target/full:.1f}% of the sampled oracle gap. The same number of random cells "
        f"gained {target-gain['mean']:.2f}. Targeting minus random was {ci(gain)}. "
        "This is a sensitivity to perfect reveals. Thresholds were compared on development history. "
        "The comparison mixes targeting with revealing entire rows instead of scattered cells. "
        "No evidence here establishes the best cutoff or the return from an achievable feature."
    )
    doc.text(
        "Outcome A is hard to reconcile with the full gaps. Outcome B describes headroom, but a profitable forecasting method remains unproven. "
        "Outcome C lacks evidence because existing models leave meaningful opportunity. "
        "Outcome D has partial support for weekly contests. Identity information also contributes materially, especially for cumulative prizes. "
        "The nested simulated fields give both channels a role. The relative ordering of their total contributions is sensitive to the field."
    )
    doc.head("Implications for the backlog", 3)
    doc.text(
        "Promote a fixed, prospective comparison. Retain the entire simulated field and re-estimate prize relevance at each cutoff. "
        "Compare a calibrated aggregate shift, a targeted adjustment preserving those shares, and unchanged Legacy and pooled controls. "
        "Include cumulative leaders, rivals tied or above us and weekly competitors who can still affect paid places. "
        "Test the same number of randomly chosen whole opponents as an additional control. Keep ordinary priors for everyone else."
    )
    doc.text(
        "Defer league-wide team preferences, recency tuning, hierarchical effects, dependence and M5 promotion. "
        "Remove classification accuracy as a standalone release gate. Retain calibration and log loss as forecasting diagnostics. "
        "Removing low-relevance participants from payout simulations would invalidate the comparison."
    )
    doc.text(
        "Capture at least one full regular season prospectively, including early weeks and one to three games left. "
        "Freeze a pre-lock revision per width, verified prior standings, marked weekly scores, prices and all candidate slates. "
        "Obtain full post-lock opponent grids, including blanks. Predeclare a 5-unit paired gain target, track downside above 10, "
        "use week-block uncertainty and reserve a later season for confirmation if bounds still span material gain and loss. "
        "Reassess separately in close weekly, tight cumulative, safe-lead and unreachable weekly states. "
        "Keep the simpler method when little prize probability is exposed. These are proposed checks, not new production rules."
    )
    doc.head("Interpreting marginal returns", 3)
    for g in ("weekly", "season", "total"):
        values = []
        for f in (10, 25, 50, 75):
            terms = average([f"reveal{f}.{r}" for r in range(3)])
            values.append(pool([contrast(c, g, {**terms, "M2": -1}) for c in cs])["mean"])
        doc.text(
            f"{g.title()} gains for 10%, 25%, 50% and 75% revealed were "
            + ", ".join(f"{x:+.2f}" for x in values)
            + f'. The full gap was {effect(cs,g,"O4","M2")["mean"]:+.2f}.'
        )
    doc.text(
        "The total curve keeps rising beyond half disclosure. It gives little support to a rapid plateau. "
        "Noisy signals and deterministic reveals have different economic effects even near similar classification rates. "
        "A sharper forecast for an irrelevant rival can improve accuracy without moving a single decision. "
        "Omitting week 15 reverses the Legacy versus pooled ordering. A1’s caution about economic superiority still applies."
    )
    terms = factorial("M2")
    effects = [pool([contrast(c, "total", v) for c in cs])["mean"] for v in terms.values()]
    doc.text(
        f"Market inputs added {effects[0]:.2f} units under Yahoo and {effects[1]:.2f} under pooled forecasts. "
        f"The incremental pooled effect moved from {effects[2]:+.2f} under equal cover to {effects[3]:+.2f} with market prices. "
        f"The interaction was {effects[4]:+.2f}. Prices define the evaluation law here, so this check cannot establish market calibration."
    )
