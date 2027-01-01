"""Run from the project root with python -m research.study. All inputs are read-only."""
import argparse
import platform
from pathlib import Path
import json
import time

import numpy as np

from pickem.monitor_views import Book, pct, num
from pickem.domain import DataError
from pickem.state import make_week
from pickem.update import atomic_write
from .audit import specification, audit
from .behavior import behavior
from .comparison import comparison, counts
from .decisions import decision_report
from .forecast import inputs, walk
from .impact import situations, experiment, confirm


def priority(book, profile, store, journal, names):
    latest = json.loads(journal.execute("SELECT data FROM reports ORDER BY id DESC LIMIT 1").fetchone()[0])
    current = make_week(store, latest["week"])
    own = profile.league.my_pick_set
    threshold = profile.settings["relevance"]
    book.heading("Current rival priority", major=True)
    book.note(
        f"Week {current.week}, stored revision {latest['revision']} at {latest['cutoff']}. "
        "Relevance is the simulated frequency with which removing an opponent improves the operator’s payout "
        "under the saved highest-cover pilot. Season priority includes everyone level or ahead on points "
        f"and anyone else at ≥{pct(threshold)}. Weekly priority independently applies that threshold. "
        "No current membership is carried into historical tests."
    )
    result = []
    for r in latest["rivals"]:
        pid = int(r["id"])
        gap = (
            current.before[pid]
            + current.people[pid]["points"]
            - current.before[own]
            - current.people[own]["points"]
        )
        season, weekly = r["season"], r["weekly"]
        result.append(
            (
                pid,
                gap >= 0 or season["relevance"] >= threshold,
                weekly["relevance"] >= threshold,
                names[pid],
                season["rank"],
                gap,
                pct(season["relevance"]),
                weekly["rank"],
                weekly["gap"],
                pct(weekly["relevance"]),
            )
        )
    book.grid(
        ("Rival", "Season rank", "Gap", "Season rel.", "Week rank", "Gap", "Week rel.", "Priority"),
        [(*row, ("Both" if a and b else "Season" if a else "Week")) for pid, a, b, *row in result if a or b],
    )
    book.note(
        f"{sum(x[1] for x in result)} season priorities and {sum(x[2] for x in result)} weekly priorities. "
        "Gaps are participant minus operator. Membership is specific to this stored situation."
    )
    return {pid for pid, a, b, *_ in result if a or b}


def render(profile, store, journal, forecasts, folds, seconds, cases, confirmation, folder, skips=()):
    start = time.perf_counter()
    through = store.active_week()
    final = make_week(store, through)
    names = {pid: p["name"] for pid, p in final.people.items()}
    book = Book(f"Private opponent research · {profile.league.season}")
    detail = Book("Appendices")
    detail.heading("Appendix · calibration and forecast details", major=True)
    people = Book("Historical appendix")
    specification(book)
    genuine = audit(book, store, profile, through, forecasts)
    rivals = priority(book, profile, store, journal, names)
    persistence, n, flags = behavior(book, people, store, through, names, rivals)
    scores, active = comparison(book, detail, forecasts, folds, cases, names)
    outcome = decision_report(book, detail, cases, confirmation, names)
    book.heading("Interpretation and research priorities", major=True)
    rows = [r for r in forecasts if r.actual and scores.keys() <= r.probabilities.keys()]
    replayed = {(r.week, r.key, r.pid) for r in rows}
    overlap = sum((r.week, r.key, r.pid) in replayed for r in genuine)
    matched = scores["M2"]["n"]
    table = [
        (
            "1 · Personalized favorite and venue response",
            f"Split r {num(persistence['Favorite residual'])} / {num(persistence['Home residual'])}",
            f"{n} historical picks. Schedules and late public shares confound the contrast.",
            "Retain pooled intercepts and slopes as a challenger. Check rival-specific tail behavior.",
        ),
        (
            "2 · Team history",
            f"Split residual r {num(persistence['Team residual'])}. Removing it adds "
            f"{scores['M2a']['log_loss']-scores['M2']['log_loss']:+.4f} LL.",
            f"{flags} pairs pass an approximate screen. Explicit team terms regress vs M2. Games induce coupled residuals.",
            "Keep the smoothed team contrast. Prioritize validation of individual allocation in close races.",
        ),
        (
            "3 · Asymmetric popularity response",
            f"Hinge Δ LL {scores['M5']['log_loss']-scores['M2']['log_loss']:+.5f}",
            f"{matched} matched picks. Narrow support, shared weeks and multiple variants. Week 15 informed this idea.",
            "Freeze M5 for future evaluation. Check whether the same slates benefit across evaluators.",
        ),
        (
            "4 · Venue × line",
            f"Split large-line residual r {num(persistence['Spread effect'])}. M4 LL {num(scores['M4']['log_loss'])}.",
            "Participant venue preference persists more than the large-line contrast. National popularity and venue mix vary.",
            "Defer added slopes. Look for repeated errors by signed home line.",
        ),
        (
            "5 · Short memory",
            f"Rolling LL {num(scores['M6']['log_loss'])}. Strong across-half agreement in alignment.",
            "Five weeks discard useful history. Changes in schedule, sampling and entry activity resemble drift.",
            "Keep stable history. Require prospective evidence of change before faster adaptation.",
        ),
        (
            "6 · Position and market",
            f"Opening pressure LL {num(scores['M7']['log_loss'])}. "
            f"{len(active['weekly'])} weekly-priority rows.",
            "Ranks cluster within week. Few fresh market captures and few changing reward states.",
            "Collect more timed prices and late-week decisions before fitting interactions.",
        ),
    ]
    book.grid(("Hypothesis", "Support", "Limits or contrary evidence", "Decision implication"), table)
    book.note(
        f"Forecast comparisons above share {matched} picks. Historical contrasts share {n} choices. "
        "Do not automatically promote a policy. Preserve genuine forecasts for future chronological validation. "
        "M8 tests shrinkage toward public probability with a fixed blend. No trained recalibration or market "
        "response is justified by the small number of historical validation periods. Persistent ATS skill is outside scope."
    )
    book.heading("Runtime, provenance and reproduction", major=True)
    book.note(
        f"Production v0.8.0 · Python {platform.python_version()} · NumPy {np.__version__} · "
        f"{platform.machine()}. Serial CPU. Strict reconstruction and fits {seconds:.1f} s. Decision experiments "
        f"{sum(d['seconds'] for d in cases):.1f} s. Higher-budget sensitivity "
        f"{confirmation['seconds'] if confirmation else 0:.1f} s. Descriptive analysis and table construction "
        f"{time.perf_counter()-start:.1f} s before final serialization. Times exclude operator activity."
    )
    book.note(
        "Reproduce from the project root with conda run -n nfl-pickem python -m research.study --profile "
        + profile.folder.name
        + ". Use the same archived database and journal state. Later reveals can change "
        "the available sample and current priority. Inputs are local read-only SQLite transactions. "
        "research/forecast.py defines folds and designs. research/impact.py fixes seeds, budgets and case selection. "
        "The latest available run per distinct slate width in each week prevents repeated retries from dominating."
    )
    book.note(
        "Replay checks validate snapshot IDs, acquisition times, verified deadlines, archived price references, "
        "historical field size, remaining schedule and original independent metrics. Earlier runs can use model_games "
        "and source snapshots without a target archive. For a frozen revision from a different engine digest, "
        "the research adapter verifies the packaged policy archive and equality of simulator, state and opponent "
        "sources, then checks field, standings, prices and Pooled-history vectors. It uses the installed optimizer. "
        "No live refresh. No current-day expiry assumption. This is a comparison at the archived cutoff."
    )
    if skips:
        book.note("Skipped cases · " + str(skips))
    summary = Book(book.title)
    summary.heading("Executive summary", major=True)
    summary.note(
        f"{n:,} historical picks across the complete roster support description. "
        f"{matched:,} matched opponent picks across {len(set(r.key for r in rows))} games and "
        f"{len(folds)} chronological periods support exploratory replay. {overlap} of {len(genuine)} genuine "
        "prospective picks overlap the replay. Sampling uncertainty is governed by games and periods."
    )
    summary.note(
        f"Pooled-history log loss {num(scores['M2']['log_loss'])} vs Legacy {num(scores['M1']['log_loss'])} "
        f"and national {num(scores['M0']['log_loss'])}. The hinge variant reached {num(scores['M5']['log_loss'])}. "
        "The strongest existing evidence favors retaining participant-specific behavior and team history. "
        "The incremental hinge gain is small relative to the number of hypotheses considered."
    )
    summary.note(
        f"Aggregate favorite-share MAE was {pct(counts(forecasts,'M2')[1])} for Pooled-history "
        f"and {pct(counts(forecasts,'M1')[1])} for Legacy. Better individual predictions did not translate "
        "into smaller league-share errors in this replay. Keep both scorecards."
    )
    if outcome:
        summary.note(
            f"Pooled-history changed {outcome['diff']}/{outcome['trials']} Legacy slates. "
            f"Changing Legacy’s search seed changed {outcome['seed']}/{outcome['pairs']} slates. "
            f"Matching M2’s aggregate while preserving Legacy logit differences still left "
            f"{outcome['changed_shift']} slates different from M2. M5 changed {outcome['changed_hinge']} "
            f"M2 slates. Only {outcome['robust']} M2 trials had positive lower MC limits in all five worlds. "
            f"That gain held across both seeds in {outcome['repeated']}/{outcome['pairs']} case–objective pairs. "
            "Ranking and payout gains remain uncertain. Keep existing production settings."
        )
    if confirmation:
        for trial in confirmation["results"]:
            masks = trial["masks"]
            margin = trial["comparisons"]["M2"]["M2"]
            changes = (masks["M2"] ^ masks["M1"]).bit_count()
            summary.note(
                f"Higher-budget run {confirmation['run']}, seed {trial['seed']}. M2 changed "
                f"{changes} {'pick' if changes == 1 else 'picks'} vs matched Legacy. M2-world total EV "
                f"difference {margin[1]:+.2f}, paired interval [{margin[2]:+.2f}, {margin[3]:+.2f}]."
            )
    summary.note(
        "Use the tables below for exact methods and scores. The final appendices include calibration, "
        "subgroup comparisons, all policy matrices, switches and every participant’s history. "
        "Private league information. Review before sharing."
    )
    for part in (book, detail, people):
        summary.text.extend(part.text[1:])
        offset = len(summary.links)
        for i, link in enumerate(part.links):
            summary.links.append(link.replace(f'#s{i}"', f'#s{i+offset}"'))
        summary.html.append("</section>")
        for item in part.html:
            if item.startswith('<section id="s'):
                old = int(item.split('"')[1][1:])
                item = item.replace(f'id="s{old}"', f'id="s{old+offset}"')
            summary.html.append(item)
    md, html = summary.finish()
    html = html.replace("Opponent forecasts · prospective only", "Offline research · private")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, body in (("research.md", md), ("research.html", html)):
        atomic_write(folder / name, body, replace=True)
        print(folder / name, len(body.encode()), "bytes")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    with inputs(args.profile) as (profile, store, journal):
        start = time.perf_counter()
        forecasts, folds = walk(store, store.active_week())
        elapsed = time.perf_counter() - start
        cases, skips = [], []
        last = None
        for run in situations(store):
            try:
                cases.append(experiment(profile, store, journal, run))
                last = run
                print("Verified simulation", run["id"], flush=True)
            except DataError as error:
                skips.append((run["id"], str(error)))
        check = confirm(profile, store, journal, last) if last else None
        render(
            profile,
            store,
            journal,
            forecasts,
            folds,
            elapsed,
            cases,
            check,
            Path("reports/research-opponents") / args.profile,
            skips,
        )


if __name__ == "__main__":
    main()
