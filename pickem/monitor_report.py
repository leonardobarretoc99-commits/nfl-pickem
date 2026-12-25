"""On-demand prospective report. No provider, optimizer, retraining or mail calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import monitoring, publication
from .monitoring import CHALLENGER, LABELS, MODELS, NEUTRAL
from .monitor_metrics import (
    BANDS,
    HOME,
    SEGMENTS,
    SPREAD,
    aggregate,
    band,
    confusion,
    distribution,
    group,
    home_bin,
    improvement,
    mean,
    ratio,
    score,
    segments,
    spread_bin,
    team_rows,
    uncertainty,
)
from .monitor_views import Book, NA, num, pct, pp, signed
from .target import resolve

METRICS = ("accuracy", "balanced", "brier", "log_loss")
TITLES = ("Accuracy", "Balanced accuracy", "Brier", "Log loss")


def delta(model, base, key):
    loss = key in ("brier", "log_loss")
    value = improvement(model.get(key), base.get(key), loss)
    return (signed if loss else pp)(value)


def values(s):
    return [fmt(s.get(k)) for k, fmt in zip(METRICS, (pct, pct, num, num))]


def compare(book, rows, games):
    book.heading("A · League forecasts", major=True)
    book.note(
        "Only recorded forecasts with verified picks enter scoring. Three-way comparisons require "
        "all three probabilities from the same revision. Historical experiments are excluded. "
        "N/A means missing evidence, no eligible observations or an undefined denominator."
    )
    if not rows:
        book.note(
            "Matched comparisons unavailable. A pre-lock national distribution and both model forecasts are required."
        )
    fallback = sum(bool(r.evidence.get("models", {}).get("fallback")) for r in rows)
    book.note(
        f"{len(rows)} matched picks across {len(set(r.week for r in rows))} weeks. "
        f"{fallback} use the recorded Legacy warm-up fallback for Pooled-history."
    )
    book.heading("A1 · Favorite share and count")
    book.note(
        "MAE averages absolute errors in the league favorite percentage. Shares use the sum of "
        "favorite probabilities weighted by submission probability divided by expected submissions. "
        "Observed shares use submitted picks. Each game has equal weight. Equivalent picks average "
        "absolute share error × actual picks. Signed errors are forecast minus actual."
    )
    summaries = [aggregate(games, m) for m in MODELS]
    metrics = [
        ("MAE", "mae"),
        ("RMSE", "rmse"),
        ("Signed error", "signed"),
        ("Equivalent picks", "equivalent"),
        ("Count log loss", "count_loss"),
        ("90% interval coverage", "interval"),
    ]
    book.grid(
        ["Metric", *LABELS],
        [
            (
                label,
                *[
                    (
                        pp
                        if k == "signed"
                        else pct
                        if k == "interval"
                        else magnitude
                        if k in ("mae", "rmse")
                        else num
                    )(s[k])
                    for s in summaries
                ],
            )
            for label, k in metrics
        ],
    )
    valid = [g for g in games if g["actual"] is not None]
    book.note(
        f"{len(valid)} games with picks for share errors. {len(games)} games for count scores. "
        "Counts include verified blanks as zero favorites. Central 90% intervals use the base model’s "
        "independent opponent draws conditional on archived inputs."
    )
    book.heading("A2 · Individual picks pooled across the league")
    scores = [score(rows, m) for m in MODELS]
    table = []
    for i, (k, title) in enumerate(zip(METRICS, TITLES)):
        table.append((title, *(values(s)[i] for s in scores), *(delta(s, scores[0], k) for s in scores[1:])))
    table.append(("≥70% accuracy (n)", *(f"{pct(s['high'])} ({s['high_n']})" for s in scores), NA, NA))
    book.grid(("Metric", *LABELS, "Legacy gain", "Pooled-history gain"), table, colors=(4, 5))
    book.note(
        "Gains compare with Yahoo national. Positive favors the model. Accuracy gains use percentage "
        "points. Brier skill and log loss improvement equal 1 − model loss / national loss. "
        "Brier averages squared probability errors. Log loss averages negative log probability of the actual side."
    )
    book.grid(
        ("Model", "Class", "Actual", "Predicted", "Precision", "Recall", "F1", "Balanced"),
        [
            (
                name,
                c,
                n,
                p,
                pct(a),
                pct(b),
                pct(f),
                pct(s["home_balanced" if c in ("Home", "Away") else "balanced"]),
            )
            for name, s in zip(LABELS, scores)
            for c in ("Favorite", "Underdog", "Home", "Away")
            for n, p, a, b, f in [s[c]]
        ],
    )
    for m, name in zip(MODELS[:2], LABELS):
        ci = uncertainty(rows, m)
        if ci:
            book.note(
                f"Pooled-history vs {name}, paired 95% intervals for accuracy gain, Brier reduction and "
                "log loss reduction respectively · "
                + " / ".join(f"{fmt(a)} to {fmt(b)}" for (a, b), fmt in zip(ci, (pp, num, num)))
            )
    book.note(
        "Intervals require four nonempty two-week blocks. Resampling preserves shared games and nearby "
        "weeks. Few blocks give preliminary evidence. Lower losses are better."
    )
    book.heading("A3 · Favorite listed first")
    points = [
        (
            f"W{g['row'].week} {g['row'].favorite}–{g['row'].dog}",
            g["n"],
            [g["actual"], g[CHALLENGER]["predicted"], g["national"]["predicted"]],
        )
        for g in valid
    ]
    labels = ("Actual", "Pooled-history", "Yahoo national")
    book.chart(labels, points)
    book.grid(("Week · favorite–dog", "Picks", *labels), [(label, n, *map(pct, v)) for label, n, v in points])
    trends(book, rows, games)


def magnitude(x):
    return NA if x is None else f"{100*x:.1f} pp"


def trends(book, rows, games):
    by_week = group(rows, lambda r: r.week)
    if not rows:
        book.heading("A4 · Weekly, cumulative and rolling results")
        book.note("N/A · No matched weeks.")
        return
    weeks = range(min(by_week), max(by_week) + 1)
    for mode in ("Weekly", "Cumulative", "Rolling four weeks"):
        book.heading("A4 · " + mode)
        out = []
        series = []
        for w in weeks:
            start = w if mode == "Weekly" else 1 if mode == "Cumulative" else w - 3
            if mode.startswith("Rolling") and not all(by_week[i] for i in range(start, w + 1)):
                continue
            sample = [r for r in rows if start <= r.week <= w]
            counts = [g for g in games if start <= g["row"].week <= w]
            scores = []
            for m, label in zip(MODELS, LABELS):
                s = score(sample, m)
                s["mae"] = mean(g[m]["mae"] for g in counts)
                scores.append(s)
                out.append((w, label, len(sample), *values(s), magnitude(s["mae"])))
            series.append((w, len(sample), scores))
        if mode == "Weekly":
            for k, title in zip((*METRICS, "mae"), (*TITLES, "Favorite-share MAE")):
                book.heading(
                    title
                    + (" · lower is better" if k in ("mae", "brier", "log_loss") else " · higher is better")
                )
                book.chart(
                    LABELS,
                    [(f"W{w}", n, [s.get(k) for s in ss]) for w, n, ss in series],
                    lines=True,
                    percent=k not in ("log_loss", "brier"),
                )
        book.grid(("Week", "Model", "Picks", *TITLES, "MAE"), out)


def leaderboard(book, rows, people, rivals, threshold, context):
    book.heading("B · Opponent leaderboard", major=True)
    book.note(
        "Pooled-history on matched picks. Click a column to sort in HTML. Fewer than 30 picks are preliminary. "
        "The last columns show gains over Yahoo national."
    )
    by_pid = group(rows, lambda r: r.pid)
    board, errors, leaders, classes = [], [], [], []
    for pid, person in people.items():
        name = person["name"]
        sample = by_pid[pid]
        s, b = score(sample), score(sample, "national")
        board.append(
            (
                name,
                len(sample),
                *values(s),
                *(delta(s, b, k) for k in METRICS),
                pct(s["high"]),
                s["high_n"],
                "Preliminary" if len(sample) < 30 else "",
            )
        )
        for c in ("Favorite", "Underdog", "Home", "Away"):
            n, p, a, rec, f = s[c]
            classes.append((name, c, n, p, pct(a), pct(rec), pct(f)))
        row = [name]
        for venue in (False, True):
            selected = [r for r in sample if r.home or not venue]
            expected = mean(r.orient(r.p) if venue else r.p for r in selected)
            actual = mean(r.orient(r.y) if venue else r.y for r in selected)
            row.extend([len(selected), pct(expected), pct(actual), pp(improvement(expected, actual))])
        errors.append(row)
        position = rivals.get(pid, {}).get("season", {})
        if position.get("relevance", 0) >= threshold:
            leaders.append(
                (
                    name,
                    pct(s.get("accuracy")),
                    len(sample),
                    position["rank"],
                    position["gap"],
                    pct(position["relevance"]),
                    s.get("accuracy"),
                )
            )
    book.grid(
        (
            "Opponent",
            "Picks",
            *TITLES,
            "Acc gain",
            "Balanced gain",
            "Brier skill",
            "LL gain",
            "≥70% acc",
            "High n",
            "Evidence",
        ),
        board,
        colors=(6, 7, 8, 9),
    )
    book.heading("B1 · Relevant season rivals")
    book.note(context or "N/A · No saved rival pilot in this period.")
    book.note(
        f"Bars measure prediction accuracy. Season relevance ≥ {pct(threshold)} selects rivals by payout "
        "sensitivity in the saved pilot. Relevance and rank are snapshot context only."
    )
    for name, _, n, rank, gap, rel, acc in leaders:
        book.bar(name, acc, f"n={n} · #{rank} · {gap:+} points · {rel} relevant")
    book.grid(
        ("Opponent", "Accuracy", "Picks", "Rank", "Points vs you", "Season relevance"),
        [l[:-1] for l in leaders],
    )
    book.heading("B2 · Behavioral errors")
    book.note(
        "Mean predicted probability minus actual rate. Underdog and away errors have the opposite sign. "
        "Neutral or unverified venues are excluded from home and away scores."
    )
    book.grid(
        (
            "Opponent",
            "n",
            "Expected favorite",
            "Actual favorite",
            "Error",
            "Venue n",
            "Expected home",
            "Actual home",
            "Error",
        ),
        errors,
    )
    book.heading("Conditional classifications by opponent")
    book.grid(("Opponent", "Class", "Actual", "Predicted", "Precision", "Recall", "F1"), classes)


def matrices(book, rows):
    for home, labels in ((False, ("Favorite", "Underdog")), (True, ("Home", "Away"))):
        book.heading(("C5 · " if home else "C4 · ") + " vs ".join(labels))
        matrix, stats, balanced = confusion(rows, home=home)
        book.grid(
            ("Predicted ↓", *["Actual " + k for k in labels]),
            [(k, *v) for k, v in zip(labels, matrix)],
            "heat",
        )
        book.grid(
            ("Class", "Actual", "Predicted", "Precision", "Recall", "F1"),
            [(k, n, p, pct(a), pct(b), pct(f)) for k, (n, p, a, b, f) in zip(labels, stats)],
        )
        book.note(f"Balanced accuracy {pct(balanced)} · Mean recall across both observed classes.")


def bins(book, title, rows, labels, key, series, func, *, lines=False, complement=False):
    book.heading(title)
    groups = group(rows, key)
    points, table = [], []
    for i, label in enumerate(labels):
        sample = groups[i]
        values_ = [mean(f(r) for r in sample) for f in func]
        points.append((label, len(sample), values_))
        extra = [pct(1 - v if v is not None else None) for v in values_] if complement else []
        table.append((label, len(sample), *map(pct, values_), *extra))
    book.chart(series, points, lines=lines)
    book.grid(("Band", "n", *series, *complement) if complement else ("Band", "n", *series), table)


def spectrum(book, rows, teams, name):
    book.heading("D · " + name, major=True)
    book.note(
        "Probabilities and observations use identical picks in each bin. Empty bins carry no evidence. "
        "Treat bins below 10 observations as sparse. Probability bins include the lower bound, with 100% in the final bin."
    )
    bins(
        book,
        "D1 · Yahoo spread magnitude",
        rows,
        SPREAD,
        lambda r: spread_bin(r.spread),
        ("Expected favorite", "Actual favorite"),
        (lambda r: r.p, lambda r: r.y),
        complement=("Expected dog", "Actual dog"),
    )
    bins(
        book,
        "D2 · National favorite popularity",
        rows,
        BANDS,
        lambda r: band(r.probabilities.get("national")),
        ("National", "Expected favorite", "Actual favorite"),
        (lambda r: r.probabilities["national"], lambda r: r.p, lambda r: r.y),
        lines=True,
    )
    bins(
        book,
        "D3 · Signed home spread",
        rows,
        HOME,
        lambda r: home_bin(r.home_spread),
        ("Expected home", "Actual home"),
        (lambda r: r.orient(r.p), lambda r: r.orient(r.y)),
        lines=True,
        complement=("Expected away", "Actual away"),
    )
    book.heading("D4 · Historical frequency")
    book.note(
        "Team bars show selection rate, ordered by times picked. Fewer than eight opportunities are sparse."
    )
    for t in sorted(teams, key=lambda t: -t["hits"])[:12]:
        book.bar(t["team"], t["rate"], f"{t['hits']} of {t['n']}" + (" · sparse" if t["n"] < 8 else ""))
    book.heading("Inferred preference · shrunk residual")
    ranked = sorted([t for t in teams if t["matched"] >= 8], key=lambda t: -t["shrunk"])
    if not ranked:
        book.note("N/A · No team has eight recorded team-neutral comparisons.")
    for t in ranked:
        book.bar(t["team"], t["shrunk"], f"n={t['matched']} · above/below expectation", diverge=True)


def individual(book, obs, history, pid, name, rival):
    rows = [r for r in obs if r.actual and r.probabilities.get(CHALLENGER) is not None]
    teams = team_rows(history, rows, {pid})
    book.heading("C · " + name, major=True)
    book.heading("C1 · History and prospective accuracy")
    n, _, fav, cons, nc, _, home, nh, wins, graded, *_ = history.totals[pid]
    s = score(rows)
    book.note(
        f"Pooled-history · {pct(s.get('accuracy'))} across {len(rows)} submitted picks. "
        f"At ≥70% confidence · {pct(s['high'])} across {s['high_n']}. "
        "Includes eligible forecasts even when the national comparison is unavailable."
    )
    book.grid(
        ("History", "Favorite", "Dog", "Home", "Away", "National majority", "ATS shrunk", "Graded"),
        [
            (
                int(n),
                pct(ratio(fav, n)),
                pct(ratio(n - fav, n)),
                pct(ratio(home, nh)),
                pct(ratio(nh - home, nh)),
                pct(ratio(cons, nc)),
                pct((wins + 45) / (graded + 90) if graded else None),
                int(graded),
            )
        ],
    )
    book.note(
        "History uses verified revealed picks, including periods before tracking. ATS excludes pushes "
        "and adds 90 prior decisions at 50%. National agreement excludes ties and missing distributions."
    )
    book.grid(
        ("Scope", "Rank", "Points vs you", "Relevance"),
        [(k, v["rank"], v["gap"], pct(v["relevance"])) for k in ("season", "weekly") if (v := rival.get(k))],
    )
    top = max(teams, key=lambda t: t["hits"], default=None)
    pref = [t for t in teams if t["matched"] >= 8]

    def extreme(sign):
        return max(
            (t for t in pref if sign * t["shrunk"] > 0), key=lambda t: sign * t["shrunk"], default={}
        ).get("team", NA)

    book.note(
        f"Most selected · {top['team'] if top else NA}. Strongest inferred positive · {extreme(1)}. "
        f"Strongest inferred negative · {extreme(-1)}. These are exploratory patterns, not evidence of fandom."
    )
    book.heading("C2 · Team opportunities")
    book.note(
        "Raw counts use all verified picks. Matched counts, expectations and residuals use only recorded "
        "team-neutral forecasts. Residual = selected − expected. Shrunk rate divides by matched n + 24. "
        "Teams below eight matched opportunities are excluded from rankings."
    )
    book.grid(
        (
            "Team",
            "Opportunities",
            "Selected",
            "Rate",
            "Matched n",
            "Matched selected",
            "Expected without team",
            "Residual",
            "Shrunk",
            "Evidence",
        ),
        [
            (
                t["team"],
                t["n"],
                t["hits"],
                pct(t["rate"]),
                t["matched"],
                t["observed"],
                num(t["expected"]),
                num(t["residual"]),
                pp(t["shrunk"]),
                "Sparse" if t["matched"] < 8 else "Exploratory",
            )
            for t in teams
        ],
    )
    book.heading("C3 · Prediction audit")
    book.grid(
        (
            "Week",
            "Favorite–dog",
            "Predicted",
            "Confidence",
            "Actual",
            "Correct",
            "Spread",
            "National fav",
            "Cutoff",
            "Side",
            "Venue",
        ),
        [
            (
                r.week,
                r.favorite + "–" + r.dog,
                pick,
                pct(r.confidence),
                r.actual,
                "Yes" if r.hit else "No",
                r.spread,
                pct(r.probabilities.get("national")),
                r.evidence.get("cutoff"),
                "Favorite" if r.p >= 0.5 else "Underdog",
                NA if not r.home else "Home" if r.home == pick else "Away",
            )
            for r in rows
            for pick in [r.favorite if r.p >= 0.5 else r.dog]
        ],
        "audit",
    )
    blanks = [
        f"W{r.week} {r.favorite}–{r.dog}"
        for r in obs
        if r.evidence.get("reveal_state") == "revealed" and not r.actual
    ]
    book.note("Verified blanks · " + (", ".join(blanks) or "None recorded"))
    matrices(book, rows)
    book.note(
        "Where mean confidence exceeds accuracy the model may be overconfident. Lower confidence suggests "
        "underconfidence. Bins below ten picks provide little evidence."
    )
    bins(
        book,
        "C6 · Favorite probability",
        rows,
        BANDS,
        lambda r: band(r.p),
        ("Predicted favorite", "Observed favorite"),
        (lambda r: r.p, lambda r: r.y),
    )
    bins(
        book,
        "Confidence calibration",
        rows,
        BANDS[5:],
        lambda r: band(r.confidence) - 5,
        ("Mean confidence", "Accuracy"),
        (lambda r: r.confidence, lambda r: r.hit),
    )
    book.heading("C7 · Weekly performance")
    periods = group(rows, lambda r: r.week)
    points, table = [], []
    for w in [*range(min(periods, default=1), max(periods, default=0) + 1), "Cumulative"]:
        sample = rows if w == "Cumulative" else periods[w]
        s = score(sample)
        expected = sum(r.confidence for r in sample)
        table.append(
            (
                w,
                len(sample),
                sum(r.hit for r in sample),
                pct(s.get("accuracy")),
                f"{expected:.2f}",
                num(s.get("brier")),
                num(s.get("log_loss")),
            )
        )
        if w != "Cumulative":
            points.append((f"W{w}", len(sample), [s.get("accuracy"), ratio(expected, len(sample))]))
    book.chart(("Accuracy", "Expected accuracy"), points, lines=True)
    book.grid(("Week", "Predictions", "Correct", "Accuracy", "Expected correct", "Brier", "Log loss"), table)
    spectrum(book, rows, teams, name)


def diagnostics(book, rows):
    book.heading("E · Game diagnostics", major=True)
    book.note(
        "Bars show accuracy, higher is better. Gains compare with national on the same picks. "
        "Consensus strength uses the larger national share. Discrepancy = current market home spread "
        "minus Yahoo home spread. Temporal movement is unavailable without paired market observations. "
        "Cover edge is distance from 50% excluding pushes. Missing prices and features are excluded."
    )
    grouped = group([(key, r) for r in rows for key in segments(r)], lambda pair: pair[0])
    for title, labels in SEGMENTS.items():
        book.heading(title)
        points, table = [], []
        for i, label in enumerate(labels):
            sample = [r for _, r in grouped[title, i]]
            results = [score(sample, m) for m in MODELS]
            points.append((label, len(sample), [s.get("accuracy") for s in results]))
            for model, s in zip(LABELS, results):
                if sample:
                    table.append(
                        (label, model, len(sample), *values(s), *(delta(s, results[0], k) for k in METRICS))
                    )
        book.chart(LABELS, points)
        book.grid(
            ("Segment", "Model", "n", *TITLES, "Acc gain", "Balanced gain", "Brier skill", "LL gain"), table
        )
    book.heading("E5 · Recorded team neutralization")
    book.note(
        "The evaluation-only variant sets team_history to zero before lock with all fitted coefficients "
        "and other features fixed. No reconstruction or refitting. Earlier revisions and warm-up forecasts "
        "lack this comparison. Market and position ablations are inapplicable to Pooled-history."
    )
    sample = [r for r in rows if r.probabilities.get(NEUTRAL) is not None]
    book.grid(
        ("Variant", "n", *TITLES),
        [
            (label, len(sample), *values(score(sample, m)))
            for m, label in zip((*MODELS, NEUTRAL), (*LABELS, "Pooled-history without team history"))
        ],
    )


def render(title, observations, people, history, rivals, threshold, requested, league=False, context=None):
    book = Book(title)
    rows = [r for r in observations if r.matched and r.actual]
    compare(book, rows, distribution(observations))
    leaderboard(book, rows, people, rivals, threshold, context)
    additional = [r for r in observations if r.actual and r.probabilities.get(CHALLENGER) is not None]
    if len(additional) > len(rows):
        book.heading("All eligible Pooled-history picks")
        book.note("Some benchmarks are unavailable. These standalone results include unmatched picks.")
        by_pid = group(additional, lambda r: r.pid)
        book.grid(
            ("Opponent", "Picks", *TITLES),
            [
                (name, len(sample), *values(score(sample)))
                for name, sample in [
                    ("League", additional),
                    *((person["name"], by_pid[pid]) for pid, person in people.items()),
                ]
            ],
        )
    for pid in requested:
        individual(
            book,
            [r for r in observations if r.pid == pid],
            history,
            pid,
            people[pid]["name"],
            rivals.get(pid, {}),
        )
    if league:
        spectrum(book, additional, team_rows(history, additional, set(people)), "League")
        matrices(book, additional)
    diagnostics(book, rows)
    book.heading("Reading the evidence", major=True)
    versions = sorted(
        {
            (r.evidence["models"].get("version", "N/A"), r.evidence["models"].get("code", "N/A"))
            for r in observations
            if r.evidence.get("models")
        }
    )
    if versions:
        book.grid(("Recorded version", "Code digest"), versions)
    if rows:
        full, base = score(rows), score(rows, "national")
        loss = improvement(full["log_loss"], base["log_loss"], True)
        if loss is not None:
            direction = "lower" if loss > 0 else "higher" if loss < 0 else "equal"
            book.note(
                f"Pooled-history log loss was {direction} relative to national ({signed(loss)} improvement) "
                f"over {len(rows)} matched selections. Future performance may differ."
            )
    book.note(
        "Conditional favorite probability ≥50% predicts favorite, including exact ties. Home/away uses "
        "the same chosen team. Precision divides correct calls by predicted calls. Recall divides by "
        "actual occurrences. F1 is twice correct calls divided by predicted plus actual. Balanced "
        "accuracy averages both recalls. Blanks, masks and unresolved evidence do not enter individual scores."
    )
    book.note(
        "Missing historical periods cannot be reconstructed. National is the contemporaneous Yahoo "
        "favorite percentage. Legacy shrinks participant tendencies toward the field and adjusts public "
        "log odds. Pooled-history is ridge logistic regression with shared and participant terms. "
        "These results describe recorded model versions. No policy changes follow automatically."
    )
    for status, description in (
        ("unresolved", "Conflicting or incomplete reveal evidence"),
        ("hidden", "Awaiting verified reveal"),
        ("missing forecast", "Missing eligible forecast"),
    ):
        weeks = sorted({r.week for r in observations if r.status == status})
        if weeks:
            book.note(description + " · weeks " + ", ".join(map(str, weeks)))
    return book.finish()


def run(profile, db, store, args):
    through = store.league.check_week(
        args.through
        if args.through is not None
        else max(store.active_week(), db.execute("SELECT coalesce(max(week),1) FROM reports").fetchone()[0])
    )
    obs, people, history = monitoring.load(store, through, profile.roster)
    own = profile.league.my_pick_set
    requested = [resolve(people, own, name, None) for name in args.opponent]
    requested.extend(resolve(people, own, None, pid) for pid in args.opponent_id)
    rivals, threshold, context = {}, profile.settings["relevance"], None
    for (raw,) in db.execute(
        """SELECT data FROM reports WHERE week<=?
            AND EXISTS (SELECT 1 FROM jobs WHERE report_id=reports.id AND status='ok')
            ORDER BY week DESC,id DESC""",
        (through,),
    ):
        data = json.loads(raw)
        if data.get("rivals"):
            rivals = {int(r["id"]): r for r in data["rivals"]}
            threshold = data["assumptions"].get("threshold", threshold)
            context = (
                f"Rival context from revision {data['revision']} · week {data['week']} · {data['cutoff']}."
            )
            break
    missing = sorted(set(range(1, through + 1)) - {r.week for r in obs})
    if missing:
        context = (
            (context or "N/A · No saved rival pilot.")
            + " Missing game history for weeks "
            + ", ".join(map(str, missing))
            + "."
        )
    title = f"Private opponent monitoring · {args.profile} · {store.league.season} through W{through}"
    tables, graphs = render(
        title,
        obs,
        people,
        history,
        rivals,
        threshold,
        dict.fromkeys(requested),
        args.league_spectrum,
        context,
    )
    with TemporaryDirectory(dir=profile.folder) as temp:
        staging = Path(temp)
        (staging / "opponents-tables.md").write_text(tables)
        (staging / "opponents-graphs.html").write_text(graphs)
        if args.csv:
            (staging / "opponents.csv").write_text(
                monitoring.export(obs, args.profile, store.identity, people)
            )
        publication.publish(profile.reports, staging, monitoring=True)
    if args.markdown:
        print(tables, end="")
    else:
        for name in sorted(publication.MONITOR):
            if (profile.reports / "latest" / name).is_file():
                print(profile.reports / "latest" / name)
