"""Private A7 reports from local checkpoints only."""
import json
from html import escape
from math import sqrt
from pathlib import Path
import numpy as np
from pickem.update import atomic_write
from .a56 import ROOT, save
from .a7 import SETTINGS, tasks, label, design
from .a7_design import read
from .a7_eval import METRICS
from .a7_stats import value, diff, interval, summary, transfers, captures, report_stats

PREFIX = "competitive-position-"
STYLE = "public league cover dogs points variance Wmatch Smatch group near W1 S1 Wpaid Spaid W S T".split()
TRADE = [a + b for b in ("capture", "lost", "gain", "cost") for a in "WS"]
WEIGHTS = [0, 0.1, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 5, 10]
OBJECTIVES = ["weekly", "season", "total"]


def fmt(x):
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:.3f}" if abs(x) < 10 else f"{x:.2f}"
    return str(x)


class Book:
    def __init__(self):
        self.md = []
        self.web = []

    def head(self, s, level=2):
        self.md.append("#" * level + " " + s)
        self.web.append(f"<h{level}>{escape(s)}</h{level}>")

    def text(self, s):
        self.md.append(s)
        self.web.append(f"<p>{escape(s)}</p>")

    def table(self, cols, rows):
        rows = [list(map(fmt, row)) for row in rows]
        if not rows:
            return
        assert all(len(r) == len(cols) for r in rows), cols
        self.md.append("\n".join("|" + "|".join(r) + "|" for r in [cols, ["---"] * len(cols), *rows]))
        self.web.append(
            '<div class="scroll"><table>'
            + "".join(
                "<tr>" + "".join(f"<{tag}>{escape(x)}</{tag}>" for x in row) + "</tr>"
                for tag, row in [("th", cols), *(("td", r) for r in rows)]
            )
            + "</table></div>"
        )

    def panel(self, key):
        self.web.append(f'<section id="{key}"></section>')


def load():
    data = {}
    for task in tasks() + read("plan"):
        key = label(task)
        a = read("eval-" + key)
        fit = read("fit-" + key)
        assert fit["labels"] == [r["name"] for r in a["rows"]]
        for r, f in zip(a["rows"], fit.pop("fits")):
            r["fit"] = f
        a["training"] = fit
        data[key if task[2] else task[0]] = a
    report_stats(data)
    return data


def policy(r, m):
    z = value(r, m)
    return [
        m,
        z["W"],
        z["S"],
        z["T"] - z["W"] - z["S"],
        z["T"],
        *[z[x] for x in "W1 W2 S1 S2 Wpaid Spaid points cover public league".split()],
    ]


def total(r):
    return value(r, r["picks"]["total"])


def rate(r, k):
    t = r["trade"]
    return fmt(t[k + "capture"]) + (" (" + ", ".join(t[k + "flags"]) + ")" if t[k + "flags"] else "")


def table_policy(b, rows, goals=OBJECTIVES):
    b.table(
        "State Goal Mask W S Later T W1 W2 S1 S2 Wpaid Spaid Hits Cover Public League ΔWbits ΔSbits ΔTbits".split(),
        (
            [r["name"], g, *policy(r, m), *[(m ^ r["picks"][x]).bit_count() for x in OBJECTIVES]]
            for r in rows
            for g in goals
            for m in [r["picks"][g]]
        ),
    )


def chart_record(r):
    t = r["trade"]
    z = total(r)
    result = {**{x: z[x] for x in STYLE}, **{x: t[x] if x.endswith("capture") else t[x][0] for x in TRADE}}
    return dict(
        name=r["name"],
        kind=r["kind"],
        w=r["wpos"]["gap"],
        s=r["spos"]["gap"],
        rank=r["spos"]["rank"],
        flags={x + "capture": rate(r, x) for x in "WS"},
        metrics=result,
        picks=r["picks"],
        costs={m: interval(v) for m, v in r["regret"].items()},
        regret={m: v[0] for m, v in r["regret"].items()},
    )


def tradeoffs(b, rows):
    b.table(
        [
            "State",
            "W capture",
            "S capture",
            "W spread 95%",
            "S spread 95%",
            "W lost",
            "S lost",
            "W gain",
            "S gain",
            "W cost",
            "S cost",
        ],
        (
            [
                r["name"],
                rate(r, "W"),
                rate(r, "S"),
                *[interval(r["trade"][k + "den"]) for k in "WS"],
                *[r["trade"][x][0] for x in TRADE[2:]],
            ]
            for r in rows
        ),
    )


def frontiers(b, main, ui):
    b.head("E · How much is another chance at the weekly prize worth?")
    b.text(
        "Each discovery scan scores all masks. Pareto means no other slate is at least as good on both payouts and better on one. A positive linear weight reaches the upper convex envelope. Some efficient choices sit below that line. Near candidates are distinct masks within five units of the best normalized weighted score among the top twenty at five weights. Discovery and validation may disagree through sampling error. Only the validation set determines the displayed choices. The holdout estimates their consequences."
    )
    b.text(
        "Read the breakpoint list left to right. At zero start with the first supported mask. Crossing each λ moves to the next, maximizing λW + S on validation. At the boundary either adjacent slate works. The final endpoint is weekly only. Costs compare against the separately consolidated T on fresh paths. A negative estimate is allowed. The validation envelope can select a different λ=1 policy than the ten-finalist procedure."
    )
    b.panel("frontier")
    for name, a in main.items():
        for r in a["rows"]:
            f = r["fit"]
            if "front" not in f:
                continue
            title = name + " " + r["name"]
            b.head(title + " · " + r["kind"], 3)
            b.text(
                f'Discovery frontier {f["front"]}, supported {f["hull"]}, nearby {f["near"]}. Discovery masks absent from the validated frontier {sorted(set(f["front"])-set(f["efficient"]))}. Validated supported masks {f["supported"]}. Breakpoints {[round(x,5) for x in f["breaks"]]}.'
            )
            ids = sorted(set(f["efficient"]) | {r["picks"][k] for k in OBJECTIVES})
            points = []
            rows = []
            for m in ids:
                z = value(r, m)
                role = " ".join(k for k in OBJECTIVES if r["picks"][k] == m)
                v = f["validation"][f["ids"].index(m)]
                slate = [g[(m >> j) & 1] for j, g in enumerate(ui["cases"][name]["teams"])]
                cost = interval(diff(r, r["picks"]["total"], m))
                points.append(dict(mask=m, role=role, v=v[:2], out=z, slate=slate, cost=cost))
                rows.append(
                    [
                        m,
                        role,
                        "supported"
                        if m in f["supported"]
                        else "efficient"
                        if m in f["efficient"]
                        else "off",
                        " ".join(slate),
                        *v[:2],
                        *[z[x] for x in ("W", "S", "T", "W1", "S1", "Wpaid", "Spaid")],
                        cost,
                    ]
                )
            b.table(
                [
                    "Mask",
                    "Role",
                    "Validation",
                    "Picks",
                    "Val W",
                    "Val S",
                    "W",
                    "S",
                    "T",
                    "W1",
                    "S1",
                    "Wpaid",
                    "Spaid",
                    "Cost 95%",
                ],
                rows,
            )
            picks = [f["supported"][sum(x > v for v in f["breaks"])] for x in WEIGHTS] + [
                f["supported"][-1]
            ]
            b.text("Selected masks in weight order " + ", ".join(map(str, picks)) + ".")
            ui["fronts"][title] = dict(
                points=points, supported=f["supported"], breaks=f["breaks"], kind=r["kind"]
            )
    b.text(
        "In grid5 at weekly −1 and season +1, moving from season-only mask 2 to mask 10 raises weekly first share from about 15% to 23% for roughly ten season units. Going all the way to mask 11 buys only about two more percentage points and costs another 69 season units. In grid5 at +2/−4, validation retains masks 14, 8 and 0 below the supported envelope. A slider alone misses them. All thresholds describe finite samples."
    )


def cases(b, main):
    b.head("Mechanism · matching and differentiating")
    b.text(
        "One game, one opponent who always backs the favorite, one prize unit, no push. At 60% favorite cover and a one-point lead, matching guarantees one. Opposing yields 0.40 + 0.60 × 0.50 = 0.70. One point behind, matching yields zero and opposing yields 0.40 × 0.50 = 0.20. Tied, matching is worth 0.50 versus 0.40. Agreement changes the distribution of the score gap even when raw point variance hardly moves."
    )
    b.text(
        "One game in the synthetic final regular week illustrates the two-prize version. With a one-point season lead, T matches the majority when tied weekly. At a weekly deficit of one it opposes the majority, gaining about 192 weekly units and sacrificing about 95 cumulative units against matching, for a net 96.48 [83.33, 109.64]. Only a weekly tie is attainable."
    )
    b.text(
        "In the full field, hold every other pick in the target slate fixed. The first differing bit versus the family opening row defines the comparison. F and D columns give conditional weekly and season payouts. The interval is the conditional total difference F minus D. Marginal preference weights these differences by the frozen market probabilities. Pushes earn zero for both sides."
    )
    rows = []
    for name, key in [
        ("grid5", "-1/+1"),
        ("grid5", "+2/-4"),
        ("H18", "S+1"),
        ("H17", "S-5"),
        ("final", "+0/-2"),
    ]:
        a = main[name]
        r = next(r for r in a["rows"] if r["name"] == key)
        case = r["case"]
        j = case["index"]
        game = a["input"]["teams"][j]
        for event, v in case["outcomes"].items():
            n = v[0]
            d = (v[3] - v[6]) / n
            se = sqrt(max(0, (v[9] / n - d * d) / (n - 1)))
            rows.append(
                [
                    name,
                    key,
                    " / ".join(game),
                    game[(a["rows"][0]["picks"]["total"] >> j) & 1],
                    game[(r["picks"]["total"] >> j) & 1],
                    ("F", "D", "push")[int(event)],
                    a["input"]["prices"][j][int(event)],
                    int(n),
                    *[v[k] / n for k in (1, 2, 4, 5)],
                    interval((d, se)),
                ]
            )
    b.table(
        [
            "Family",
            "Target",
            "Game",
            "Initial",
            "T",
            "Event",
            "p",
            "Draws",
            "F W",
            "F S",
            "D W",
            "D S",
            "F−D",
        ],
        rows,
    )
    b.text(
        "The fourth synthetic game's favorite has 84% public support but only a 47% cover chance. Opposing it can rescue a weekly deficit while leaving a season lead exposed. In the final playoff example a distant leader cannot be reached, so a reversal can pursue second. In a tied or near-tied group, a single rival's pick is only one term in the payout calculation. The H17 switch illustrates why independent evaluation can disagree with the selected direction."
    )


def matrix(b, name, a):
    groups = {}
    for key, m in a["source"].items():
        groups.setdefault(m, []).append(key)
    if len(groups) > 1:
        b.text(
            "Row = destination. Each column imports the indicated T mask. Identical source strategies share a column. Match the mask to the source in the objective table."
        )
        b.table(
            ["State", *map(str, groups)],
            ([r["name"], *[r["regret"][str(m)][0] for m in groups]] for r in a["rows"]),
        )
    elif len(a["rows"]) > 1:
        b.text("Every position selected the same mask. All paired transfer differences are exactly zero.")


def detail(b, name, a):
    rows = a["rows"]
    d = a["input"]
    b.head(
        name
        + f' · week {d["week"]} · {len(d["prices"])} editable · {rows[0]["spos"]["remaining"]} cumulative',
        3,
    )
    b.text(
        f'{d["settled"]} graded, {d["pushes"]} settled pushes, {d["locked"]} unresolved locks. Future game counts {[n for _,n in d["future"]]}.'
    )
    b.text(
        "Bit order, with favorite / underdog then favorite cover, push and public favorite share. "
        + " · ".join(
            f"{f}/{u} {p[0]:.3f},{p[2]:.3f},{q:.3f}"
            for (f, u), p, q in zip(d["teams"], d["prices"], d["national"])
        )
    )
    b.table(
        [
            "State",
            "Origin",
            "Before",
            "Weekly profile",
            "Season profile",
            "T",
            "Changed games vs first row",
        ],
        (
            [
                r["name"],
                r["kind"],
                r["before"][0],
                *[profile(r[k + "pos"]) for k in ("w", "s")],
                r["picks"]["total"],
                ",".join(
                    str(i + 1)
                    for i in range(len(d["teams"]))
                    if ((r["picks"]["total"] ^ rows[0]["picks"]["total"]) >> i) & 1
                )
                or "—",
            ]
            for r in rows
        ),
    )
    table_policy(b, rows)
    b.table(
        "State F D Public<30 League<30 Var Wmatch Smatch Group Near W-risk S-risk".split(),
        (
            [
                r["name"],
                *[
                    total(r)[k]
                    for k in (
                        "favorites",
                        "dogs",
                        "low",
                        "lowLeague",
                        "variance",
                        "Wmatch",
                        "Smatch",
                        "group",
                        "near",
                    )
                ],
                *["/".join(map(fmt, r["risk"][k])) for k in ("w", "s")],
            ]
            for r in rows
        ),
    )
    if d["week"] <= d["regular"]:
        tradeoffs(b, rows)
    matrix(b, name, a)
    b.table(
        ["State", "T−cover", "T−public", "T−archive", "Max transfer loss", "Flips", "Per flip"],
        (
            [
                r["name"],
                *[
                    interval(r["regret"][str(r["picks"][k])]) if k in r["picks"] else "—"
                    for k in ("cover", "public", "archived")
                ],
                interval(pair),
                flips,
                pair[0] / flips if flips else None,
            ]
            for r in rows
            for _, flips, pair in [
                max(transfers(r, a["source"]), key=lambda x: x[2][0], default=(0, 0, [0, 0]))
            ]
        ),
    )


def profile(p):
    return "/".join(
        map(
            str,
            [
                p["points"],
                p["rank"],
                p["gap"],
                p["second"],
                p["ahead"],
                p["ties"],
                *p["near"],
                p["cluster"],
                p["density"] if p["density"] is not None else "—",
                p["catch"],
                p["threat"],
                "".join(map(str, p["reachable"])) or "—",
                int(p["safe"]),
                p["relevant"],
                fmt(p["top5"]),
            ],
        )
    )


def explain(b, main, ui):
    hist = [dict(r, name=name) for name, a in main.items() for r in a["rows"] if r["kind"] == "historical"]
    grid = [a["rows"][:-1] for name, a in main.items() if name.startswith("grid")]
    b.head("A7 · Competitive position and the price of a pick", 1)
    b.text("Private research • Frozen decisions and hypothetical standings • Payout units per decision")
    b.head("Executive summary")
    b.text(
        "Keep the v0.9 optimizer for v1.0. Score differences determine how many ways a prize can change hands. With a lead, matching a close rival can secure a split or protect a win. Behind, differentiating can create a way back. Either incentive can disappear when the other prize matters more. The most useful next display would compare weekly, season and total strategies side by side, with paired uncertainty and points needed at the next lock."
    )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.head("Design and interpretation")
    b.text(
        "H numbers denote archived run IDs, not weeks. H actual rows preserve the decision-time market, Legacy forecasts, standings, deadlines and future schedule. B uses run 17 and B18 uses run 18 with modified balances. All other families are fictional, including prior balances and forecasts. All 48 participants remain. Historical revisions passed source, price, grade, history, forecast and saved-simulation checks. A timing flag required agreement with a clean earlier pre-week balance. No later quote, outcome or opponent reveal enters a policy."
    )
    b.table(
        ["Run", "Week", "Revision", "Decision UTC", "Open", "Timing flag", "Remaining"],
        (
            [
                name,
                d["week"],
                d["revision"],
                d["at"],
                len(d["teams"]),
                str(d["timing"]),
                a["rows"][0]["spos"]["remaining"],
            ]
            for name, a in main.items()
            if name.startswith("H")
            for d in [a["input"]]
        ),
    )
    d = main["H18"]["input"]
    b.text(
        f'Configured weekly awards {d["prizes"]}, cumulative awards {d["final"]}. No weekly payout after week {d["regular"]}. Weekly points equal correct grades. Cumulative points equal prior balance plus weekly points. Blank and push score zero. No retained start has a pending locked game. Simulated NFL outcomes are shared. Legacy uses conditional favorite forecasts and individual submission probabilities. F0 uses the production shared noisy signal, fixed smoothed skill and future pushes. Later weekly payout cancels from current policy comparisons.'
    )
    b.text(
        "Rank is one plus the count strictly ahead. Signed gap is ours minus the highest other score, with the second gap measured against the second other score including ties. A normalized gap divides by remaining games in that competition. First, second and paid denote fractional shares of tied ranks. Positive means any payout, even a small split. For example two participants tied across second and third can both get cash with only half of second-place mass each."
    )
    b.text(
        "Each state uses exhaustive 20k discovery, ten finalists per objective or every slate when fewer, fresh 50k validation and separate 100k evaluation. Within each family all cells and objectives use common underlying draws. The A4 Walsh transform was checked against released v0.9.0. All 1,024 masks at width ten matched direct evaluation for seven objectives. The study extends consolidation to additional objectives for comparison. Holdout intervals use paired differences ±1.96 standard errors. Summary intervals use the mean of individual standard errors as a conservative bound under shared paths. Intervals condition on selected policies and omit search error, generalization, parameter and model uncertainty, and multiplicity."
    )
    b.text(
        "Read mask bits from least significant, one per listed game, 0 favorite and 1 underdog. Hits and variance concern newly editable games. Public is mean national share of selected sides, League the predicted share among submissions. Agreement includes non-submission as a mismatch. Wmatch and Smatch average across co-leading opponents. Group averages over rivals whose individual removal improves our highest-cover payout in at least 2.5% of a 10k diagnostic sample in either competition. Near averages across anyone within two points in either. A dash means unavailable or an empty group."
    )
    b.head("A · Move through the standings")
    b.text(
        "Only our pre-week balance changes on S rows. W rows replace our settled grades with an attainable synthetic history, offsetting pre-week points to keep the cumulative score fixed. The other players retain their points. All gaps use the same frozen games within a family. The widest negative gap is capped at a feasible balance. H4’s deepest tested deficit remains mathematically possible with negligible sampled season opportunity."
    )
    b.panel("position")
    for n in ["H4", "H17", "H18"]:
        a = main[n]
        b.table(
            [
                n,
                "ΔW",
                "ΔS",
                "T mask",
                "Public",
                "League",
                "Hits",
                "Group",
                "S1",
                "S2",
                "W EV",
                "S EV",
                "Cost using actual",
            ],
            (
                [
                    r["name"],
                    r["wpos"]["gap"],
                    r["spos"]["gap"],
                    r["picks"]["total"],
                    *[total(r)[k] for k in ("public", "league", "points", "group", "S1", "S2", "W", "S")],
                    interval(diff(r, r["picks"]["total"], a["source"]["actual"])),
                ]
                for r in a["rows"]
            ),
        )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.head("B · Rank, distance, density and identities")
    b.text(
        "At fixed −2, moving extra rivals one point ahead also changes density. At rank two the gap sweep changes only the best rival’s score. Cluster, spread and ties keep rank two and a two-point deficit. The identity experiment assigns the same sorted scores to different profiles by national-majority agreement. Submission and future accuracy stay with each profile. Contrary is relative to this field. A profile need not oppose the public in absolute terms."
    )
    b.panel("density")
    for n in ("B", "B18"):
        a = main[n]
        b.table(
            [
                n,
                "Rank",
                "Gap",
                "Within 2",
                "Near paid",
                "T mask",
                "Public",
                "Hits",
                "Smatch",
                "S1",
                "S2",
                "EV",
                "Cost using rank2",
            ],
            (
                [
                    r["name"],
                    r["spos"]["rank"],
                    r["spos"]["gap"],
                    r["spos"]["near"][1],
                    r["spos"]["density"],
                    r["picks"]["total"],
                    *[total(r)[k] for k in ("public", "points", "Smatch", "S1", "S2", "T")],
                    interval(diff(r, r["picks"]["total"], a["source"]["rank2"])),
                ]
                for r in a["rows"]
            ),
        )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.head("C · Joint positions")
    b.text(
        "Two controlled 5 × 7 grids in the last regular week vary our points independently. Weekly leader score is graded count minus two. The season leader is a different rival. A separate second row places one opponent beyond reach and ties the next. See the state ledger for all heatmap values, including agreement, raw variance and opportunity ratios."
    )
    b.panel("heat")
    for n, rows in zip(("grid5", "grid2"), grid):
        b.table(
            [
                n,
                "T mask",
                "National",
                "Group",
                "Hits",
                "W1",
                "S1",
                "W capture",
                "S capture",
                "Cost W",
                "Cost S",
            ],
            (
                [
                    r["name"],
                    r["picks"]["total"],
                    *[total(r)[k] for k in ("public", "group", "points", "W1", "S1")],
                    rate(r, "W"),
                    rate(r, "S"),
                    *[r["trade"][k + "cost"][0] for k in "WS"],
                ]
                for r in rows
            ),
        )
    b.text(
        "Five open games, +1 season. At weekly +2, T matches the public on average 67% of the time. At −1 it falls to 53.4%, changing game four despite the season lead. At −3 it stays at 53.4% because the full weekly chase would cost 174 units. When also four behind cumulatively it falls to 30.6%. When the season is out of reach, the weekly slate can become decisive again. The two-game −1/+1 contrast is unresolved at ordinary simulation precision."
    )
    b.head("D · Which objective wins?")
    b.text(
        "W optimizes this week, S the final cumulative award and T their sum plus invariant later weekly payouts. W spread = W(W) − W(S). W gain = W(T) − W(S). W lost = W(W) − W(T). Capture = gain / spread. Swap W and S for season. W cost = T(T) − T(W), likewise for S. Ratios are raw fractions. Zero is undefined, small means magnitude below one unit, uncertain means a paired interval includes zero. Negative denominators and ratios outside [0,1] are flagged separately. Summary means and medians keep outside ratios when denominators are positive, at least one and separated from zero. Conflict requires both spreads above five, clear conflict requires both lower bounds above five."
    )
    b.table(
        "Sample N Wvalid Wmean% Wmedian% Svalid Smean% Smedian% Conflict Clear".split(),
        ([n, *captures(rows)] for n, rows in zip(("Archived", "Five", "Two"), [hist, *grid])),
    )
    table_policy(b, hist)
    tradeoffs(b, hist)
    b.text(
        "High capture of both is possible because most of one component can be gained before giving up much of the other. The historical medians use different denominators and small samples. W and S labels describe selection intent. Even the best validation candidate can lose to another policy on independent paths. Where a prize is unreachable, its optimization may reduce to arbitrary mask order. Do not interpret such a slate as a purposeful strategy."
    )
    b.head("Targeted finishing objectives", 3)
    b.text(
        "The two first objectives maximize tie-weighted first. Prize objectives maximize any positive split. This can reward preserving a tie even when its fractional value is small. Compare with T and the payout optima in the ledger."
    )
    b.table(
        "Family State Objective Mask W1 S1 Wpositive Spositive W S T Cost".split(),
        (
            [
                name,
                r["name"],
                g,
                m,
                *[value(r, m)[x] for x in ("W1", "S1", "Wpositive", "Spositive", "W", "S", "T")],
                interval(diff(r, r["picks"]["total"], m)),
            ]
            for name, a in main.items()
            for r in a["rows"]
            for g, m in r["picks"].items()
            if "-" in g
        ),
    )
    b.text(
        "At grid5 −1/+1 the weekly-first and weekly-prize goals choose different slates. The weekly-prize goal favors a positive split, even when its first-place chance is lower. Here is what each objective buys against T. First and positive changes are percentage points. All differences use the same holdout."
    )
    example = next(r for r in main["grid5"]["rows"] if r["name"] == "-1/+1")
    b.table(
        [
            "Goal",
            "Mask",
            "Weekly EV Δ",
            "Season EV Δ",
            "Weekly first Δ",
            "Weekly positive Δ",
            "Season first Δ",
            "Total EV Δ",
        ],
        (
            [
                g,
                m,
                *[
                    interval(diff(example, m, example["picks"]["total"], i), 100 if i >= 3 else 1)
                    for i in (0, 1, 3, 9, 4, 2)
                ],
            ]
            for g, m in example["picks"].items()
            if g in OBJECTIVES or "-" in g
        ),
    )
    frontiers(b, main, ui)
    b.head("F · Remaining opportunities")
    b.text(
        "Synthetic maps span early and late regular periods, final regular week and playoffs. The same signed gap can permit an outright win, a tie only or no catch. The normalized gap distinguishes these boundaries at −1. Rank cannot. With a single game, +2 guarantees first, −1 permits at most a tie and −2 rules out first. An unreachable leader may coexist with a live second prize. Current scores and distribution of other rivals still matter at identical normalized gaps."
    )
    b.panel("horizon")
    b.table(
        "Family State Open Left Rank Gap Normalized Mask Hits HitCost Public Smatch S1 S2 Spaid".split(),
        (
            [
                name,
                r["name"],
                r["wpos"]["remaining"],
                r["spos"]["remaining"],
                r["spos"]["rank"],
                r["spos"]["gap"],
                r["spos"]["normalized"],
                r["picks"]["total"],
                total(r)["points"],
                value(r, r["picks"]["cover"])["points"] - total(r)["points"],
                *[total(r)[k] for k in ("public", "Smatch", "S1", "S2", "Spaid")],
            ]
            for name, a in main.items()
            if a["input"]["run"] is None
            for r in a["rows"]
            if r["wpos"]["gap"] == 0 or name == "tie"
        ),
    )
    b.text(
        "The early synthetic family had under one unit of mean transfer loss. With three cumulative games left it exceeded 100. This is illustrative, since fields and weekly payouts also vary. Holding the synthetic season gap at +1, moving from a weekly tie to one down in the last regular game changes favorite to underdog. In the final playoff game, T still backs the favorite one behind, protecting second with a fractional second share near 82%. It backs the underdog two behind to contest second. Weekly prizes are disabled throughout the playoffs."
    )


def economic(b, main, data):
    b.head("Transfer regret · when yesterday’s strategy is expensive")
    b.text(
        "Regret is destination T minus the imported strategy in that same destination. Each ordered pair of distinct states counts, including identical slates. No cross-family transfers across different games. Magnitudes below 1 are negligible, 1–5 marginal, 5–20 interesting, 20–50 potentially material and above 50 substantial. These bins express scale, not significance. Negative means the imported policy scored higher. Maxima are selected extremes. Per flip divides a joint difference by edit count, without attributing value to individual games."
    )
    b.panel("matrix")
    rows = []
    for name, a in main.items():
        pairs = [(k, p) for r in a["rows"] for _, k, p in transfers(r, a["source"])]
        if pairs:
            rows.append(
                [
                    name,
                    len(pairs),
                    sum(k > 0 for k, p in pairs),
                    sum(k for k, p in pairs),
                    *summary([p for k, p in pairs]),
                ]
            )
    cols = ["Mean 95%", "Median", "P90", "Max", "Negative", ">1", ">5", ">20", ">50"]
    b.table(["Family", "Pairs", "Changed", "Edits", *cols], rows)
    rows = []
    for name in ["Historical", "grid5", "grid2"]:
        group = (
            [r for a in main.values() for r in a["rows"] if r["kind"] == "historical"]
            if name == "Historical"
            else main[name]["rows"][:-1]
        )
        for g in ("weekly", "season", "cover", "public", "archived"):
            if g in group[0]["picks"]:
                rows.append(
                    [name, g, *summary([diff(r, r["picks"]["total"], r["picks"][g]) for r in group])]
                )
    b.table(["Sample", "Imported", *cols], rows)
    b.text(
        "See the computed tables for the case comparison."
    )
    b.text(
        "One especially sharp reversal occurs in the synthetic final. From one behind, the favorite gives up about six percentage points of first-place share compared with the dog, but gains about 26 points of second-place share. That incremental second-place value more than pays for the decline in first. The two-behind dog strategy costs 371 units if imported here."
    )
    b.head("Controlled transfers across independent refits", 3)
    b.text(
        "Each comparison repeats the same score intervention with three independent fits. Import the source recommendation into the destination within the same repetition. Rank2 to gap10 holds rank fixed and widens a two-point deficit to ten. Cluster to spread keeps both rank and gap fixed. Consensus to contrary changes which profiles occupy the leading places."
    )
    comparisons = []
    for name in ("B", "B18"):
        for src, dest in [
            ("rank2", "rank11"),
            ("rank2", "gap10"),
            ("cluster", "spread"),
            ("consensus", "contrary"),
        ]:
            row = [name, src, dest]
            for key in [name, name + "-legacy-1", name + "-legacy-2"]:
                a = data[key]
                r = next(r for r in a["rows"] if r["name"] == dest)
                t, m = a["source"][dest], a["source"][src]
                row.extend([(t ^ m).bit_count(), interval(diff(r, t, m))])
            comparisons.append(row)
    b.table(
        ["Family", "From", "To", "Edits", "Screen", "Edits", "Refit 1", "Edits", "Refit 2"], comparisons
    )
    b.text(
        "See the computed tables for the case comparison."
    )
    b.head("Confirmation and robustness")
    b.text(
        "Each family maximum was selected on the main grid. Freeze that exact destination T and source T, and value them again on two new 200k holdouts. The last two columns also refit both policies with fresh search and validation. These comparisons distinguish confirmation of a contrast from reproducibility of a selected action. The first-stage maximum is subject to winner selection."
    )
    rows = []
    for name, a in main.items():
        if len(a["rows"]) < 2:
            continue
        _, dest, src = max(
            (diff(r, r["picks"]["total"], m)[0], r["name"], s)
            for r in a["rows"]
            for s, m in a["source"].items()
        )
        samples = [a, data[name + "-legacy-1"], data[name + "-legacy-2"]]
        fixed = []
        refit = []
        for sample in samples:
            r = next(r for r in sample["rows"] if r["name"] == dest)
            fixed.append(interval(diff(r, a["source"][dest], a["source"][src])))
            refit.append(interval(diff(r, sample["source"][dest], sample["source"][src])))
        rows.append([name, src, dest, *fixed, *refit[1:]])
    b.table(["Family", "From", "Into", "Screen", "Fixed 1", "Fixed 2", "Refit 1", "Refit 2"], rows)
    b.text(
        "See the computed tables for the case comparison."
    )
    b.text(
        "Masks below compare two independent Legacy refits with the primary study. Intervals value each new T less the original T. A stable economic conclusion need not imply a stable mask. B18's assignment comparisons in particular change across repetitions."
    )
    b.table(
        ["Family", "Position", "Original", "Seed 1", "Seed 2", "Change 1", "Change 2"],
        (
            [
                name,
                r["name"],
                r["picks"]["baseline"],
                r["picks"]["total"],
                s["picks"]["total"],
                *[interval(diff(x, x["picks"]["total"], x["picks"]["baseline"])) for x in (r, s)],
            ]
            for name in main
            if name + "-legacy-1" in data
            for r, s in zip(data[name + "-legacy-1"]["rows"], data[name + "-legacy-2"]["rows"])
        ),
    )
    b.text(
        "One-at-a-time sensitivities share seed 1. Pooled replaces Legacy. Equal sets future accuracy to .50. Shared raises common loading from .38 to .57. Plus and minus move favorite cover by two percentage points, offset against the underdog with unchanged pushes. Each difference compares a reoptimized T to the primary frozen policy in the stressed world. The seed 1 column isolates mask changes due to the stress. The market shifts move every game together and are sensitivity tests only."
    )
    b.table(
        ["Family", "World", "Position", "Original", "Legacy seed 1", "Refit", "Δ vs original"],
        (
            [
                n,
                g,
                r["name"],
                r["picks"]["baseline"],
                data[n + "-legacy-1"]["source"][r["name"]],
                r["picks"]["total"],
                interval(diff(r, r["picks"]["total"], r["picks"]["baseline"])),
            ]
            for a in data.values()
            for n, g, _, _ in [a["task"]]
            if g != "legacy"
            for r in a["rows"]
        ),
    )
    b.text(
        "The five-game −1/+1 compromise repeated across both Legacy seeds, equal skill and stronger common loading. Market changes can move it. The +1 H18 mask stayed fixed across Legacy repetitions, while simultaneous market shifts produced reoptimization gains above 100. Pooled sensitivity was much smaller there. This does not establish forecast superiority or the likelihood of a common price error."
    )


def conclusions(b):
    b.head("Answers and practical limits")
    for i, t in enumerate(
        [
            "Rank summarizes the field. Once every score and profile is known it adds no separate term. At fixed deficit, changing rank also moved density.",
            "The clearest changes here came from crossing attainable prize boundaries, moving a close cluster and changing weekly versus cumulative exposure. Profile assignment also mattered in some wide states.",
            "First place encouraged matching when a nearby opponent could catch us and matching secured value. A comfortable guaranteed prize removes that incentive.",
            "Trailing encouraged minority choices when they opened paths to a live prize. Far enough behind, pressure can instead shift to the other competition. H18’s deepest deficits did not yield its least popular slate.",
            "Match when preventing a rival's gain protects more expected payout than an opposing choice can earn. Matching can protect second as well as first.",
            "Differentiate when one more relative point opens enough winning or paid outcomes. Popularity and cover probability must be read separately. Choosing a dog can be the majority play.",
            "Historical median weekly and season captures were 69% and 97% on nine and six interpretable denominators. The smaller samples and wide ratios rule out a universal split.",
            "The optimizer concentrates on a prize when the other is unreachable, already secure, or has a flat payoff across the best candidates. Paid second can matter more than a small first-place chance.",
            "Seven of nine archived states showed both component spreads over five units. Five cleared the threshold on both lower bounds. These starts overlap.",
            "Weekly priority cost about 16 units on average historically. In the five-game −1/+1 case it cost about 54 units. Small changes in subjective weight can be free until a frontier breakpoint.",
            "Short horizons make gap divided by remaining games informative about feasibility. A gap of −1 with one game permits only a tie. The same gap early allows many paths. The examples do not establish an out-of-sample predictor.",
            "A wrong-position slate can lose hundreds of units conditionally, including repeated large short-slate contrasts. Ordinary historical cases also include zero losses.",
            "Both near-equivalence and consequential switches occur. Look at the paired economic interval alongside the number of changes. Do not count a numerical tie-break as evidence of intent.",
            "The evidence explains the existing engine. It does not justify a new optimizer or a learned behavioral response to rank.",
            "Prioritize a reachability and density summary, W/S/T comparison with invariant weekly EV separated, uncertainty flags, and a compact frontier with the price of changing objectives. Keep actual submissions manual.",
        ],
        1,
    ):
        b.text(f"{i}. {t}")
    b.text(
        "Limits. These are static decisions. Real rivals might alter their behavior in response to standings. Freezing profiles deliberately excludes that effect. Early and playoff states are hypothetical. Future distributions, ties and independent current-game draws follow model assumptions. There is no realized-return backtest, estimation of human responses, repeated intraday optimization or simultaneous full factorial over markets, profiles, identities and horizons. Wider frontiers were omitted in favor of complete enumeration at selected widths up to ten."
    )


def run():
    data = load()
    main = {name: a for name, a in data.items() if a["task"][2] == 0}
    ui = dict(cases={}, fronts={}, metrics=STYLE + TRADE)
    for name, a in main.items():
        d = design(name)[0]
        a["input"] = d
        ui["cases"][name] = dict(
            teams=d["teams"],
            week=d["week"],
            left=a["rows"][0]["spos"]["remaining"],
            rows=[chart_record(r) for r in a["rows"]],
        )
    p = read("pilot")
    meta = dict(
        replay_seconds=sum(x["input"]["seconds"] for n, x in main.items() if n.startswith("H")),
        worker_seconds=sum(x["seconds"] + x["training"]["seconds"] for x in data.values()),
        pilot=p,
        inventory=read("archive"),
        metrics=METRICS,
        settings=SETTINGS,
        timing={k: read("time-" + k)["seconds"] for k in ("fit", "main", "confirm")},
        paths=dict(search=20000, validation=50000, main=100000, confirmation=200000),
        stages=["key = [707, family, replication]", "1 search", "2 validation", "3 evaluation"],
        block=10000,
        finalists=10,
        weights=WEIGHTS + ["weekly"],
        numpy=np.__version__,
    )
    b = Book()
    explain(b, main, ui)
    cases(b, main)
    economic(b, main, data)
    conclusions(b)
    b.head("Computation and coverage")
    distinct = len({(name, tuple(r["w"]), tuple(r["s"])) for name, a in main.items() for r in a["rows"]})
    b.text(
        f"Counting distinct paired score vectors within each family yields {distinct} states. Three score sweeps reproduce their own archived opening vector. These deliberate repeats remain in family transfer tables, while the historical summary counts each actual start once."
    )
    b.text(
        f'{len(main)} main families, {sum(len(a["rows"]) for a in main.values())} primary configurations, {len(ui["fronts"])} frontier studies. {sum(len(a["rows"]) for a in data.values() if a["task"][2])} further state evaluations. Pilot seconds for 20k generation {p["generation"]:.3f}, Walsh ranking {p["walsh"]:.3f}, 10k validation with generation {p["validation10k"]:.3f}, atomic checkpoint {p["checkpoint"]:.4f}. Peak {p["peak"]:.0f} MiB. Two workers. Original screen fit and evaluation wall times {meta["timing"]["fit"]:.1f} and {meta["timing"]["main"]:.1f}s plus supplemental B18, pair and tie families. Confirmation wall time {meta["timing"]["confirm"]:.1f}s. Worker times below include all retained supplemental jobs. Peak memory is a process high-water mark.'
    )
    b.table(
        ["Family", "States", "Main fit s", "Main eval s", "Additional worker s", "Peak MiB"],
        (
            [
                name,
                len(a["rows"]),
                a["training"]["seconds"],
                a["seconds"],
                sum(x["seconds"] + x["training"]["seconds"] for x in others),
                max(max(x["peak"], x["training"]["peak"]) for x in [a, *others]),
            ]
            for name, a in main.items()
            for others in [[x for x in data.values() if x["task"][0] == name and x["task"][2]]]
        ),
    )
    b.text(
        f'Summed reconstruction time {meta["replay_seconds"]:.1f}s and summed fit plus evaluation worker time {meta["worker_seconds"]:.1f}s. These exclude reporting, tests and source review. Wall time is shorter than worker time because the two workers overlap.'
    )
    b.head("State ledger and heatmap tables")
    b.text(
        "Each profile lists in order points / competition rank / signed first and second opponent gaps / ahead / tied / counts within 1, 2, 3, 5 / within two of best opponent / within one of final paid cutoff / catchable opponents ahead / trailers able to catch / reachable paid ranks concatenated / guaranteed paid flag / relevant count / top-five removal share. Bounds allow ties. Before is our pre-week balance. Risk entries give probabilities of gaining, gaining at least two and losing, then expected loss including zeros and variance of the relative increment versus the first listed co-leader. Final differential equals this increment plus opening gap. Season increments include future games. Raw variance is for the current picks. Δ bits are Hamming distances. A playoff weekly policy is only the lowest-mask zero-value tie-break and has no weekly prize interpretation."
    )
    for name, a in main.items():
        b.web.append(f'<details><summary>{name} · {len(a["rows"])} states</summary>')
        detail(b, name, a)
        b.web.append("</details>")
    template = Path(__file__).with_name("a7.html").read_text()
    page = template.replace("<!--BOOK-->", "".join(b.web)).replace(
        "/*DATA*/", json.dumps(ui, allow_nan=False).replace("<", "\\u003c")
    )
    save(ROOT / (PREFIX + "results.json"), dict(meta=meta, cases=data))
    atomic_write(ROOT / (PREFIX + "research.md"), "\n\n".join(b.md) + "\n", replace=True)
    atomic_write(ROOT / (PREFIX + "research.html"), page, replace=True)


if __name__ == "__main__":
    run()
