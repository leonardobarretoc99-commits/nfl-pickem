"""Make the private, self-contained A4 documents from completed checkpoints."""
from html import escape
import json
from pathlib import Path
from statistics import mean, median
import numpy as np

from pickem.update import atomic_write
from .a1 import ROOT, save
from .a4 import REPS, WORLDS, CACHE
from .a4_stats import (
    ci,
    effect,
    CORE,
    GOALS,
    MODELS,
    METRICS,
    classification,
    comparisons,
    diff,
    contrast,
    flips,
    levels,
    pool,
    average,
    families,
    factorial,
)
from .a4_synthetic import STATES, TRIALS

PREFIX = ROOT / "opponent-information-value"
QUALITY = ("accuracy", "balanced", "brier", "logloss", "share_mae", "ece", "bias")


def read(path):
    return json.loads(path.read_text())


def fmt(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.3f}"
    return str(v)


class Book:
    def __init__(self):
        self.md = []
        self.html = []

    def head(self, s, level=2):
        self.md.append("#" * level + " " + s)
        self.html.append(f"<h{level}>{escape(s)}</h{level}>")

    def text(self, s):
        self.md.append(s)
        self.html.append("<p>" + escape(s) + "</p>")

    def table(self, header, rows):
        data = [[fmt(x) for x in row] for row in [header, *rows]]
        assert all(len(row) == len(header) for row in data)
        md = ["| " + " | ".join(row) + " |" for row in data]
        md.insert(1, "| " + " | ".join(["---"] * len(header)) + " |")
        self.md.append("\n".join(md))
        html = []
        for i, row in enumerate(data):
            tag = "td" if i else "th"
            html.append("<tr>" + "".join(f"<{tag}>{escape(x)}</{tag}>" for x in row) + "</tr>")
        self.html.append('<div class="scroll"><table>' + "".join(html) + "</table></div>")

    def plot(self, title, series):
        data = list(series)
        if not data:
            return
        low = min(0, min(v for _, v in data))
        scale = (max(0, max(v for _, v in data)) - low) or 1
        zero = -100 * low / scale
        html = ["<figure><figcaption>" + escape(title) + "</figcaption>"]
        for label, v in data:
            left = min(zero, zero + 100 * v / scale)
            html.append(
                f'<div class="bar"><span>{escape(str(label))}</span><div class="rail">'
                f'<i style="left:{left}%;width:{100*abs(v)/scale}%;background:'
                f'{"#b43b21" if v<0 else "#08746f"}"></i><b style="left:{zero}%"></b>'
                f"</div><strong>{v:+.2f}</strong></div>"
            )
        self.html.append("".join(html) + "</figure>")

    def write(self):
        css = """
        body{margin:auto;max-width:68rem;padding:1rem;font:16px/1.5 system-ui;color:#17354a;background:#f9fbfc}
        h2{margin-top:2em;border-top:2px solid #097c78;padding-top:.6em}
        h1,h2,h3{line-height:1.2}p{max-width:80ch}.scroll{max-height:65vh;overflow:auto;margin:1em 0}
        table{border-spacing:0;white-space:nowrap;font-size:.84rem;text-align:right;background:white}
        th,td{padding:.4em .65em;border-bottom:1px solid #dde6eb}th{background:#17354a;color:white;position:sticky;top:0}
        td:first-child{text-align:left;position:sticky;left:0;background:#edf5f6}figure{margin:1em 0;padding:1em;background:white}
        figcaption{font-weight:bold;margin-bottom:.75em}.bar{display:grid;align-items:center;gap:.6em;
        grid-template-columns:minmax(5em,28%) 1fr 5em;font-size:.88rem;padding:.25em 0}
        .rail{position:relative;background:#edf5f6;height:.9em}.rail i,.rail b{position:absolute;height:100%}
        .rail b{width:1px;background:#17354a}strong{text-align:right;font-variant-numeric:tabular-nums}
        @media(max-width:480px){body{font-size:14px;padding:.5em}figure{padding:.55em}.bar{font-size:.82rem}}
        """
        html = (
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>A4 · Private</title><style>'
            + css
            + "</style><body>"
        )
        atomic_write(
            PREFIX.with_suffix(".html"), html + "\n".join(self.html) + "</body></html>", replace=True
        )
        atomic_write(PREFIX.with_suffix(".md"), "\n\n".join(self.md) + "\n", replace=True)


def qmean(cs, names):
    return [mean(c["info"][m]["quality"][k] for c in cs for m in names) for k in QUALITY]


def summary(cases):
    return {g: {f"{m}-{b}": effect(cases, g, m, b) for m, b in comparisons()} for g in GOALS}


def coverage(doc, all_cases, excluded):
    doc.head("Coverage, cutoff and standings")
    doc.text(
        "One latest live decision per week and editable width, retaining the seven A3 anchors. "
        "Ordinary estimates are reconstructed before joining labels. Replay checks source IDs, "
        "pregame price snapshots available by cutoff within 18 hours, Yahoo lines, lock agreement, "
        "prior training availability, standings, future periods and the saved evaluation at the original seed. "
        "Current points match the graded cells. Where pages disagree on timing, earlier-period totals must also match a clean earlier snapshot."
    )
    doc.text(
        "O4 fixes only verified post-lock opponent cells on editable games. A confirmed blank earns zero. "
        "A masked, incomplete, conflicting or unreconciled game stays at M2, including submission risk. "
        "Partial rows are excluded from every full-information summary. Later scores, lines and standings never enter the simulation."
    )
    doc.table(
        [
            "Run",
            "Week",
            "Decision UTC",
            "Open",
            "Unknown games",
            "Blanks",
            "Saved",
            "Timing flag",
            "Future games",
        ],
        [
            (
                c["id"],
                c["week"],
                c["at"],
                len(c["games"]),
                ", ".join("–".join(c["games"][j]) for j in c["pending"]) or "none",
                c["blanks"],
                c["filled"],
                c["timing"],
                c["remaining"],
            )
            for c in all_cases
        ],
    )
    doc.table(["Excluded run", "Reason"], excluded.items())
    doc.text(
        "Saved picks uses highest cover in unfilled cells. Selective contrarian uses Legacy. Random takes one independent uniform mask per repetition. "
        "N0 is Yahoo, M1 Legacy, M2 pooled history, M5 exploratory nonlinear popularity. Shift offsets Legacy logits to match M2 submission-weighted shares. "
        "O1 uses those estimated shares uniformly. O2 conditions M2 on exact anonymous favorite and blank counts. O3 is represented by M2. O4 is privileged."
    )
    doc.head("Conditional simulation design")
    doc.text(
        "Exhaustive 20,000-draw search, ten distinct finalists or all available, 50,000 fresh validation draws, three independent repetitions. "
        "Weekly, season and total are optimized separately. All competitors remain. The production future simulator, fractional ties and prizes are fixed. "
        "Each stage shares NFL outcomes, latent choice uniforms, submission uniforms and future paths across policies. "
        "Final draws are separate, 500,000 for observed O4 and 100,000 per alternative. Future weekly EV enters total and cancels in paired contrasts."
    )
    doc.text(
        "Effects are selector minus comparator. Brackets show paired normal 95% Monte Carlo intervals on fixed selections. "
        "For each draw average the matched seed differences before estimating variance. Case means use independent simulation streams. "
        "Seed SD is the mean within-case sample SD of those conditional effects. These intervals exclude model error, optimization error, multiplicity and historical sampling. "
        "Weeks, opponents and games overlap. No annualization or independent-history inference. Negative oracle differences can reflect sampling and shortlist error."
    )


def models(doc, cs):
    doc.head("Matched forecast quality and decision value")
    doc.text(
        "Each complete decision has equal weight. Only submitted opponent picks enter side metrics. "
        "Share MAE is the average absolute error in mean predicted favorite fraction among actual submitters per game. "
        "ECE uses ten fixed equal-width bins. Bias is forecast minus observed favorite share. Probabilities are fractions. "
        "Economic columns use the same fixed-pick environment and separately optimized objectives."
    )
    rows = []
    for m in (*MODELS, "O4"):
        rows.append([m, *qmean(cs, [m]), *[effect(cs, g, m, "M2")["mean"] for g in GOALS]])
    doc.table(["Policy", *QUALITY, "ΔW", "ΔS", "ΔT vs M2"], rows)
    doc.plot(
        "Forecast quality and total Δ vs M2 · model / Brier",
        [(f"{r[0]} / {r[3]:.3f}", r[-1]) for r in rows],
    )
    doc.table(
        ["Run", "Selector", "Matched", *QUALITY],
        [(c["id"], m, c["info"][m]["quality"]["n"], *qmean([c], [m])) for c in cs for m in MODELS],
    )
    doc.head("Common environment matrices")
    doc.text(
        "Each cell is absolute EV of the column policy in the row environment. Only the final O4 row fixes actual choices. "
        "O2 is a sensitivity under count conditioning. The diagonal cannot establish superiority."
    )
    for g in ("total", "weekly", "season"):
        doc.head(g.title() + " objective", 3)
        doc.table(
            ["Evaluator", *CORE],
            [
                [w, *[float(np.mean([levels(c, g, m, w)[GOALS.index(g)] for c in cs])) for m in CORE]]
                for w in (*MODELS, "O2", "O4")
            ],
        )
        rows = []
        for m in CORE:
            changes = [k for c in cs for k in flips(c, g, m, "O4")]
            stability = [len(set(c["picks"][g][m])) for c in cs]
            rows.append(
                [
                    m,
                    *np.mean([levels(c, g, m) for c in cs], axis=0),
                    mean(changes),
                    changes.count(0),
                    stability.count(1),
                    ci(effect(cs, g, "O4", m)),
                ]
            )
        doc.table(
            ["Selector", *METRICS, "Flips vs O4", "Exact O4", "Unanimous cases", "O4 advantage"], rows
        )
        if g == "total":
            doc.plot("Total EV · fixed actual choices", [(r[0], r[3]) for r in rows[:8]])
            doc.plot(
                "Remaining opportunity · O4 minus policy",
                [(m, effect(cs, g, "O4", m)["mean"]) for m in CORE[:7]],
            )
    doc.text(
        "Flips count changed games per slate. Exact matches count case × seed pairs. Unanimity counts decisions with the same mask across seeds. "
        "First and paid columns use fractional rank mass. Points include invested weekly points."
    )
    doc.table(
        ["Goal", "World", "M2−M1", "M5−M2", "Shift−M1", "M2−Shift", "O2−M2", "O4−O2"],
        [
            [
                g,
                w,
                *[
                    ci(effect(cs, g, a, b, w))
                    for a, b in [
                        ("M2", "M1"),
                        ("M5", "M2"),
                        ("Shift", "M1"),
                        ("M2", "Shift"),
                        ("O2", "M2"),
                        ("O4", "O2"),
                    ]
                ],
            ]
            for g in GOALS
            for w in (*MODELS, "O2", "O4")
        ],
    )


def economics(doc, cs, stats):
    doc.head("Economic equivalence and downside")
    doc.text(
        "Absolute magnitude below 1 is negligible, 1 to below 5 marginal, 5 through 20 interesting and above 20 potentially material. "
        "Counts use strict thresholds 1 / 5 / 10 / 20 / 50. Losses use the negative thresholds. Excluded gains count cases with conditional upper bound below the threshold. "
        "A small mean with a wide interval is inconclusive. These screens describe the sampled policy, not a bound on the optimal value of information."
    )
    for goal in ("total", "weekly", "season"):
        rows = []
        for name, d in stats[goal].items():
            rows.append(
                [
                    name,
                    ci(d),
                    classification(d["mean"]),
                    d["median"],
                    d["min"],
                    d["max"],
                    d["seed_sd"],
                    *["/".join(map(str, d[k])) for k in ("wins", "losses", "ruled_out")],
                ]
            )
        doc.head(goal.title(), 3)
        doc.table(
            [
                "Δ",
                "Mean [MC]",
                "Magnitude",
                "Median",
                "Worst",
                "Best",
                "Seed SD",
                "Gains",
                "Losses",
                "Excluded gains",
            ],
            rows,
        )
    doc.head("Historical cases and opportunity by component")
    doc.text(
        "Each row uses the same total-optimized pair for the W and S breakdown. The last two columns instead optimize weekly and cumulative EV separately."
    )
    doc.table(
        ["Run", "Baseline", "O4−base", "ΔW", "ΔS", "Weekly objective", "Season objective"],
        [
            [
                c["id"],
                m,
                ci(diff(c, "total", "O4", m)),
                *[diff(c, "total", "O4", m, metric=k)["delta"] for k in GOALS[:2]],
                *[ci(diff(c, k, "O4", m)) for k in GOALS[:2]],
            ]
            for c in cs
            for m in CORE[:7]
        ],
    )
    doc.plot(
        "Case distribution · total O4−M2",
        [
            (f'Run {c["id"]}', diff(c, "total", "O4", "M2")["delta"])
            for c in sorted(cs, key=lambda c: diff(c, "total", "O4", "M2")["delta"])
        ],
    )
    doc.plot(
        "Weekly and cumulative opportunity · O4−M2",
        [(f'{c["id"]} {g}', diff(c, g, "O4", "M2")["delta"]) for c in cs for g in GOALS[:2]],
    )


def decomposition(doc, cs):
    doc.head("Counts versus identities")
    doc.text(
        "O2 receives only two sufficient counts per game. A suffix probability recursion conditions independent M2 categorical probabilities "
        "(favorite, dog, no submission) on both remaining totals, sampling each participant in turn. It preserves participant and submission priors. "
        "O2−M2 measures count revelation. O4−O2 adds identities including who abstained. Shift−M1 corrects an estimated aggregate. M2−Shift redistributes at fixed estimated share."
    )
    rows = []
    for g in GOALS:
        for a, b in (("O1", "N0"), ("M2", "O1"), ("O2", "M2"), ("O4", "O2"), ("O4", "M2")):
            d = effect(cs, g, a, b)
            rows.append([g, a + "−" + b, ci(d), d["median"], d["min"], d["max"]])
    doc.table(["Objective", "Information", "Mean [MC]", "Median", "Min", "Max"], rows)
    doc.plot(
        "Incremental historical information value",
        [
            (g + " " + a + "−" + b, effect(cs, g, a, b)["mean"])
            for g in GOALS
            for a, b in (("O2", "M2"), ("O4", "O2"))
        ],
    )
    doc.text(
        f"Nested model experiment. {WORLDS} independent M2 current fields per complete case. "
        "Start from M2, then condition on that simulated field’s counts, then fix every simulated entry. All three face that same field. "
        "The range reflects variation across realizations. Shared NFL draws prevent treating fields as independent MC replicates."
    )
    nested = []
    for g in GOALS:
        rows = []
        for c in cs:
            vals = []
            for r in range(WORLDS):
                f, k = f"full{r}", f"counts{r}"
                ds = [diff(c, g, a, b, f) for a, b in ((k, "M2"), (f, k), (f, "M2"))]
                vals.append([v["delta"] for v in ds])
                nested.append([g, c["id"], r, *map(ci, ds)])
            rows.extend(vals)
        a = np.array(rows)
        doc.table(
            [g, "Mean", "Median", "Min", "Max"],
            [
                [name, float(x.mean()), float(np.median(x)), float(x.min()), float(x.max())]
                for name, x in zip(("Counts", "Identity", "Both"), a.T)
            ],
        )
    doc.table(["Goal", "Run", "Field", "Counts", "Identity", "Both"], nested)


def curve(doc, cs):
    doc.head("Returns to additional information")
    doc.text(
        "Three independent random orderings of opponent-game cells per decision, nested within each ordering. "
        "Unrevealed cells retain M2. Reveals include verified non-submission. Separately, a binary signal has known symmetric reliability conditional on submission. "
        "Bayes updates the M2 side prior and leaves submission risk unchanged. Blank cells receive a signal from a prior-sampled latent side. "
        "Signal reliability is distinct from forecast accuracy. Neither treatment is a deployable forecast."
    )
    qrows = [[label, *qmean(cs, names)] for label, names in families()]
    doc.table(["Information", *QUALITY], qrows)
    for g in GOALS:
        rows = []
        for label, names in families():
            terms = average(names)
            terms["M2"] = terms.get("M2", 0) - 1
            d = pool([contrast(c, g, terms) for c in cs])
            changes = [x for c in cs for m in names for x in flips(c, g, m)]
            rows.append(
                [
                    label,
                    *np.mean([levels(c, g, m) for c in cs for m in names], axis=0)[:5],
                    mean(changes),
                    sum(x > 0 for x in changes) / len(changes),
                    ci(d),
                    effect(cs, g, "O4", "M2")["mean"] - d["mean"],
                    d["mean"],
                ]
            )
        doc.head(g.title(), 3)
        doc.table(
            [
                "Level",
                "W",
                "S",
                "Total",
                "W first",
                "S first",
                "Flips",
                "Changed fraction",
                "Δ vs M2",
                "Left to O4",
            ],
            [r[:-1] for r in rows],
        )
        doc.plot(g.title() + " EV by reveal fraction", [(r[0], r[1 + GOALS.index(g)]) for r in rows[:6]])
        if g == "total":
            doc.plot(
                "Accuracy / log loss vs total Δ",
                [(f"{q[1]:.3f} / {q[4]:.3f}", r[-1]) for q, r in zip(qrows, rows)],
            )


def targeted(doc, cs):
    doc.head("Whose information matters")
    doc.text(
        "The 6,000-path Legacy pilot uses highest cover. Relevance is the chance that removing an opponent increases our prize, before any reveal. "
        "Season and weekly rows use raw probability thresholds in percent. Union adds all competitors tied or ahead cumulatively. "
        "TopS, topW and low use a tenth of the field rounded down by season, weekly or lowest maximum relevance. "
        "Every targeted participant has all open cells revealed. Each comparator reveals exactly as many randomly ordered cells in three permutations. "
        "No one leaves the scoring field. Capture is a ratio of mean gains, unbounded with sampling error and undefined for nonpositive opportunity."
    )
    names = [name for name, d in cs[0]["info"].items() if "people" in d]
    for g in GOALS:
        rows = []
        full = effect(cs, g, "O4", "M2")["mean"]
        plot = []
        for name in names:
            n = [c["info"][name]["people"] for c in cs]
            cells = [c["info"][name]["cells"] for c in cs]
            matches = [average([f"random{k}.{r}" for r in range(3)]) for k in n]
            target = effect(cs, g, name, "M2")
            gap = pool(
                [
                    contrast(c, g, {name: 1, **{m: -v for m, v in match.items()}})
                    for c, match in zip(cs, matches)
                ]
            )
            val = target["mean"]
            rows.append(
                [
                    name,
                    mean(n),
                    mean(cells),
                    ci(target),
                    val - gap["mean"],
                    ci(gap),
                    val / mean(n) if sum(n) else None,
                    val / mean(cells) if sum(cells) else None,
                    100 * val / full if full > 0 else None,
                ]
            )
            plot.append((name, gap["mean"]))
        doc.head(g.title(), 3)
        doc.table(
            [
                "Group",
                "People",
                "Cells",
                "Δ vs M2",
                "Random Δ",
                "Target−random",
                "EV/person",
                "EV/cell",
                "Capture %",
            ],
            rows,
        )
        doc.plot(g.title() + " · targeted minus matched random EV", plot)


def factors(doc, cs):
    doc.head("Market and opponent factorial")
    doc.text(
        "A and C split non-push mass equally. B and D use market probabilities. A/B use Yahoo and C/D the indicated individual model. "
        "The interaction is D−B−C+A. All final worlds retain the frozen market. Values compare decisions, with common final NFL uncertainty."
    )
    for g in GOALS:
        rows = []
        for m in ("M1", "M2", "M5"):
            for w in ("O4", "M1", "M2", "M5", "N0"):
                rows.append(
                    [
                        m,
                        w,
                        *[
                            ci(pool([contrast(c, g, terms, w) for c in cs]))
                            for terms in factorial(m).values()
                        ],
                    ]
                )
        doc.table([g, "World", *factorial("M2")], rows)


def segments(doc, cs, partial, synthetic):
    doc.head("Decision states and case studies")
    doc.text(
        "Weekly and cumulative ranks count strictly higher scores plus one. Cushion is the nearest nonnegative lead, zero for ties. "
        "Catch-up requires the weekly deficit to be no larger than the open count. Concentration is the top five share of summed removal probabilities. "
        "Disagreement is mean absolute M1−M2 among season rivals at 2.5% or tied/ahead, falling back to weekly relevance if empty. "
        "Weekly weight divides weekly EV by weekly plus season EV for the M2 total slate, excluding invariant future weekly awards."
    )
    rows = []
    for c in cs:
        w, s = (c["state"][g] for g in GOALS[:2])
        v = levels(c, "total", "M2")
        rows.append(
            [
                c["id"],
                c["week"],
                len(c["games"]),
                w["rank"],
                w["deficit"],
                c["catchable"],
                s["rank"],
                s["deficit"],
                s["cushion"],
                w["concentration"],
                s["concentration"],
                c["relevant"],
                c["disagreement"],
                float(v[0] / (v[0] + v[1])),
                ci(diff(c, "total", "O4", "M2")),
            ]
        )
    doc.table(
        [
            "Run",
            "Wk",
            "Open",
            "W rank",
            "W gap",
            "Catch",
            "S rank",
            "S gap",
            "Cushion",
            "W top5",
            "S top5",
            "Rivals",
            "Disagree",
            "W weight",
            "O4−M2",
        ],
        rows,
    )
    doc.plot(
        "Total opportunity by games left",
        [
            (f'{len(c["games"])} open · {c["id"]}', diff(c, "total", "O4", "M2")["delta"])
            for c in sorted(cs, key=lambda c: len(c["games"]))
        ],
    )
    subsets = []
    for name, predicate in [
        ("1–3 games", lambda r: r[2] <= 3),
        ("4–10 games", lambda r: 4 <= r[2] <= 10),
        ("11–13 games", lambda r: 11 <= r[2] <= 13),
        ("14+ games", lambda r: r[2] >= 14),
        ("Weeks 1–9", lambda r: r[1] <= 9),
        ("Weeks 10–13", lambda r: 10 <= r[1] <= 13),
        ("Week 14+", lambda r: r[1] >= 14),
        ("Weekly top five", lambda r: r[3] <= 5),
        ("Outside weekly top five", lambda r: r[3] > 5),
        ("Season leader", lambda r: r[6] == 1),
        ("Trailing", lambda r: r[6] > 1),
        ("Weekly impossible", lambda r: not r[5]),
    ]:
        sub = [c for c, r in zip(cs, rows) if predicate(r)]
        subsets.append(
            [name, len(sub), *[ci(effect(sub, g, "O4", "M2")) if sub else "unavailable" for g in GOALS]]
        )
    doc.table(["State", "Cases", "Weekly", "Season", "Total"], subsets)
    ordered = sorted(cs, key=lambda c: diff(c, "total", "O4", "M2")["delta"])
    for c in (ordered[0], ordered[-1]):
        doc.text(
            f'Run {c["id"]}, week {c["week"]}, {len(c["games"])} open. '
            f'Total O4−M2 {ci(diff(c,"total","O4","M2"))}. Count revelation contributed '
            f'{ci(diff(c,"total","O2","M2"))}, followed by identities {ci(diff(c,"total","O4","O2"))}. '
            f'The paired masks changed {flips(c,"total","O4")} games by repetition.'
        )
    doc.head("Partial evidence only", 3)
    doc.text(
        "These scenarios condition on verified games and use ordinary pooled forecasts for the rest. The full-information ceiling is unavailable. "
        "Forecast scores cover only known submitted cells. Do not pool these estimates with complete rows."
    )
    doc.table(
        ["Run", "Model", "Matched", *QUALITY, "Partial−model W", "Partial−model S", "Partial−model T"],
        [
            [
                c["id"],
                m,
                c["info"][m]["quality"]["n"],
                *qmean([c], [m]),
                *[ci(diff(c, g, "O4", m)) for g in GOALS],
            ]
            for c in partial
            for m in MODELS
            if "O4" in c["worlds"]
        ],
    )
    doc.head("Synthetic mechanisms, separate from history")
    doc.text(
        f"Fictional last regular week, {TRIALS} sampled current fields each, full minus prior under that field, three search seeds. "
        "Ranges are across fields. Future playoffs, fractional ties and the configured prizes remain. Synthetic membership and forecasts are independent of actual participants. "
        "Aligned and split vary the first three competitors’ side probabilities. The safe lead applies to the season only. "
        "Weekly-out trails the leaders by six with three left. Different states are illustrative and cannot establish a historical state effect."
    )
    doc.table(
        ["State", "Open", "Goal", "Mean", "Median", "Min", "Max", "Mean MC SE", "Seconds/state"],
        [
            [
                s["name"],
                s["width"],
                g,
                mean(v),
                median(v),
                min(v),
                max(v),
                mean(r["se"] for r in rs),
                s["seconds"],
            ]
            for s in synthetic
            for g, rs in s["effects"].items()
            for v in [[r["delta"] for r in rs]]
        ],
    )
    doc.plot(
        "Synthetic total opportunity by state",
        [(s["name"], mean(r["delta"] for r in s["effects"]["total"])) for s in synthetic],
    )


def appendix(doc, all_cases, run):
    doc.head("Performance and reproducibility")
    p = run["pilot"]
    doc.text(
        f'Pilot width {p["width"]}, 20k common draws. Generation {p["generation"]:.2f}s, application {p["draw"]:.2f}s, '
        f'three exhaustive rankings {p["scoring"]:.2f}s, released v0.9.0 checks {p["released"]:.2f}s, peak {p["peak"]:.0f} MiB. '
        f'All ten masks and values agreed per objective. Historical wall time {run["wall"]:.1f}s, {run["workers"]} workers. '
        "Peak RSS is per process and may include an earlier case. See research/A4.md for reproduction, numerical checks and scope limits."
    )
    doc.table(
        ["Run", "Unique selectors", "Search s", "Validation s", "Holdout s", "Wall s", "Peak MiB"],
        [
            [
                c["id"],
                c["unique"],
                *[sum(r[k] for r in c["fit"]) for k in ("search", "validation")],
                c["evaluation"],
                c["wall"],
                c["peak"],
            ]
            for c in all_cases
        ],
    )
    doc.head("Slate and paired evidence appendix")
    doc.text(
        "Decimal masks use bit zero for the first matchup. One picks the underdog. Tables include all repeated choices, O4-world metrics and paired objective changes against Legacy. "
        "Week 16 uses only the partial environment. Full final mask means and covariance matrices for every evaluator are in JSON."
    )
    for c in all_cases:
        doc.head(f'Run {c["id"]} · week {c["week"]}', 3)
        doc.text(" · ".join(f"{j} {a}/{b}" for j, (a, b) in enumerate(c["games"])))
        if "O4" not in c["worlds"]:
            doc.text("No verified reveal, so fixed-pick metrics are unavailable.")
            continue
        doc.table(
            ["Goal", "Policy", "Masks", "Flips vs M1", *METRICS, "Δ vs M1"],
            [
                [
                    g,
                    m,
                    ", ".join(map(str, c["picks"][g][m])),
                    mean(flips(c, g, m, "M1")),
                    *levels(c, g, m),
                    ci(diff(c, g, m, "M1")),
                ]
                for g in GOALS
                for m in CORE
            ],
        )


def secondary(cs):
    """Distribution checks for the principal information treatments."""
    rows = {}
    for g in GOALS:
        contrasts = {}
        for label, names in families():
            terms = average(names)
            terms["M2"] = terms.get("M2", 0) - 1
            contrasts[label + " vs M2"] = pool([contrast(c, g, terms) for c in cs])
        for name, d in cs[0]["info"].items():
            if "people" not in d:
                continue
            paired = []
            for c in cs:
                k = c["info"][name]["people"]
                random = average([f"random{k}.{r}" for r in range(3)])
                paired.append(contrast(c, g, {name: 1, **{m: -v for m, v in random.items()}}))
            contrasts[name + " vs random"] = pool(paired)
        for label, terms in factorial("M2").items():
            contrasts[label] = pool([contrast(c, g, terms) for c in cs])
        rows[g] = contrasts
    return rows


def sensitivity(doc, stats):
    doc.head("Downside of additional information treatments")
    doc.text(
        "Each comparison uses the common O4 evaluator. Counts give cases beyond 1 / 5 / 10 / 20 / 50 units. Factorial effects use M2."
    )
    for g, items in stats.items():
        doc.table(
            [g, "Mean [MC]", "Median", "Worst", "Best", "Seed SD", "Gains", "Losses"],
            [
                [
                    k,
                    ci(d),
                    d["median"],
                    d["min"],
                    d["max"],
                    d["seed_sd"],
                    *["/".join(map(str, d[key])) for key in ("wins", "losses")],
                ]
                for k, d in items.items()
            ],
        )


def assemble():
    index = read(CACHE / "index.json")
    cases = [read(Path(p) / "result.json") for p in index.pop("paths")]
    complete = [c for c in cases if not c["pending"]]
    synth = [read(CACHE / f"synthetic-{j}.json") for j in range(len(STATES))]
    return dict(
        run=index,
        cases=cases,
        synthetic=synth,
        summary=summary(complete),
        secondary=secondary(complete),
        metrics=METRICS,
        goals=GOALS,
        repetitions=REPS,
        simulated_fields=WORLDS,
    )


def main():
    from .a4_findings import interpretation

    data = assemble()
    cases = data["cases"]
    cs = [c for c in cases if not c["pending"]]
    partial = [c for c in cases if c["pending"]]
    doc = Book()
    doc.head("A4 · Economic value of opponent information · Private", 1)
    interpretation(doc, cs, data)
    coverage(doc, cases, data["run"]["excluded"])
    models(doc, cs)
    economics(doc, cs, data["summary"])
    decomposition(doc, cs)
    curve(doc, cs)
    targeted(doc, cs)
    segments(doc, cs, partial, data["synthetic"])
    factors(doc, cs)
    sensitivity(doc, data["secondary"])
    appendix(doc, cases, data["run"])
    save(ROOT / (PREFIX.name + "-results.json"), data)
    doc.write()


if __name__ == "__main__":
    main()
