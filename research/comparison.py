"""Prediction evidence, chronological diagnostics and matched count scores."""
from dataclasses import replace
from math import log, sqrt
import numpy as np

from pickem.evaluate import block_bootstrap
from pickem.monitor_metrics import score, mean, group, band, BANDS, segments, SEGMENTS, improvement
from pickem.monitor_views import num, pp, pct, signed
from pickem.opponent_evaluation import independent_count, log_loss
from .forecast import MODELS


def counts(obs, m):
    errors, loss, width, inside = [], [], [], []
    for block in group(obs, lambda r: r.key).values():
        if any(m not in r.probabilities for r in block):
            continue
        actual = [r.y for r in block if r.actual]
        probabilities = [r.submission * r.probabilities[m] for r in block]
        if actual:
            errors.append(sum(probabilities) / sum(r.submission for r in block) - mean(actual))
        pmf = independent_count(probabilities)
        low, high = np.searchsorted(np.cumsum(pmf), [0.05, 0.95])
        loss.append(-log(max(1e-12, pmf[sum(actual)])))
        width.append(int(high - low))
        inside.append(int(low <= sum(actual) <= high))
    if not loss:
        return [0] + [None] * 6
    return [
        len(loss),
        mean(map(abs, errors)),
        sqrt(mean(x * x for x in errors)) if errors else None,
        mean(errors),
        mean(loss),
        mean(inside),
        mean(width),
    ]


def block_stats(rows, m, reference):
    y = np.array([r.y for r in rows])
    p, b = [np.array([r.probabilities[k] for r in rows]) for k in (m, reference)]
    d = np.column_stack(((p - y) ** 2 - (b - y) ** 2, log_loss(p, y) - log_loss(b, y)))
    blocks = list(group(range(len(rows)), lambda i: rows[i].week).values())
    ci = block_bootstrap(d, blocks) if len(blocks) >= 4 else None
    loss = d[:, 1]
    wins = sum(loss[ix].mean() < 0 for ix in blocks)
    leave = [np.delete(loss, ix).mean() for ix in blocks] if len(blocks) > 1 else []
    return [
        m,
        reference,
        num(d[:, 0].mean()),
        interval(ci[0] if ci else None),
        num(loss.mean()),
        interval(ci[1] if ci else None),
        wins,
        interval([min(leave), max(leave)] if leave else None),
    ]


def interval(pair):
    return " to ".join(f"{x:+.5f}" for x in pair) if pair else "N/A"


def assign_groups(rows, situations):
    for r in rows:
        eligible = [
            s
            for s in situations
            if s["week"] == r.week
            and s["at"] <= r.evidence["cutoff"]
            and any(g[0] == r.key for g in s["games"])
        ]
        if eligible:
            r.evidence["pilot"] = max(eligible, key=lambda s: s["at"])["groups"]


def basic(rows, m):
    s = score(rows, m)
    return [s["n"], pct(s.get("accuracy")), pct(s["balanced"]), num(s.get("brier")), num(s.get("log_loss"))]


def loss(rows, m):
    return mean((r.probabilities[m] - r.y) ** 2 for r in rows)


def comparison(book, detail, observations, folds, situations, names):
    assign_groups(observations, situations)
    all_picks = [r for r in observations if r.actual]
    rows = [r for r in all_picks if all(m in r.probabilities for m in MODELS)]
    if not rows:
        raise ValueError("No matched historical forecasts")
    matched = [r for r in observations if all(m in r.probabilities for m in MODELS)]
    by_week = group(rows, lambda r: r.week)
    by_pid = group(rows, lambda r: r.pid)
    active = {
        k: [r for r in rows if r.pid in r.evidence.get("pilot", {}).get(k, [])] for k in ("season", "weekly")
    }
    book.heading("C · Walk-forward comparisons", major=True)
    book.note(
        "One expanding fit per scoring period, frozen at the earliest eligible test cutoff. "
        "Every training label and snapshot had to be observed and acquired by then and come from an earlier week. "
        "Earlier archived public shares can postdate their own games, as in live training. Only test inputs "
        "require original pre-lock timing. A one-second margin, reconciled locks and the earliest known restriction "
        "apply to each game. Later test-week labels never enter fits or histories. "
        "Week 15 informed the hypotheses. These are exploratory comparisons with no untouched confirmation period."
    )
    book.grid(
        (
            "Test week",
            "Training cutoff UTC",
            "Training games",
            "Legacy final games",
            "Test games",
            "Priced",
            "Fit + score s",
        ),
        folds,
    )
    book.note(
        "All variants use fixed penalty scales and transforms. Four test periods cannot support credible nested tuning. "
        "M0 national, M1 production Legacy, M2 production Pooled-history, M2a refit without team history, "
        "M3 replaces team history with shared and participant team effects, M4 adds shared and individual home × spread, "
        "M5 adds shared and individual max(0, national logit), M6 fits coefficients on five prior calendar weeks with "
        "full historical summaries, M7 adds opening leader deficit divided by remaining season opportunities "
        "(capped at two) and its interaction with consensus, M8 fixes 75% M2 + 25% national. "
        "M9 lacks enough separately timed market history. Recalibration fits would need earlier out-of-fold forecasts."
    )
    book.note(
        "Ablations use the same reference architecture and default ridge penalties. M3 compared with M2a isolates "
        "the explicit team terms. M4 and M5 add a single nonlinear term in both shared and participant designs."
    )
    scores = {m: score(rows, m) for m in MODELS}
    book.grid(
        (
            "Model",
            "Games",
            "Picks",
            "Accuracy",
            "Balanced",
            "Brier",
            "Log loss",
            "Brier skill",
            "LL gain",
            "Season rival Brier",
            "Week rival Brier",
        ),
        [
            (
                m,
                len({r.key for r in rows}),
                *basic(rows, m),
                *(signed(improvement(scores[m][k], scores["M0"][k], True)) for k in ("brier", "log_loss")),
                *(num(loss(active[k], m)) for k in active),
            )
            for m in MODELS
        ],
    )
    book.note(
        f"{len(rows)} matching submitted picks from {len(by_pid)} opponents in {len(by_week)} weeks. "
        "Skill and loss gain equal 1 − loss / national loss. Positive values favor the model. "
        "A 50% forecast calls the favorite. Balanced accuracy averages both recalls. Confidence is max(p,1−p)."
    )
    book.grid(
        (
            "Model",
            "Full eligible games",
            "Full picks",
            "Full Brier",
            "Full LL",
            "High n",
            "≥70% acc",
            "Fav P/R",
            "Dog P/R",
            "Home P/R",
            "Away P/R",
        ),
        [
            (
                m,
                len({r.key for r in all_picks if m in r.probabilities}),
                s["n"],
                num(s["brier"]),
                num(s["log_loss"]),
                scores[m]["high_n"],
                pct(scores[m]["high"]),
                *(
                    "/".join(pct(x) for x in scores[m][k][2:4])
                    for k in ("Favorite", "Underdog", "Home", "Away")
                ),
            )
            for m in MODELS
            for s in [score(all_picks, m)]
        ],
    )
    book.note(
        "Full scores use all available model-specific rows. Class precision/recall and high-confidence columns "
        "use the common rows. Neutral games are excluded from venue scores."
    )
    book.heading("Submission-weighted favorite share and exact counts")
    book.grid(
        ("Model", "Games", "MAE", "RMSE", "Signed", "Count LL", "90% in", "Width picks"),
        [
            (m, n, pct(a), pct(b), pp(c), num(d), pct(e), num(f))
            for m in MODELS
            for n, a, b, c, d, e, f in [counts(matched, m)]
        ],
    )
    book.note(
        "Game means weight games equally. Error = sum(s × p)/sum(s) minus observed share among picks. "
        "MAE and RMSE are in share units. Count log loss uses independent Bernoulli sp, verified blanks included "
        "as zero favorite counts. Width is upper minus lower count quantile at 95% and 5%."
    )
    book.heading("Matched uncertainty")
    book.grid(
        ("Model", "Reference", "Δ Brier", "95%", "Δ LL", "95%", "Weeks LL lower", "Omit one week Δ LL range"),
        [block_stats(rows, m, ref) for ref in ("M1", "M2") for m in MODELS if m != ref],
    )
    book.note(
        "Negative differences favor the first model. The paired bootstrap resamples whole weeks 2,000 times "
        "(seed (9000 + 345)), preserving shared games and repeated participants within each period. With four weeks "
        "and the same participants recurring, intervals describe observed fold variability only. "
        "Serial dependence, multiple candidate comparisons and uncertainty about future schedules limit inference. "
        "Leave-one-week ranges are sensitivity checks. No model selection claim uses a nominal significance threshold."
    )
    book.chart(
        ("National", "Legacy", "Pooled", "Hinge"),
        [
            (f"W{w}", len(rs), [score(rs, m)["log_loss"] for m in ("M0", "M1", "M2", "M5")])
            for w, rs in sorted(by_week.items())
        ],
        lines=True,
        percent=False,
    )
    book.heading("Calibration · mean forecast and observed favorite rate")
    for m in MODELS:
        buckets = group(rows, lambda r: band(r.probabilities[m]))
        points = [
            (
                label,
                len(buckets[i]),
                [mean(r.probabilities[m] for r in buckets[i]), mean(r.y for r in buckets[i])],
            )
            for i, label in enumerate(BANDS)
        ]
        book.html.append(f"<h3>{m}</h3>")
        book.chart(("Forecast", "Observed"), points)
        detail.grid(
            (m + " band", "n", "Forecast", "Observed"), [(k, n, pct(a), pct(b)) for k, n, (a, b) in points]
        )
    detail.heading("Weekly and cumulative scores")
    table = []
    for w, period in sorted(by_week.items()):
        for scope, rs in (("Week", period), ("Through", [r for r in rows if r.week <= w])):
            for m in MODELS:
                table.append(
                    (
                        scope,
                        w,
                        m,
                        *basic(rs, m),
                        pct(
                            counts(
                                [r for r in matched if r.week == w or (scope == "Through" and r.week <= w)], m
                            )[1]
                        ),
                    )
                )
    detail.grid(("Window", "Week", "Model", "n", "Acc", "Balanced", "Brier", "LL", "MAE"), table)
    book.heading("Position, eligibility and remaining opportunities")
    priced = [r for r in rows if r.evidence.get("cover")]
    book.note(
        f"Eligible prices cover {len(priced)} picks from {len({r.pid for r in priced})} people, "
        f"{len({r.key for r in priced})} games and {len({r.week for r in priced})} weeks. "
        "Market splits describe performance on those games. They are not forecasts of ATS results."
    )
    book.note(
        "The latest complete stored decision at or before each test cutoff supplies a replayed 6,000-draw "
        "highest-cover removal pilot. Season membership includes everyone tied or ahead. Weekly relevance "
        "uses the payout threshold independently. A game without a qualifying decision supplies no relevance label. "
        "These groups describe the pilot time. They differ from today’s rivals and the prospective ledger."
    )
    book.grid(
        ("Group", "Games", "Weeks", "Entrants", "Picks", "M0 Brier", "M1 Brier", "M2 Brier", "M5 Brier"),
        [
            (
                k,
                len({r.key for r in rs}),
                len({r.week for r in rs}),
                len({r.pid for r in rs}),
                len(rs),
                *(num(loss(rs, m)) for m in ("M0", "M1", "M2", "M5")),
            )
            for k, rs in active.items()
        ],
    )
    segments_by_key = group(
        [
            (k, r)
            for r in rows
            for k in segments(replace(r, probabilities={"national": r.probabilities["M0"]}))
            if k[1] is not None
        ],
        lambda x: x[0],
    )
    segments_all = {k: v for k, v in active.items()}
    for (axis, i), items in segments_by_key.items():
        if axis != "Pre-lock season pilot":
            segments_all[axis + " " + SEGMENTS[axis][i]] = [r for k, r in items]
    for label, key in (
        ("Weekly rank", lambda r: r.features.get("weekly_rank")),
        ("Open week games", lambda r: r.evidence["remaining"]),
        (
            "Season deficit / games",
            lambda r: round(r.features["pressure"], 1) if "pressure" in r.features else None,
        ),
    ):
        for value, rs in group(rows, key).items():
            segments_all[f"{label} {value}"] = rs

    def behavior_row(key, rs):
        return (
            key,
            len(rs),
            len({r.key for r in rs}),
            pct(mean(r.y for r in rs)),
            pct(mean(r.probabilities["M0"] for r in rs)),
            pp(mean(r.y - r.probabilities["M2"] for r in rs)),
            pp(mean(r.orient(r.y) - r.orient(r.probabilities["M2"]) for r in rs if r.home)),
        )

    book.grid(
        ("Group", "n", "Games", "Favorite", "National", "Fav − M2", "Home − M2"),
        [
            behavior_row(k, v)
            for k, v in segments_all.items()
            if k in active or k.startswith(("Rank", "Points", "Weekly rank", "Open week", "Season deficit"))
        ],
    )
    book.note(
        "Within-week ranks and points use the actual pre-lock captures, which can be stale. No target-game "
        "outcome enters them. Deficit ratios use opening points and scheduled remaining games including playoffs. "
        "Repeated opponents, common matchups and sparse changes prevent causal interpretations."
    )
    detail.heading("Matched subgroup scores")
    detail.grid(
        ("Group", "Model", "n", "Accuracy", "Balanced", "Brier", "Log loss"),
        [(k, m, *basic(rs, m)) for k, rs in segments_all.items() for m in MODELS],
    )
    detail.heading("Individual Brier reduction vs national · positive favors model")
    detail.grid(
        ("Participant", "Picks", "M0", *MODELS[1:]),
        [
            (
                names[pid],
                len(rs),
                num(loss(rs, "M0")),
                *(num(loss(rs, "M0") - loss(rs, m)) for m in MODELS[1:]),
            )
            for pid, rs in sorted(by_pid.items())
        ],
    )
    return scores, active
