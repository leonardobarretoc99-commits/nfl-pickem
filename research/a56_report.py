"""Private A5/A6 documents. No store, fitting, or new simulations."""
from statistics import mean, median
import numpy as np
from pickem.update import atomic_write
from .a56 import ROOT, read, save, delta, METRICS, GOALS
from .a4_report import Book
from .a4_synthetic import STATES
from .a6 import WORLDS
from .a5 import SCHEDULES

STATIC = "F0totalstatic"
ROLL = "F0totalevery"
ADAPT = "F0adaptive0"
COMBINED = [STATIC, ROLL, "F1totalevery", ADAPT, "F1adaptive0"]
MODELS = (*WORLDS, "Mean")
CUTS = (1, 5, 10, 20, 50)


def report_files(book):
    css = """
    body{font:16px/1.55 system-ui;max-width:72rem;margin:auto;padding:1rem;background:#f5f8fa;color:#182e43}
    h1,h2,h3{line-height:1.22}h2{margin-top:2rem;border-top:3px solid #08746f;padding-top:1rem}
    p{max-width:84ch}figure,.scroll{background:white;margin:1rem 0;padding:.8em;border-radius:.4em}
    .scroll{overflow:auto;max-height:65vh}table{border-spacing:0;font-size:.86em;text-align:right;white-space:nowrap}
    td,th{padding:.36em .65em;border-bottom:1px solid #e2e7ee}th{background:#17354a;color:white;position:sticky;top:0;z-index:1}
    td:first-child{position:sticky;left:0;background:#ebf4f7;text-align:left}
    figcaption{font-weight:bold}.bar{display:grid;grid-template-columns:minmax(6em,25%) 1fr 6em;gap:.6em;align-items:center;font-size:.85em;padding:.28em 0}
    .rail{position:relative;background:#edf5f6;height:.9em}.rail i,.rail b{position:absolute;height:100%}
    .rail b{width:1px;background:#17354a}strong{text-align:right;font-variant-numeric:tabular-nums}
    @media(max-width:480px){body{font-size:14px;padding:.5em}figure{padding:.45em}.bar{font-size:.81em}}
    """
    base = ROOT / "adaptive-future-research"
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Adaptive decisions and future risk · Private</title><style>'
        + css
        + "</style><body>"
    )
    atomic_write(base.with_suffix(".md"), "\n\n".join(book.md) + "\n", replace=True)
    atomic_write(base.with_suffix(".html"), html + "\n".join(book.html) + "</body></html>", replace=True)


def assemble():
    index = read("index.json")
    cases = []
    for i in index["ids"]:
        case = read(f"{i}/a6.json")
        case["seq"] = read(f"{i}/a5.json")
        if i < 1000:
            case["last"] = read(f"{i}/last.json")
        else:
            case["synthetic"] = STATES[i - 1000]
        cases.append(case)
    return dict(
        index=index,
        skill=read("skill.json"),
        seq=read("sequential.json"),
        last=read("last.json"),
        metrics=METRICS,
        cases=cases,
    )


def seq(c, w="F0", mode="main"):
    return c["seq"]["runs"][mode]["worlds"][w]


def static(c, w="F0", g="total", model="M1"):
    return c["results"][model]["worlds"][w][g]


def level(row, m):
    return np.array(row["means"][row["names"].index(m)])


def late(c, ix=2):
    x = np.array(c["last"]["clusters"])[:, ix]
    return float(x.mean()), float(x.std(ddof=1) / np.sqrt(len(x)))


def combine(items):
    d, se = zip(*items)
    return mean(d), float(np.linalg.norm(se) / len(d))


def ci(pair, z=2.10):
    d, se = pair
    return f"{d:+.2f} [{d-z*se:+.2f}, {d+z*se:+.2f}]"


def economic(items):
    x = [d for d, se in items]
    loss = np.maximum(0, -np.array(x))
    return [
        ci(combine(items)),
        median(x),
        min(x),
        max(x),
        float(loss.mean()),
        float(np.percentile(loss, 90)),
        *["/".join(str(sum(sign * d > t for d in x)) for t in CUTS) for sign in (1, -1)],
    ]


def economic_table(b, comparisons):
    b.table(
        [
            "Contrast",
            "Mean and interval",
            "Median",
            "Worst",
            "Best",
            "Loss",
            "P90 loss",
            "Gains",
            "Declines",
        ],
        [[name, *economic(items)] for name, items in comparisons.items()],
    )


def summary(cs):
    return {s: combine([delta(seq(c), "F0total" + s, STATIC) for c in cs]) for s in SCHEDULES}


def opening(b, cs):
    stats = summary(cs)
    last = combine([late(c) for c in cs])
    sub = [c for c in cs if ADAPT in seq(c)["names"]]
    recourse = combine([delta(seq(c), ADAPT, ROLL) for c in sub])
    b.head("A5–A6 · Adaptive decisions and future risk · Private", 1)
    b.head("Development decision")
    b.text(
        "Freeze the v0.9 decision engine for v1.0. Choose A5 B provisionally and A6 B. Prioritize ordinary reruns, fresh-input checks, clear uncertainty reporting and deployment. Keep Yahoo changes manual."
    )
    b.text(
        f'Every-window rolling gained {ci(stats["every"])} payout units per frozen decision over setting one slate. '
        f'The higher-precision Monday check gained {ci(last)}. The ratio of these two estimates is {100*last[0]/stats["every"][0]:.0f}%. '
        "They come from separate simulation designs. This is an indicative share, with no guarantee of a comparable fraction in a new week."
    )
    b.text(
        f"Anticipating recourse at the opening window added {ci(recourse)} over rolling across {len(sub)} historical starts. "
        "The short action list and small rollout budget leave the global optimum unknown. No positive incremental gain was established. "
        "A sampled loss measures this approximation and its search uncertainty. A fully optimal controller could always imitate rolling."
    )
    ranges = np.array([np.ptp([level(static(c, w), "F0") for w in WORLDS], axis=0) for c in cs])
    b.text(
        f"At the same F0 picks the mean within-case scenario ranges were {100*ranges[:,4].mean():.2f} percentage points for season first and "
        f"{100*ranges[:,6].mean():.2f} for season paid rank. Average rank spanned {ranges[:,7].mean():.2f} places. "
        "The changes in reported outlook are more consequential than the average differences between current policies evaluated under the same assumptions."
    )
    without_boost = np.mean(
        [np.ptp([level(static(c, w), "F0") for w in WORLDS if w != "F4"], axis=0) for c in cs], axis=0
    )
    weeks = sorted({c["week"] for c in cs})
    equal_week = mean(summary([c for c in cs if c["week"] == w])["every"][0] for w in weeks)
    b.text(
        f"Removing F4, the assumed two-point increase in future user accuracy, narrows the respective ranges "
        f"to {100*without_boost[4]:.2f} and {100*without_boost[6]:.2f} percentage points. "
        "These are scenario spreads. There is no evidence that the user can attain the F4 improvement."
    )
    b.text(
        f"Giving each week equal weight yields {equal_week:+.2f} for rolling. Restricting the analysis "
        f"to complete grids yields {summary([c for c in cs if not c['pending']])['every'][0]:+.2f}. "
        "These are model-based counterfactuals from overlapping decisions. No figure is a realized profit "
        "or an additive seasonal return. Intervals describe simulation error only."
    )
    b.head("Recommended operating rule")
    b.text(
        "Save the initial slate. Recheck before the last Monday lock with fresh manually saved pages, and after major score changes when a weekly or cumulative prize is in play. "
        "Allow extra time for acquisition, reconciliation, optimizer runtime and review. If a page is stale, a result is pending or a deadline has passed, preserve the last valid selections. "
        "The exact trigger threshold remains exploratory. Do not assume every afternoon game has settled by prime time."
    )
    b.text(
        "Promote deadline reminders, snapshot freshness checks, revision comparisons and a future-assumption range beside conditional season probabilities. "
        "Close further numerical search tuning for this release. Defer a dynamic solver, persistent skill fitting, matchup-level playoff forecasting and robust objectives. "
        "Collect timestamped late revisions, including short slates and actual playoff starts, then revisit if independent weeks show a repeatable incremental advantage above five units."
    )


def audit(b, cs, index):
    b.head("Production audit and evidence boundary")
    b.text(
        "v0.9.0 decision.validate_week and evaluate_slate jointly optimize all upcoming games. A fixed locked pick and its revealed rivals are scored under a still uncertain NFL result. "
        "Graded points enter the weekly starting score, and pushes earn zero. Awaiting Yahoo grades, missing reveals and unknown states stop a production decision. "
        "A new input revision can rerun the same static optimizer, while identical completed work can be reused. Its first search has no future state-dependent action or recourse term. "
        "S1 simulates the effect of invoking this capability repeatedly. S2 adds an explicit opening decision about later flexibility."
    )
    keys = [key for c in cs for key in c["keys"]]
    n = sum(not c["pending"] for c in cs)
    b.text(
        f'{len(cs)} frozen decisions across {len(set(c["week"] for c in cs))} weeks contain {len(keys)} editable game appearances, {len(set(keys))} distinct games and {len(keys)-len(set(keys))} repeat appearances. '
        f"{n} complete post-lock grids. All initial prices and standings passed replay. "
        "Flagged prior totals match the earlier clean snapshot and current points reconcile to the graded marks despite a timing flag. "
        "No newly eligible stored decisions, historical one-to-three-game starts or playoff starts were found. "
        "No later quote is used. Group captures are sparse and cannot reconstruct a full historical sequence of settlements."
    )
    b.table(
        [
            "Run",
            "Week",
            "Initial UTC",
            "Games",
            "Windows",
            "Unknown",
            "Timing",
            "Week rank",
            "Gap",
            "Season rank",
            "Gap",
            "Rivals",
            "W top5",
            "S top5",
            "Catchable",
        ],
        [
            [
                c["id"],
                c["week"],
                c["at"],
                len(c["games"]),
                len(set(c["locks"])),
                len(c["pending"]),
                c["timing"],
                *[c["state"][k][x] for k in GOALS[:2] for x in ("rank", "deficit")],
                c["relevant"],
                *[c["state"][k]["concentration"] for k in GOALS[:2]],
                c["catchable"],
            ]
            for c in cs
        ],
    )
    b.text(
        "Rivals here use the A4 season screen at 2.5% including those tied or ahead, falling back to weekly when empty. The change trigger uses their union with weekly qualifiers. Top five concentration is the share of summed removal probabilities. A tie for the lead has gap zero."
    )
    b.table(["Excluded run", "Reason"], index["excluded"].items())
    b.head("Archived observations at each distinct capture", 3)
    b.text(
        "First affected deadline per available Group capture. Counts refer only to previously locked games in this starting slate. A later capture gives an observation bound, never an inferred exact reveal or settlement time."
    )
    rows = []
    for c in cs:
        seen = set()
        for t, o, a, l, r, g in c["observed"]:
            if a not in seen:
                rows.append([c["id"], t, o, a, l, r, g])
                seen.add(a)
    b.table(["Run", "Deadline UTC", "Observed", "Acquired", "Prior locks", "Revealed", "Settled"], rows)
    b.head("Sequential formulation and exact checks")
    b.text(
        "At deadline t the information H includes the initial prices, scores, irrevocable earlier picks, eligible reveals and settled outcomes. "
        "The action a fixes that deadline’s group. V(t,H) = max over a of E[V(t+1,H next) given H,a]. "
        "At the end V is the fractional prize payout including future weekly and season awards. The expectation averages possible new observations before later choices. "
        "Static selection maximizes the expectation of one fixed slate. Rolling repeats this operation using each new H."
    )
    b.text(
        "Exact examples assume one rival always chooses side zero and one unit is split on ties. The p vector is the chance of side zero. Initial gap is user minus rival. First action digits correspond to simultaneous locks."
    )
    b.table(
        ["Case", "p", "Lock", "Settles", "Gap", "S0", "S1", "S2", "First S0", "First S2"],
        [
            [
                d["name"],
                d["p"],
                d["lock"],
                d["settle"],
                d["gap"],
                *[v[0] for v in d["result"].values()],
                d["result"]["S0"][1],
                d["result"]["S2"][1],
            ]
            for d in index["pilot"]["exact"]
        ],
    )
    b.text(
        "In the rolling example, oppose first. With probability .70 a lead can be protected by matching. After a loss, opposing again has .60 chance of a tie. Value = .70 + .30 × .60 × .50 = .79. "
        "Swap the two probabilities. Static selection matches first, then opposes for .70. Adaptive selection opposes first, worth .60 + .40 × .70 × .50 = .74. Overlap removes the opportunity to react to a result."
    )
    b.text(
        "Simulation protocol. Assume opponent choices are visible at kickoff and grades four hours after kickoff. All deadlines use the archived lock, five minutes before kickoff. "
        "Outcomes in progress are resampled. The slow check waits five hours. Concurrent games lock together. S0 and S1 share the same opening decision. "
        "Opening search uses 20k paths, exhaustive A4 Walsh scoring, ten finalists and 50k fresh validation. Two static repetitions. "
        "Later searches score all suffixes through six games, otherwise the incumbent, single changes and projected initial finalists. "
        "They use 2,048 search and 4,096 validation draws. The adaptive rollout compares at most four opening actions on 72 separate histories, followed by rolling. "
        "Its later actions use the same procedure as S1. There is no full-season dynamic program."
    )
    b.text(
        "Sequential evaluation starts with a holdout value for the provisional slate. Each revision adds the paired conditional expected difference between the new and old full plans on 1,024 fresh continuations. "
        "By iterated expectation these corrections telescope to the policy value. Histories share latent NFL and opponent paths. "
        "20 independent clusters of eight outer histories share evaluations within cluster. Approximate intervals use ±2.10 cluster standard errors, conditional on fitted policies. "
        "Main sequential absolute baselines therefore differ from the separate 100k static estimates. A6 uses the same conservative multiplier on paired path errors. "
        "No interval covers historical variation, optimization error, model uncertainty or multiple comparisons."
    )


def rolling(b, cs):
    b.head("A5 · Rolling reoptimization")
    stats = summary(cs)
    names = list(seq(cs[0])["names"])[:11]
    rows = []
    for name in names:
        vals = np.mean([level(seq(c), name) for c in cs], axis=0)
        counts = [
            np.sum(c["seq"]["runs"]["main"]["counts"][seq(c)["names"].index(name)], axis=0) for c in cs
        ]
        rows.append([name, *vals, *np.mean(counts, axis=0)])
    b.text(
        "Each name gives the future model, objective and schedule. First and paid represent fractional tie mass. Rank is expected cumulative rank with midpoint tie placement. "
        "The last four columns count reruns, revisions changing any provisional pick, total edits including reversals and final differences from initial picks."
    )
    b.table(["Policy", *METRICS, "Reruns", "Revisions", "Edits", "Final flips"], rows)
    b.plot("Expected total payout by schedule", [(r[0][7:], r[3]) for r in rows[4:]])
    b.plot("Incremental rolling value by schedule", [(s, v[0]) for s, v in stats.items()])
    b.text(
        "Settled means a single rerun at the first deadline after the largest window settles. Sunday and Monday denote the respective evening locks in Eastern time. "
        "Nights covers both. Trigger reruns when the relative gap to any initially relevant rival has moved by at least two settled points from the opening. "
        "It can fire repeatedly. All schedules use identical information at a given deadline."
    )
    b.table(
        ["Run", *SCHEDULES],
        [[c["id"], *[ci(delta(seq(c), "F0total" + s, STATIC)) for s in SCHEDULES]] for c in cs],
    )
    b.head("Economic thresholds and risk", 3)
    b.text(
        "Interpret magnitudes below 1 as negligible, 1 to below 5 as marginal, 5 through 20 as interesting, above 20 as potentially material and above 50 as a large conditional opportunity. "
        "Gains and declines count case estimates strictly beyond 1 / 5 / 10 / 20 / 50. Loss is the positive part of minus the paired case effect, with zeros included. "
        "These are decision-level losses relative to the named reference, not frequencies of realized prize losses."
    )
    comparisons = {s: [delta(seq(c), "F0total" + s, STATIC) for c in cs] for s in SCHEDULES}
    for k, g in enumerate(GOALS[:2]):
        comparisons[g + " goal"] = [delta(seq(c), "F0" + g + "every", "F0" + g + "static", k) for c in cs]
        comparisons[g + " part of total"] = [delta(seq(c), ROLL, STATIC, k) for c in cs]
    comparisons["Monday 50k"] = [late(c) for c in cs]
    economic_table(b, comparisons)
    b.head("Timing, workload and competitive states")
    b.text(
        "Every-window schedule under total EV. The paired correction values a revision to the provisional slate at that moment. Later changes can reverse earlier ones. "
        "Times measure shared simulation and evaluation by window, not a production latency estimate. The cost plot uses the mean number of extra optimizer invocations."
    )
    b.plot(
        "Additional runs per decision / schedule versus incremental EV",
        [(f"{r[9]:.1f} / {r[0][7:]}", stats[r[0][7:]][0]) for r in rows[5:]],
    )
    stages = []
    for c in cs:
        main = c["seq"]["runs"]["main"]
        idx = seq(c)["names"].index(ROLL)
        for k, s in enumerate(c["seq"]["stages"][1:], 1):
            cnt = main["counts"][idx][k]
            stages.append(
                [
                    c["id"],
                    s["time"],
                    len(s["opened"]),
                    len(s["group"]),
                    len(s["seen"]),
                    len(s["done"]),
                    *cnt[1:],
                    main["stage_gain"][k][0][idx],
                    main["stage_seconds"][k],
                ]
            )
    b.table(
        [
            "Run",
            "UTC lock",
            "Open",
            "Locking",
            "Seen",
            "Settled",
            "P(change)",
            "Edits",
            "Lock flips",
            "EV correction",
            "Seconds",
        ],
        stages,
    )
    bins = [
        [n, len(v), mean(v)]
        for n in sorted({r[2] for r in stages})
        for v in [[r[-2] for r in stages if r[2] == n]]
    ]
    b.table(["Games left", "Windows", "Mean EV correction"], bins)
    b.plot("Revision value by games left", [(f"{n} left", v) for n, _, v in bins])
    groups = []
    for label, pred in [
        ("≤5 windows", lambda c: len(set(c["locks"])) <= 5),
        ("6+ windows", lambda c: len(set(c["locks"])) > 5),
        ("Weekly top five", lambda c: c["state"]["weekly"]["rank"] <= 5),
        ("Weekly outside five", lambda c: c["state"]["weekly"]["rank"] > 5),
        ("Season lead or tie", lambda c: c["state"]["season"]["rank"] == 1),
        ("Season deficit", lambda c: c["state"]["season"]["rank"] > 1),
        ("At most 5 rivals", lambda c: c["relevant"] <= 5),
        ("More than 5 rivals", lambda c: c["relevant"] > 5),
        ("Season concentration ≥90%", lambda c: c["state"]["season"]["concentration"] >= 0.9),
        ("Weekly concentration ≥25%", lambda c: c["state"]["weekly"]["concentration"] >= 0.25),
        ("Weekly unreachable", lambda c: not c["catchable"]),
        ("Complete reveals", lambda c: not c["pending"]),
    ]:
        sub = [delta(seq(c), ROLL, STATIC) for c in cs if pred(c)]
        groups.append([label, len(sub), combine(sub) if sub else None])
    b.table(["State", "Cases", "Rolling Δ"], [[s, n, ci(v) if v else "unavailable"] for s, n, v in groups])
    b.plot("Rolling EV by competitive state", [(s, v[0]) for s, n, v in groups if n])
    b.head("Higher precision late decision")
    b.text(
        "By the last Monday deadline earlier games are assumed settled. Both choices fit the shortlist so validation decides. Integrate the favorite, underdog and push branches analytically. "
        "Compare 4,096 and 50,000 validation paths on 192 new histories in 24 clusters with independent 4,096-path conditional evaluation. The two rules share test draws. The underlying static slate is fixed."
    )
    b.table(
        ["Run", "Δ 4096", "Switch rate", "Δ 50k", "Switch rate", "Seconds"],
        [
            [
                c["id"],
                ci(late(c, 0)),
                c["last"]["mean"][1],
                ci(late(c)),
                c["last"]["mean"][3],
                c["last"]["seconds"],
            ]
            for c in cs
        ],
    )
    b.text(
        "Convergence probes use two Sunday starts. Precision raises the inner budget fourfold. Repeat changes both the opening and continuation seeds. Slow changes the assumed grading delay. "
        "Each probe has 12 clusters of eight new histories. Differences also reflect outer simulation error."
    )
    b.table(
        ["Run", "Test", "Search", "Validation", "Every−static", "Seconds"],
        [
            [
                c["id"],
                m,
                v["n"],
                v["validation"],
                ci(delta(seq(c, mode=m), ROLL, STATIC), 2.21),
                v["seconds"],
            ]
            for c in cs
            if "precision" in c["seq"]["runs"]
            for m, v in c["seq"]["runs"].items()
            if m != "train"
        ],
    )


def combined(b, cs, synthetic):
    b.head("Anticipation and combined experiments")
    b.text(
        "C0 is static F0. C1 rolls using F0. C2 rolls using equal skills F1. C3 and C4 use opening rollout under F0 and F1 respectively. "
        "Sunday starts, a Thursday start and two fictional two-game races test different opportunities. Columns are paired total changes from C0 in the named common evaluation environment. "
        "The last two contrasts isolate explicit planning from rerunning. Static F0 and rolling F1 can start from different slates."
    )
    for group, title in (
        (cs, "Historical starts, simulated trajectories"),
        (synthetic, "Synthetic starts only"),
    ):
        sub = [c for c in group if ADAPT in seq(c)["names"]]
        b.head(title, 3)
        rows = []
        for c in sub:
            for w in ("F0", "F1"):
                r = seq(c, w)
                rows.append(
                    [
                        c.get("synthetic", c["id"]),
                        w,
                        level(r, STATIC)[2],
                        *[ci(delta(r, m, STATIC)) for m in COMBINED[1:]],
                        ci(delta(r, ADAPT, ROLL)),
                        ci(delta(r, "F1adaptive0", "F1totalevery")),
                    ]
                )
        b.table(["Case", "World", "C0", "C1 Δ", "C2 Δ", "C3 Δ", "C4 Δ", "C3−C1", "C4−C2"], rows)
        if group is cs:
            b.plot(
                "Explicit adaptive increment over rolling",
                [(f'{c["id"]} / {w}', delta(seq(c, w), ADAPT, ROLL)[0]) for c in sub for w in ("F0", "F1")],
            )
            economic_table(
                b,
                {
                    f"{w} C{i}−C{j}": [delta(seq(c, w), COMBINED[i], COMBINED[j]) for c in sub]
                    for w in ("F0", "F1")
                    for i, j in [(1, 0), (2, 1), (3, 1), (4, 2), (4, 3)]
                },
            )
    b.text(
        "Only one historical F0 rollout changed the initial action. Its negative holdout estimate is consistent with limited rollout accuracy. "
        "The other two reproduced ordinary rolling exactly. There is no consistent evidence that a new future model is a prerequisite for recourse, or that the modifications reinforce each other."
    )
    b.head("Synthetic states and privileged references")
    b.text(
        "Fictional final regular week using configured payouts, 99% submission, 51% future accuracy, six-hour lock spacing and a simulated playoff tail. "
        "The safe lead has only one window. Weekly out cannot catch the leaders. The split state separates three leading competitors’ side probabilities. "
        "These rows illustrate mechanisms and contribute no additional historical observations."
    )
    b.table(
        ["State", "Open", "Static", "Rolling", "Total Δ", "Weekly goal Δ", "Season goal Δ"],
        [
            [
                c["synthetic"],
                len(c["locks"]),
                level(seq(c), STATIC)[2],
                level(seq(c), ROLL)[2],
                ci(delta(seq(c), ROLL, STATIC)),
                *[
                    ci(delta(seq(c), "F0" + g + "every", "F0" + g + "static", k))
                    for k, g in enumerate(GOALS[:2])
                ],
            ]
            for c in synthetic
        ],
    )
    b.text(
        "A4’s nondeployable opponent oracle used later eligible choices on six complete slates with market outcomes still uncertain. "
        "It gained 15.48 over Legacy under the revealed fields. This is a separate information law and cannot be subtracted from simulated rolling EV. "
        "The extreme outcome reference below wins all non-push editable games. It never selects or trains an ordinary policy. Later weeks remain uncertain."
    )
    b.table(
        ["Run", "Impossible foresight vs S0", "MC SE"],
        [[c["id"], c["seq"]["clairvoyance"][2], c["seq"]["clairvoyance_se"]] for c in cs],
    )


def future_audit(b, cs, skill):
    b.head("A6 · What the future simulator already does")
    b.text(
        "Production counts remaining games in the cutoff schedule, including bye weeks. The local regular season runs through week 18. "
        "Four later rounds contribute 6, 4, 2 and 1 games to cumulative points, with no weekly awards. A missing regular count fails validation. "
        "Current-week results never change the identity or number of future games in these trials. All future matchups are abstract."
    )
    b.table(
        ["Run", "Schedule capture UTC", "Future regular weeks and counts", "Playoff counts", "Games"],
        [
            [
                c["id"],
                c["schedule_at"],
                ", ".join(f"W{w} × {n}" for w, n in c["periods"] if w <= 18),
                [n for w, n in c["periods"] if w > 18],
                sum(n for w, n in c["periods"]),
            ]
            for c in cs
        ],
    )
    b.text(
        "Each future game has one shared fair side, 2.5% push risk and a common signal correct 55% of the time. Each entry follows that signal with probability 38%. "
        "Otherwise private accuracy compensates to preserve its conditional accuracy, clipped to 40–65%. The user always submits. Others have a historical submission rate shrunk by 24 opportunities toward a pooled estimate. "
        "The user’s projected policy is a fixed skill, without feedback from standings or explicit reruns. There is no independent per-player NFL result. "
        "Tied positions share prize mass uniformly. Weekly prizes in remaining regular weeks add an invariant future EV within a shared environment."
    )
    b.text(
        "F0 uses (wins + 45)/(graded submissions + 90). F1 fixes everyone at 50%. F2 uses 360 symmetric prior observations. "
        "F3 samples one Beta(wins + 45, losses + 45) skill per entry per trajectory for the whole horizon before clipping. "
        "F4 raises user skill two percentage points. F5 increases common following to 57%. F6 uses 30% on short regular weeks, 42% on full weeks and 55% in the playoffs. "
        "The schedule stress introduces different pick concentrations. It uses no later matchups or fabricated prices. No available pregame evidence justified matchup-specific skill adjustments."
    )
    b.head("Persistence of observed ATS records")
    rows = skill["rows"]
    b.text(
        f'Across {skill["people"]} opponents, the correlation of smoothed rates through week {skill["split"]} with later rates was {skill["correlation"]:.3f}. '
        "Earlier weeks were imported retrospectively. The chronological test fits on previous weeks only. Where a frozen decision exists the training history must also have been available by that cutoff. "
        "A symmetric empirical-Bayes prior estimates excess dispersion from earlier records. Pushes and missing picks are omitted. Outcomes cluster by game and entry. These scores are descriptive."
    )
    b.table(
        ["Specification", "Matched", "Brier", "Log loss"],
        [
            [
                m,
                sum(r["n"] for r in rows),
                *np.average([r["scores"][m] for r in rows], weights=[r["n"] for r in rows], axis=0),
            ]
            for m in ("F1", "F0", "F2", "EB")
        ],
    )
    b.table(
        ["Week", "Scored", "Missing", "Push games", "EB strength", "F0 Brier", "F2", "EB"],
        [
            [
                r["week"],
                r["n"],
                r["miss"],
                r["push"],
                r["eb"],
                *[r["scores"][m][0] for m in ("F0", "F2", "EB")],
            ]
            for r in rows
        ],
    )
    b.text(
        "Market check on matching editable games in the first retained run per settled week. Normalize for non-push probability. "
        "Tilt applies historical F0 skill odds to the chosen team’s market odds. Residuals split by prior accuracy at 50%. "
        "Results fluctuate across weeks and do not justify interpreting high standings as lasting skill."
    )
    b.table(
        [
            "Week",
            "Matched",
            "Observed",
            "Market",
            "Market Brier",
            "Tilt Brier",
            "High residual",
            "Low residual",
        ],
        [
            [
                r["week"],
                a["n"],
                a["observed"],
                a["market"],
                a["scores"][0],
                a["tilted"][0],
                a["high"],
                a["low"],
            ]
            for r in rows
            if (a := r["adjusted"])
        ],
    )


def fplots(b, cs):
    b.head("Future laws and today's decisions")
    b.text(
        "Rows are common evaluation laws. Columns identify the assumed future distribution used to select current picks. "
        "Each decision receives equal weight. Both selection seeds share the same independent 100,000-path holdout per environment. "
        "Mean selects from the union of shortlists by equally weighting validation EV across the seven laws. This weighting is a stress test. The objective remains expected payout."
    )
    for k, g in enumerate(GOALS):
        b.head(g.title() + " objective", 3)
        matrix = [[w, *[mean(level(static(c, w, g), m)[k] for c in cs) for m in MODELS]] for w in WORLDS]
        b.table(["World", *MODELS], matrix)
        if g == "total":
            b.plot("Cross-environment performance · Mean minus F0", [(r[0], r[-1] - r[1]) for r in matrix])
        rows = []
        for m in MODELS:
            choices = [
                (r[g][m] ^ r[g]["F0"]).bit_count() for c in cs for r in c["results"]["M1"]["choices"]
            ]
            rows.append(
                [
                    m,
                    sum(x > 0 for x in choices),
                    sum(choices),
                    mean(choices),
                    sum(len({r[g][m] for r in c["results"]["M1"]["choices"]}) > 1 for c in cs),
                    *[
                        ci(combine([delta(static(c, w, g), m, "F0", k) for c in cs]))
                        for w in ("F0", "F1", "F3")
                    ],
                ]
            )
        b.table(
            [
                "Selector",
                "Changed slates",
                "Flips",
                "Mean flips",
                "Seed disagreements",
                "Δ F0",
                "Δ F1",
                "Δ F3",
            ],
            rows,
        )
        if g == "total":
            b.plot("Total objective · changed slates out of 16", [(r[0], r[1]) for r in rows])
    b.text(
        "Future laws cannot affect current weekly scoring. Changing future user performance alters the absolute outlook including future weekly payouts, even if exactly the same current picks are retained."
    )
    b.head("Fixed F0 slates across alternative futures")
    rows = []
    for w in WORLDS:
        vals = np.mean([level(static(c, w), "F0") for c in cs], axis=0)
        changes = []
        for c in cs:
            by = c["results"]["M1"]["worlds"]
            a, z = (np.asarray(by[q]["relevance"]) for q in (w, "F0"))
            changes.append([np.max(np.abs(a - z)), np.sum((a >= 0.025) != (z >= 0.025))])
        rows.append([w, *vals, *np.mean(changes, axis=0)])
    b.table(["World", *METRICS, "Max rival shift", "Cross 2.5%"], rows)
    b.text(
        "Removal sensitivity uses the first F0 total recommendation. Rival shift is the case-mean largest absolute change in the probability of affecting a season award. Crossings count opponents whose raw relevance changes sides at 2.5%."
    )
    b.plot("Fixed picks · season paid rank probability (%)", [(r[0], 100 * r[7]) for r in rows])
    b.plot("Fixed picks · total payout by future assumption", [(r[0], r[3]) for r in rows])
    b.table(
        [
            "Run",
            "First min %",
            "First max %",
            "Paid min %",
            "Paid max %",
            "Rank min",
            "Rank max",
            "EV range",
            "Paid range ex F4 pp",
        ],
        [
            [
                c["id"],
                *[
                    float(f(v[:, j])) * scale
                    for j, scale in ((4, 100), (6, 100), (7, 1))
                    for f in (min, max)
                ],
                float(np.ptp(v[:, 2])),
                float(np.ptp(np.delete(v[:, 6], 4)) * 100),
            ]
            for c in cs
            for v in [np.array([level(static(c, w), "F0") for w in WORLDS])]
        ],
    )
    b.head("Economic robustness")
    b.text(
        "For each common future, compare selectors to the unchanged F0 optimizer. Regret uses the highest evaluation estimate among the tested selectors in each case and world. "
        "Because that reference uses the holdout maximum it is upward biased. It never enters candidate generation."
    )
    economic_table(
        b, {f"{w} / {m}": [delta(static(c, w), m, "F0") for c in cs] for w in WORLDS for m in MODELS[1:]}
    )
    regrets = []
    for m in MODELS:
        vals = [
            max(row["means"][j][2] for j in range(len(MODELS))) - level(row, m)[2]
            for c in cs
            for w in WORLDS
            for row in [static(c, w)]
        ]
        regrets.append([m, mean(vals), float(np.percentile(vals, 90)), max(vals)])
    b.table(["Policy", "Mean regret", "P90", "Worst"], regrets)
    b.text(
        "Within the F0 world, paired differences in current recommendations by selector. Tradeoffs reflect current weekly and cumulative awards. Probabilities are percentage-point changes. Rank increases are worse."
    )
    b.table(
        ["Run", "Policy", "Masks", "ΔW", "ΔS", "ΔTotal", "First pp", "Paid pp", "Rank Δ"],
        [
            [
                c["id"],
                m,
                [r["total"][m] for r in c["results"]["M1"]["choices"]],
                d[0],
                d[1],
                ci(delta(static(c), m, "F0")),
                100 * d[4],
                100 * d[6],
                d[7],
            ]
            for c in cs
            for m in MODELS
            for d in [level(static(c), m) - level(static(c), "F0")]
        ],
    )
    b.text(
        "Pooled-history sensitivity, holding opponent modeling fixed within each comparison. Mean here averages only F0, F1 and F3."
    )
    b.table(
        ["Run", "Evaluator", "F1−F0", "F3−F0", "Mean−F0"],
        [
            [c["id"], w, *[ci(delta(static(c, w, model="M2"), m, "F0")) for m in ("F1", "F3", "Mean")]]
            for c in cs
            if "M2" in c["results"]
            for w in ("F0", "F1", "F3")
        ],
    )


def runtime(b, data):
    b.head("Computation and limits")
    a = data["index"]["pilot"]
    v = data["seq"]["pilot"]
    b.text(
        f'Pilot on 2,000 paths across seven laws took {a["seconds"]:.2f}s for generation and {a["scoring"]:.3f}s for one three-objective Walsh search. Peak RSS {a["peak"]:.0f} MiB. '
        f'Top ten masks and scores matched the local v0.9.0 implementation. The 16-history rolling pilot took {v["seconds"]:.1f}s at {v["peak"]:.0f} MiB. '
        f'Two workers. Static grid {data["index"]["seconds"]:.1f}s, sequential grid {data["seq"]["seconds"]:.1f}s and Monday grid {data["last"]["seconds"]:.1f}s. '
        "Individual costs exclude some reconstruction and reporting. RSS is a process high-water mark."
    )
    b.table(
        ["Case", "Static wall s", "Rolling s", "Rollout fit s", "Peak MiB"],
        [
            [
                c.get("synthetic", c["id"]),
                c["wall"],
                c["seq"]["runs"]["main"]["seconds"],
                c["seq"]["runs"].get("train", {}).get("seconds", 0),
                max([c["peak"], *[r["peak"] for r in c["seq"]["runs"].values()]]),
            ]
            for c in data["cases"]
        ],
    )
    b.text(
        "The ranking of schedules is exploratory. Conditions and early deadlines overlap, and observations are concentrated late in the season. "
        "Restricting the wide suffix search and reusing finite inner banks can change action quality. A negative sampled effect cannot establish negative optimal information value. "
        "The four-hour rule is an assumption, not an assertion about actual games. No fresh-market comparison, full-season adaptive search, generalized skill fitting or conservative objective was attempted. "
        "These would confound the frozen-price question or expand work beyond the evidence. Detailed derivations and replay commands are in research/A5-A6.md."
    )


def main():
    data = assemble()
    cs = [c for c in data["cases"] if "synthetic" not in c]
    synthetic = [c for c in data["cases"] if "synthetic" in c]
    b = Book()
    opening(b, cs)
    audit(b, cs, data["index"])
    rolling(b, cs)
    combined(b, cs, synthetic)
    future_audit(b, cs, data["skill"])
    fplots(b, cs)
    runtime(b, data)
    data["schedule_delta_se"] = summary(cs)
    save(ROOT / "adaptive-future-results.json", data)
    report_files(b)


if __name__ == "__main__":
    main()
