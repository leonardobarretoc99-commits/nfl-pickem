"""Realized prospective performance and source coverage."""
import json
from collections import defaultdict

from . import strategy_store as ledger
from .domain import stamp
from .evaluate import losses
from .strategy import CONFLICTS, eligible_team, frozen_picks, lock_deadlines, period_ready, point_in_time


def rank_range(points, rivals):
    first = 1 + sum(score > points for score in rivals)
    return first, first + sum(score == points for score in rivals)


def payout_range(ranks, prizes):
    amounts = [prizes[rank - 1] if rank <= len(prizes) else 0 for rank in range(ranks[0], ranks[1] + 1)]
    return min(amounts), max(amounts)


def performance(store, cohort, through, cutoff):
    own = store.league.my_pick_set
    rules = json.loads(cohort["config"])["league"]
    results = {key: result for key, result in ledger.results(store, cohort).items() if result["week"] <= through}
    periods = defaultdict(dict)
    for key, result in results.items():
        periods[result["week"]][key] = result
    versions = {row["policy"]: row["id"] for row in ledger.versions(store, cohort)}
    policies = {name: frozen_picks(store, version) for name, version in versions.items()}
    totals = {name: cohort["opening_points"] for name in (*policies, "actual")}
    rows, warnings = [], []
    points = defaultdict(dict)
    forecasts = {}
    opening = cohort["first_week"]
    cumulative_ready = True
    for week in range(opening, through + 1):
        games = periods[week]
        view = None
        if store.latest("group", week, as_of=cutoff, available_by=cutoff):
            view = point_in_time(store, week, cutoff)
        current = week == through and view is not None
        deadlines = lock_deadlines(store, view, results) if current else {}
        ready = view is not None and period_ready(view, games)
        comparable = view is not None and not any(code in CONFLICTS for code, _ in view.issues) and all(
            game.status not in ("graded", "push") or games.get(game.key, {}).get("status") == "confirmed"
            for game in view.games
        ) and all(result["lock"] is not None for result in games.values())
        if not ready:
            warnings.append(f"Week {week} has incomplete or unresolved settlement")
        for key, result in games.items():
            if result["lock"] is None:
                warnings.append(f"Week {week} {key}: lock unresolved. Selection and coverage are provisional.")
        for name in totals:
            selections = policies.get(name, {})
            archived = None
            if current and name in versions:
                archived = 0
                for key, lock in deadlines.items():
                    if not lock:
                        continue
                    pick = (selections[key] if key in selections else
                            ledger.latest_pick(store, versions[name], key, lock))
                    archived += pick is not None and ledger.eligible_pick(pick, lock)
            correct = picked = missing = pushes = incorrect = 0
            expected, forecasts_count = 0.0, 0
            for key, result in games.items():
                if result["lock"] is None:
                    continue
                pick = selections.get(key)
                team = result["actual"] if name == "actual" else eligible_team(pick, result)
                if pick and pick["team"] and team is None:
                    warnings.append(f"Week {week} {key}: revised lock invalidated a frozen selection")
                picked += team is not None
                missing += team is None
                if result["status"] != "confirmed":
                    continue
                winner = result["winner"]
                won = bool(result["actual_correct"]) if name == "actual" else team == winner
                correct += won
                pushes += winner == "PUSH"
                incorrect += team is not None and winner != "PUSH" and not won
                if team and winner != "PUSH":
                    points[name][key] = int(won)
                if not team or not pick or pick["favorite"] != result["favorite"] or pick["spread"] != result["spread"]:
                    continue
                forecast = json.loads(pick["forecast"])
                if forecast is not None:
                    expected += forecast[0 if team == pick["favorite"] else 1]
                    forecasts_count += 1
                    candidate = (pick["recorded_at"], forecast, 2 if winner == "PUSH" else int(winner != pick["favorite"]))
                    if key not in forecasts or candidate[0] > forecasts[key][0]:
                        forecasts[key] = candidate
            totals[name] += correct
            weekly_rank = cumulative_rank = weekly_prize = season_prize = None
            yahoo_week = yahoo_cumulative = None
            if comparable:
                rivals = [row["points"] for pid, row in view.people.items() if pid != own]
                weekly_rank = rank_range(correct, rivals)
            if ready:
                weekly_prize = payout_range(weekly_rank, rules["weekly"] if week <= rules["regular_weeks"] else (0, 0))
                if name == "actual":
                    yahoo_week = view.people[own]["yahoo_rank"]
            if cumulative_ready and comparable and view.performance and set(view.before) == set(view.people):
                cumulative = {pid: row["points"] + view.before[pid] for pid, row in view.people.items()}
                cumulative_rank = rank_range(totals[name], [score for pid, score in cumulative.items() if pid != own])
                if name == "actual" and ready and all(
                    view.cumulative[pid]["points"] == score for pid, score in cumulative.items()
                ):
                    yahoo_cumulative = view.cumulative[own]["yahoo_rank"]
                    if totals[name] != cumulative[own]:
                        warnings.append(f"Week {week} actual cumulative points differ from Yahoo. "
                                        "Check the frozen inception balance and settlement coverage.")
                if week == store.league.periods and ready:
                    season_prize = payout_range(cumulative_rank, rules["final"])
            rows.append({"week": week, "policy": name, "points": correct, "total": totals[name], "picked": picked,
                         "missing": missing, "pushes": pushes, "incorrect": incorrect, "expected": expected,
                         "forecast_count": forecasts_count, "week_rank": weekly_rank, "total_rank": cumulative_rank,
                         "weekly_prize": weekly_prize, "season_prize": season_prize,
                         "yahoo_week": yahoo_week, "yahoo_total": yahoo_cumulative,
                         "archived": archived, "slate_size": len(view.games) if current else None})
        cumulative_ready &= ready
    pairs = []
    primary = "optimizer" if "optimizer" in policies else next(iter(policies), None)
    references = dict.fromkeys(name for name in (primary, "highest cover", "actual") if name in totals)
    for reference in references:
        for name in totals:
            if name == reference:
                continue
            common = points[name].keys() & points[reference].keys()
            differences = [points[name][key] - points[reference][key] for key in common]
            pairs.append((name, reference, len(common), sum(value != 0 for value in differences), sum(differences),
                          totals[name] - totals[reference]))
    scores = None
    if forecasts:
        _, predictions, targets = zip(*forecasts.values())
        scores = losses(predictions, targets).mean(axis=0)
    bands = defaultdict(list)
    for _, prediction, target in forecasts.values():
        bands[int(prediction[0] * 10)].append((prediction[0], int(target == 0)))
    return rows, pairs, scores, bands, list(dict.fromkeys(warnings))


def markdown(store, cohort, through, cutoff):
    rows, pairs, scores, bands, warnings = performance(store, cohort, through, cutoff)

    def span(value):
        if value is None:
            return "—"
        return str(value[0]) if value[0] == value[1] else f"{value[0]}–{value[1]}"

    config = json.loads(cohort["config"])
    out = [f"# Prospective strategy performance · cohort {cohort['id']}", "",
           f"Recorded through {stamp(cutoff)}. Started in week {cohort['first_week']} with "
           f"{cohort['opening_points']} points for each strategy.",
           f"Optimizer objective {config['objective']}. Strategy implementation `{cohort['code_version']}`.", "",
           "Each policy replaces the actual entry against the same observed opponents. Prize columns "
           "are conditional on configured rules and possible ties. They represent neither simulated EV nor verified payments.",
           "Points and coverage can be partial until settlement is complete.", ""]
    if comparison := config.get("comparison"):
        out.append(f"Paired optimizer comparison from cohort {comparison['parent']}. Both versions "
                   f"opened from performance snapshot {cohort['opening_snapshot']} and use separate hypothetical points.")
    out.extend(f"- {warning}" for warning in warnings)
    out.extend(["", "## Weekly and cumulative trajectory", "",
                "| Week | Policy | Points | Cumulative | Picks at lock | Missing at lock | Push games | ATS accuracy | Expected points (covered forecasts) | Week rank range | Cumulative rank range | Yahoo week / cumulative rank | Weekly prize range | Season prize range |",
                "|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|"])
    for row in rows:
        eligible = row["points"] + row["incorrect"]
        accuracy = f"{row['points'] / eligible:.1%}" if eligible else "—"
        expected = f"{row['expected']:.2f} ({row['forecast_count']})" if row["forecast_count"] else "—"
        out.append(f"| {row['week']} | {row['policy']} | {row['points']} | {row['total']} | {row['picked']} "
                   f"| {row['missing']} | {row['pushes']} | {accuracy} | {expected} | {span(row['week_rank'])} "
                   f"| {span(row['total_rank'])} | {row['yahoo_week'] or '—'} / {row['yahoo_total'] or '—'} "
                   f"| {span(row['weekly_prize'])} | {span(row['season_prize'])} |")
    coverage = [row for row in rows if row["archived"] is not None]
    if coverage:
        out.extend(["", f"## Week {through} archived selections", "",
                    "Includes eligible selections for games still open and eligible frozen selections.",
                    "", "| Policy | Eligible selections | Slate games |", "|---|---:|---:|"])
        out.extend(f"| {row['policy']} | {row['archived']} | {row['slate_size']} |" for row in coverage)
    out.extend(["", "## Paired results", "",
                "Common games require both policies to have a valid pick and exclude pushes. "
                "The tracked points delta also reflects missing decisions. Results are descriptive.",
                "", "| Policy | Reference | Common games | Disagreements | Common points delta | Tracked points delta |",
                "|---|---|---:|---:|---:|---:|"])
    out.extend("| " + " | ".join(map(str, row)) + " |" for row in pairs)
    if scores is not None:
        out.extend(["", "## Market forecast calibration", "",
                    f"Multiclass log loss {scores[0]:.4f}, Brier score {scores[1]:.4f}. "
                    "The latest eligible archived market forecast is scored once per game.",
                    "", "| Favorite probability band | Forecasts | Mean forecast | Observed favorite cover |",
                    "|---|---:|---:|---:|"])
        for band, values in sorted(bands.items()):
            out.append(f"| {band / 10:.0%}–{min((band + 1) / 10, 1):.0%} | {len(values)} | "
                       f"{sum(p for p, _ in values) / len(values):.1%} | "
                       f"{sum(y for _, y in values) / len(values):.1%} |")
    return "\n".join(out) + "\n"
