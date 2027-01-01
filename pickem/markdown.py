"""Private Markdown snapshots for the application journal and offline exports."""
from contextlib import closing
import json
import sqlite3

from . import strategy_store, update
from .opponent_reports import number, percentage, table
from .store import Store


def unavailable(title, reason):
    return f"# {title}\n\n**Detailed report unavailable.** {reason}\n"


def sections(cohorts, *, editable, legacy=False):
    missing = ("This older revision did not archive the detailed report." if legacy else
               "Tracking was disabled or did not complete this report.")
    locked = "No editable games remained at this cutoff."
    yield "decision", "*-week*-run*.md", "Decision report", missing if editable else locked
    if not cohorts:
        yield "prospective", None, "Prospective strategy performance", (
            missing if legacy else "No strategy cohorts enrolled."
        )
    for cohort in cohorts:
        key = int(cohort["id"])
        yield (f"prospective-cohort{key}", f"prospective-*-cohort{key}-*.md",
               f"Prospective strategy performance · cohort {key}", cohort.get("reason", missing))
    yield "opponents-rivals", "opponents-rivals-*.md", "Rival intelligence", missing if editable else locked
    for target in ("aggregate", "individual"):
        name = f"opponents-{target}"
        yield name, f"{name}-*.md", f"{target.title()} opponent evaluation", missing


def capture(directory, store, result):
    """Read only files produced by this invocation, including partial tracking successes."""
    cohorts = []
    for row in strategy_store.cohorts(store):
        cohort = {"id": row["id"]}
        if row["first_week"] > result["view"].week:
            cohort["reason"] = f"Enrollment starts in week {row['first_week']}."
        elif not row["started_at"]:
            cohort["reason"] = "Waiting for pre-lock starting captures."
        cohorts.append(cohort)
    reports = {}
    for name, pattern, _, _ in sections(cohorts, editable=bool(result["games"])):
        path = next(directory.glob(pattern), None) if pattern else None
        if path:
            reports[name] = path.read_text(encoding="utf-8")
    return {"cohorts": cohorts, "reports": reports}


def legacy_decision(profile, data):
    """Recover only the matching immutable model run, never current ledger state."""
    try:
        store = Store.readonly(profile.database, profile.league)
        with closing(store.db):
            row = store.db.execute(
                "SELECT metadata_json FROM model_runs WHERE id=? AND season=? AND league_id=? AND week=?",
                (data["run_id"], *store.identity, data["week"]),
            ).fetchone()
            if not row:
                return None
            overall = json.loads(row[0])
            games = {key: json.loads(payload) for key, payload in store.query(
                "SELECT game_key, report_json FROM model_games WHERE run_id=? ORDER BY rowid",
                (data["run_id"],)
            )}
            expected = {g["key"]: g["chosen"] for g in data["games"] if g["chosen"]}
            if (overall["decision_at"] == data["decision_at"] and expected
                    and expected == {k: v["chosen"] for k, v in games.items()}):
                return update.decision_report(data["run_id"], overall, games)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
        return None


def saved_summary(data, name):
    """Use only revision fields when the detailed export is unavailable."""
    lines = ["", "## Partial summary from saved dashboard data", ""]
    if name == "decision" and data["run_id"]:
        if data.get("optimization"):
            from .reports import optimization_report
            lines.append(optimization_report(data["optimization"], data["assumptions"]["objective"]))
        table(lines, ("Favorite", "Underdog", "Yahoo spread", "Recommended", "Lock"), [
            (g["favorite"], g["dog"], g["spread"], g["chosen"], g["lock"])
            for g in data["games"] if g["chosen"]
        ])
    elif name == "opponents-rivals" and data["rivals"]:
        table(lines, ("Rival", "Week rank", "Week relevance", "Season rank", "Season relevance",
                      "Favorite", "ATS", "Graded"), [
            (r["name"], r["weekly"]["rank"], percentage(r["weekly"]["relevance"]),
             r["season"]["rank"], percentage(r["season"]["relevance"]),
             percentage(r["favorite"]), percentage(r["ats"]), r["graded"]) for r in data["rivals"]
        ])
    elif name in ("opponents-aggregate", "opponents-individual"):
        models = [(key, row) for key, row in data["quality"]["models"].items() if row["n"]]
        if not models:
            return ""
        if name == "opponents-aggregate":
            table(lines, ("Model", "Mean predicted favorite share", "Mean observed share"), [
                (key, percentage(row["predicted"]), percentage(row["actual"])) for key, row in models
            ])
        else:
            table(lines, ("Model", "Picks", "Log loss", "Brier", "Accuracy"), [
                (key, row["n"], number(row["log_loss"]), number(row["brier"]), percentage(row["accuracy"]))
                for key, row in models
            ])
    elif name.startswith("prospective-cohort"):
        group = next((g for g in data["cohorts"] if name == f"prospective-cohort{g['id']}"), None)
        if not group or not group["rows"]:
            return ""
        lines.extend(f"- {warning}" for warning in group["warnings"])
        lines.append("")
        table(lines, ("Week", "Policy", "Points", "Incorrect", "Missing", "Total"), [
            (r["week"], r["policy"], r["points"], r["incorrect"], r["missing"], r["total"])
            for r in group["rows"]
        ])
    else:
        return ""
    return "\n".join(lines)


def publish(profile, data, directory):
    saved = data.get("markdown")
    reports = {}
    cohorts = data["cohorts"] if saved is None else saved["cohorts"]
    for name, _, title, reason in sections(cohorts, editable=bool(data["run_id"]), legacy=saved is None):
        body = saved["reports"].get(name) if saved else None
        if saved is None and name == "decision" and data["run_id"]:
            body = legacy_decision(profile, data)
        reports[name] = body or unavailable(title, reason) + saved_summary(data, name)
    from .competitive import render
    reports["decision"] = reports.get("decision","") + "\n\n" + render(data.get("competition"))
    from .tie_report import render as scores
    reports["decision"] += "\n\n" + scores(data.get("tiebreakers"))
    header = [
        f"# Pick’em analysis · week {data['week']} · revision {data['revision']}",
        f"Data cutoff {data['cutoff']} · {data['status']} · Private league report",
    ]
    if saved is None:
        header.append("**Incomplete.** This revision predates detailed Markdown snapshots.")
    if data.get("tracking_incomplete"):
        header.append("**Incomplete tracking.** Some strategy decisions or opponent forecasts may be missing.")
    if data["issues"]:
        header.append("**Data issues**\n\n" + "\n".join(f"- {issue}" for issue in data["issues"]))
    for name, body in reports.items():
        update.atomic_write(directory / f"{name}.md", body, replace=True)
    analysis = "\n\n".join(header) + "\n\n---\n\n" + "\n\n---\n\n".join(reports.values())
    update.atomic_write(directory / "analysis.md", analysis, replace=True)
    return analysis
