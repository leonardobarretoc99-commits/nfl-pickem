"""Descriptive spectra, cross-period stability and team residuals for the complete roster."""
from collections import defaultdict
from math import sqrt
from pickem.opponent_evaluation import independent_count

import numpy as np

from pickem.monitor_metrics import mean, band, spread_bin, home_bin, BANDS, HOME, SPREAD
from pickem.monitor_views import pct, pp, num, safe
from pickem.opponent_models import Logistic, rows, SPECS
from .forecast import archive


def wilson(hits, n):
    if not n:
        return "N/A"
    p, z = hits / n, 1.96
    center = p + z * z / (2 * n)
    radius = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return "–".join(pct(x / (1 + z * z / n)) for x in (center - radius, center + radius))


def average(values):
    return mean([v for v in values if v is not None])


def correlation(pairs):
    pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
    if len(pairs) < 3 or min(np.std(pairs, axis=0)) == 0:
        return None
    return float(np.corrcoef(np.array(pairs).T)[0, 1])


def team_residual(items):
    observed = sum(y for y, q, p, w in items)
    expected = sum(p for y, q, p, w in items)
    variance = sum(p * (1 - p) for y, q, p, w in items)
    error = observed - expected
    return observed, expected, error, variance


def summary(items):
    if not items:
        return [0, "N/A", "N/A", "N/A", "N/A", "N/A"]
    y, q = zip(*items)
    common = [(a, b) for a, b in items if b is not None]
    return [
        len(items),
        pct(mean(y)),
        pct(1 - mean(y)),
        pct(average(q)),
        pp(mean(a - b for a, b in common)),
        wilson(sum(y), len(y)),
    ]


def count_tail(items):
    hits = sum(y for y, _, _, _ in items)
    pmf = independent_count([p for _, _, p, _ in items])
    return min(1.0, 2 * min(sum(pmf[: hits + 1]), sum(pmf[hits:])))


def split_shift(periods, key):
    a, b = [s[key] for s in periods]
    if min(len(a), len(b)) < 2:
        return None, None
    change = mean(b) - mean(a)
    se = sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))
    return change, change / se if se else None


def behavior(book, detail, store, through, names, rivals):
    data = archive(store, through, operator=True)
    people = sorted(names)
    samples = rows(data, None, labels=True)
    simple = Logistic(SPECS["pooled-tendencies"], people).fit(samples)
    teams = Logistic(SPECS["pooled-team"], people).fit(samples)
    expected = simple.predict(samples)
    by_person = defaultdict(list)
    by_team = defaultdict(list)
    for (ex, pid), p in zip(samples, expected):
        y = ex.outcome[pid]
        by_person[pid].append((ex, y, p))
        for team, f in ((ex.game.favorite, True), (ex.game.underdog, False)):
            q = ex.public
            by_team[pid, team].append(
                (y if f else 1 - y, q if f or q is None else 1 - q, p if f else 1 - p, ex.week)
            )
    tau2 = max(
        0,
        mean(
            (err * err - var) / len(items) ** 2
            for items in by_team.values()
            for _, _, err, var in [team_residual(items)]
        ),
    )
    cutoff = 0.05 / len(by_team)
    half = through // 2
    book.heading("B · Historical choices", major=True)
    book.note(
        f"{len(samples):,} submitted choices from {len(people)} participants, including the operator, "
        f"across {len(data)} revealed games. National shares here use the latest archived distribution. "
        "Early captures can be post-lock. This section describes the season. Forecast tests use separate cutoffs."
    )
    book.note(
        "The team-neutral fit uses pooled-tendencies on this same sample, controlling for national logit, "
        "favorite intercept, venue, spread, participant slopes and game controls. A second pooled-team fit "
        "adds shared and participant team coefficients. Both are descriptive. Unobserved teams have no estimate."
    )
    book.note(
        f"Team residual = actual − expected. Shrunk rate = residual/n × τ²/(τ² + V/n²), "
        f"V = sum p(1−p). Method-of-moments τ² = {tau2:.5f}, the nonnegative average excess squared "
        "residual rate. This empirical prior pools correlated teams and ignores fit uncertainty. "
        f"Across {len(by_team):,} pairs a Bonferroni screen uses doubled smaller Poisson-binomial tail ≤ {cutoff:.6f}. "
        "Small discrete counts and opposing teams make this a screening heuristic. Preferences cannot establish fandom."
    )
    detail.heading("Participant spectra and team comparisons", major=True)
    detail.note(
        "Favorite and home rows report their complementary sides. Home lines are negative for home favorites. "
        "Popularity bands are left-closed deciles with 100% included in the last. Empty groups contain no observations. "
        "National residuals are actual minus public on paired picks. Wilson 95% intervals describe binomial variation "
        "and omit temporal dependence. Interpret narrow slices and isolated extremes cautiously."
    )
    detail.note(
        "Early and late split after week " + str(half) + ". Weekly spread effect compares favorite residuals "
        "at ≥7 vs smaller lines. Team z uses conditional Bernoulli variance. β is the fitted individual team log-odds "
        "coefficient, before combining with the opposing team and shared effects."
    )
    summary_rows, stability, allteams = [], defaultdict(list), []
    shifts = []
    profiles = []
    priority = [pid for pid in people if pid in rivals] + [pid for pid in people if pid not in rivals]
    for pid in priority:
        name = names[pid]
        effects = teams.team_effects(pid)
        data_pid = by_person[pid]
        detail.heading(name)
        detail.html.append("<details><summary>Open participant analysis</summary>")
        groups = defaultdict(list)
        weekly = defaultdict(lambda: defaultdict(list))
        periods = [defaultdict(list), defaultdict(list)]
        for ex, y, p in data_pid:
            q = ex.public
            w = ex.week
            spread = ex.game.spread
            home = ex.common["home"]
            groups["Spread", spread_bin(spread)].append((y, q))
            groups["National", band(q)].append((y, q))
            stats = {
                "Favorite": y,
                "Alignment": None if q in (None, 0.5) else int(y == (q > 0.5)),
                "Favorite residual": None if q is None else y - q,
            }
            if home:
                h = y if home > 0 else 1 - y
                hq = q if home > 0 or q is None else 1 - q
                signed = -home * spread if spread is not None else None
                groups["Home line", home_bin(signed)].append((h, hq))
                groups["Home role", int(home < 0)].append((h, hq))
                stats.update({"Home": h, "Home residual": None if hq is None else h - hq})
            if spread is not None and q is not None:
                stats["Large" if spread >= 7 else "Small"] = y - q
            for k, v in stats.items():
                if v is not None:
                    weekly[w][k].append(v)
                    periods[int(w > half)][k].append(v)
        spectra = []
        for category, labels in (
            ("Spread", SPREAD),
            ("Home role", ("Home favored", "Home dog")),
            ("Home line", HOME),
            ("National", BANDS),
        ):
            points = []
            for i, label in enumerate(labels):
                items = groups[category, i]
                spectra.append([category, label, *summary(items)])
                points.append((label, len(items), [mean(a for a, b in items), average(b for a, b in items)]))
            if category != "Home role":
                detail.html.append(
                    "<h3>"
                    + safe(category)
                    + " · "
                    + ("home" if category == "Home line" else "favorite")
                    + "</h3>"
                )
                detail.chart(("Chosen", "National"), points, lines=category != "Spread")
        detail.grid(("Axis", "Bin", "n", "Rate", "Opposite", "Public", "Residual", "95%"), spectra)

        def spread_effect(summary):
            a, b = mean(summary["Large"]), mean(summary["Small"])
            return a - b if a is not None and b is not None else None

        def rates(label, s):
            return (
                label,
                len(s["Favorite"]),
                pct(mean(s["Favorite"])),
                pct(mean(s["Home"])),
                pct(mean(s["Alignment"])),
                pp(mean(s["Favorite residual"])),
                pp(mean(s["Home residual"])),
                pp(spread_effect(s)),
            )

        detail.grid(
            ("Week", "n", "Favorite", "Home", "Aligned", "Fav residual", "Home residual", "Large − small"),
            [rates(w, weekly[w]) for w in range(1, through + 1)]
            + [rates(k, s) for k, s in zip(("Early", "Late"), periods)],
        )
        detail.chart(
            ("Favorite", "Home", "Aligned"),
            [
                (str(w), len(s["Favorite"]), [mean(s[k]) for k in ("Favorite", "Home", "Alignment")])
                for w, s in sorted(weekly.items())
            ],
            lines=True,
        )
        for label in ("Favorite residual", "Home residual", "Alignment", "Spread effect"):
            stability[label].append(
                tuple(spread_effect(s) if label == "Spread effect" else mean(s[label]) for s in periods)
            )
        team_table = []
        for (who, team), items in by_team.items():
            if who != pid:
                continue
            n = len(items)
            hits, exp, err, var = team_residual(items)
            shrunk = err / n * tau2 / (tau2 + var / n ** 2) if var else 0.0
            z = err / sqrt(var) if var else 0.0
            halves = tuple(
                mean(y - p for y, _, p, w in items if (w > half) == late) for late in (False, True)
            )
            stability["Team residual"].append(halves)
            tail = count_tail(items)
            allteams.append((tail, pid, team, n, hits, exp, shrunk, z))
            team_table.append(
                (
                    team,
                    n,
                    hits,
                    pct(hits / n),
                    wilson(hits, n),
                    pct(average(q for _, q, _, _ in items)),
                    f"{exp:.2f}",
                    f"{err:+.2f}",
                    pp(shrunk),
                    f"{effects.get(team,0):+.3f}",
                    f"{z:+.2f}",
                    f"{tail:.5g}",
                    *(pp(x) for x in halves),
                )
            )
        detail.grid(
            (
                "Team",
                "n",
                "Picks",
                "Rate",
                "95%",
                "Public",
                "Expected",
                "Δ picks",
                "EB rate",
                "β",
                "z",
                "Tail",
                "Early Δ",
                "Late Δ",
            ),
            sorted(team_table),
        )
        detail.html.append("</details>")
        j = simple.person_start + simple.pids[pid] * len(simple.spec.individual)
        slopes = simple.beta[j : j + len(simple.spec.individual)]
        slope = slopes[1] + simple.beta[simple.shared.index("consensus")]
        freq = [
            a
            for g in range(10)
            if len(groups["National", g]) >= 10
            for a in [mean(y for y, _ in groups["National", g])]
        ]
        inversions = sum(a > b for a, b in zip(freq, freq[1:]))
        halves = stability["Favorite residual"][-1]
        shifts.append(
            [
                name,
                *[
                    value
                    for key in ("Favorite residual", "Home residual", "Alignment")
                    for change, z in [split_shift(periods, key)]
                    for value in (pp(change), num(z))
                ],
            ]
        )
        if pid in rivals:
            fitted = "amplifying" if slope > 1 else "attenuated" if slope >= 0 else "reversed"
            favorite = stability["Favorite residual"][-1]
            home = stability["Home residual"][-1]
            profiles.append(
                f"{name} · n={len(data_pid)}. Early → late favorite residual {pp(favorite[0])} → "
                f"{pp(favorite[1])}, home residual {pp(home[0])} → {pp(home[1])}. "
                f"Adjusted national response {fitted} (slope {slope:.2f}). "
                f"Large minus small line residual {pp(stability['Spread effect'][-1][0])} → "
                f"{pp(stability['Spread effect'][-1][1])}."
            )
        summary_rows.append(
            (
                name,
                len(data_pid),
                pct(mean(y for _, y, _ in data_pid)),
                *(pp(x) for x in halves),
                f"{slope:.2f}",
                f"{slopes[2]+simple.beta[simple.shared.index('home')]:+.2f}",
                f"{slopes[3]+simple.beta[simple.shared.index('spread')]:+.2f}",
                f"{inversions}/{max(0,len(freq)-1)}",
            )
        )
    book.heading("Current priorities in historical context")
    for line in profiles:
        book.note(line)
    book.note(
        "Rows start with current priority competitors. National slopes above one amplify consensus on the logit "
        "scale. Slopes between zero and one attenuate it. Negative slopes reverse it. Inversions count drops "
        "between successive populated deciles with ≥10 picks. They can arise through sampling and matchup mix."
    )
    book.grid(
        (
            "Participant",
            "n",
            "Favorite",
            "Early vs public",
            "Late vs public",
            "Public slope",
            "Home β",
            "Spread β",
            "Inversions",
        ),
        summary_rows,
    )
    detail.heading("Half-to-half changes relative to ordinary sampling variation")
    detail.note(
        "Late minus early. Each z divides by the independent-game standard error from the two empirical "
        "sample variances. This descriptive scale ignores serial dependence. Differential matchups and "
        "repeated comparisons make isolated large values inconclusive."
    )
    detail.grid(
        ("Participant", "Δ favorite residual", "z", "Δ home residual", "z", "Δ alignment", "z"), shifts
    )
    book.heading("Stability across halves")
    persistence = {k: correlation(v) for k, v in stability.items()}
    book.grid(
        ("Contrast", "Paired units", "Early–late r", "Same sign"),
        [
            (k, len(pairs), num(persistence[k]), pct(mean(x * y > 0 for x, y in pairs)))
            for k, v in stability.items()
            for pairs in [[(x, y) for x, y in v if None not in (x, y)]]
        ],
    )
    book.note(
        "Units are participants except for team residuals, where units are participant × team. Shared games, "
        "opposite sides, fitted effects and different schedules weaken independence. Same-sign rates count zero as disagreement. Alignment is a raw rate, so its sign alone is uninformative."
    )
    book.heading("Largest adjusted team deviations")
    book.grid(
        ("Participant", "Team", "n", "Selected", "Expected", "EB rate", "z", "Tail"),
        [
            (names[pid], team, n, h, f"{e:.2f}", pp(rate), f"{z:+.2f}", f"{tail:.5g}")
            for tail, pid, team, n, h, e, rate, z in sorted(allteams)[:12]
        ],
    )
    count = sum(t[0] <= cutoff for t in allteams)
    book.note(
        f"{count} pairs clear the approximate multiplicity screen. The participant appendix contains all raw rates and adjusted counts."
    )
    return persistence, len(samples), count
