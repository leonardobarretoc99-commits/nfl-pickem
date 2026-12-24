"""Event selection, multipart rendering and a per-recipient durable delivery guard."""
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from email.utils import make_msgid
import os
import smtplib
import ssl

from .dashboard import cash, date, e, leaders, pct, relevant, span
from .domain import DataError, stamp, utc
from .journal import digest
from .update import atomic_write
from .yahoo import BASE


@dataclass
class Alert:
    kind: str
    event: str
    title: str
    lines: list
    expires: str | None = None


def summary(d):
    p, m = d["position"], d["metrics"]
    prior = d.get("previous", {}).get("metrics") or {}
    movement = ""
    if "season_any" in m and "season_any" in prior:
        movement = f' ({(m["season_any"]-prior["season_any"])*100:+.1f} pp)'
    return [
        ("Season standing", f'#{p["rank"]} of {p["entries"]} · {p["points"]} pts'),
        ("Week", f'#{p["weekly_rank"]} · {p["weekly_points"]} pts'),
        ("Season prize", pct(m.get("season_any")) + movement, m.get("season_any")),
        ("Weekly prize", pct(m.get("weekly_any")), m.get("weekly_any")),
    ]


def triggers(d, settings, now):
    """Actionable events always expire at the earliest included lock."""
    week = d["week"]
    period = f'{d["league"]["season"]}-W{week}'
    games = d["games"]
    open_games = [g for g in games if g["chosen"] and g["status"] == "upcoming" and utc(g["lock"]) > now]
    first = min(games, key=lambda g: g["lock"])
    lock = utc(first["lock"])
    if len(open_games) == len(games) and lock - timedelta(minutes=settings["reminder"]) <= now < lock:
        missing = sum(g["saved_state"] == "unsubmitted" for g in games)
        unknown = sum(g["saved_state"] not in ("unsubmitted", "submitted") for g in games)
        rows = [
            ("Kickoff", date(first["kickoff"])),
            ("First deadline", date(first["lock"])),
            ("Saved at capture", f"{missing} missing · {unknown} unknown"),
        ]
        for g in sorted(games, key=lambda row: row["lock"]):
            saved = g["saved"] or g["saved_state"]
            rows.append(
                (
                    f'{g["favorite"]} vs {g["dog"]}',
                    f'{g["chosen"]} · saved {saved}'
                    + (" · differs" if g["saved"] and saved != g["chosen"] else ""),
                )
            )
        minutes = max(1, int(((lock - now).total_seconds() + 59) // 60))
        yield Alert("reminder", period, f"Picks lock in {minutes} min", rows + summary(d), first["lock"])

    prior = d.get("previous", {})
    old = {g["key"]: g["chosen"] for g in prior.get("games") or [] if g["chosen"]}
    changed = []
    for g in open_games:
        before = old.get(g["key"])
        delta = g.get("delta")
        if (
            before
            and before != g["chosen"]
            and delta
            and delta["mc_95"][0] > 0
            and delta["difference"] >= settings["change"]
        ):
            changed.append((g, before))
    if changed:
        unit = " pp" if "-" in d.get("assumptions", {}).get("objective", "") else ""
        rows = [
            (
                f'{g["favorite"]} vs {g["dog"]}',
                f'{before} → {g["chosen"]} · paired gain '
                f'{g["delta"]["difference"]:+.2f}{unit} · lock {date(g["lock"])}',
            )
            for g, before in changed
        ]
        yield Alert(
            "change",
            f'{period}-{d["run_id"]}',
            "Recommendation changed",
            rows + summary(d),
            min(g["lock"] for g, _ in changed),
        )

    if d["status"] == "final":
        rows = summary(d)
        for rival in relevant(d, "season")[:3]:
            rows.append((rival["name"], "Ahead of rival " + pct(rival["season"]["beat"])))
        for group in d["cohorts"]:
            for name, results in leaders(group):
                rows.append(
                    (
                        f'C{group["id"]} · {name}',
                        f'{results[-1]["total"]} pts' + (" · provisional" if group["warnings"] else ""),
                    )
                )
        for name, model in d["quality"]["models"].items():
            rows.append((name, f'{model["n"]} picks · accuracy {pct(model.get("accuracy"))}'))
        yield Alert("weekly", period, "Weekly results and season outlook", rows)
    elif (
        prior.get("week") == week
        and prior.get("position")
        and (
            prior["position"] != d["position"]
            or [g["winner"] for g in prior["games"]] != [g["winner"] for g in games]
        )
    ):
        rows = summary(d)
        yield Alert(
            "outlook",
            period + digest([d["position"], [g["winner"] for g in games]]),
            "Standings and prize outlook",
            rows,
        )


def failure(event, reason, last, advice):
    return Alert(
        "failure",
        event,
        "Update needs attention",
        [
            ("Issue", reason),
            ("Detected", date(stamp())),
            ("Previous success", date(last)),
            ("Impact", "Check freshness before using any report."),
            ("Recovery", advice),
        ],
    )


def analytical(event):
    return Alert("report", event, "Analytical report", [])


def analytical_sections(d):
    """Format the saved dashboard contract for a narrow, two-column email."""
    p, m = d["position"], d["metrics"]
    sections = []
    rows = summary(d) + [
        ("Objective", d.get("assumptions", {}).get("objective", "Unavailable")),
        ("Gap to season leader", f'{p["gap"]:+} pts'),
        ("Games remaining", str(p["remaining"])),
        ("Yahoo official season position", f'#{p["official"]} · {p["official_points"]} pts'),
    ]
    for scope, awards, points in (
        ("season", d["league"]["final"], p["points"]),
        (
            "weekly",
            d["league"]["weekly"] if d["week"] <= d["league"]["regular_weeks"] else [],
            p["weekly_points"],
        ),
    ):
        field = [points] + [r[scope]["points"] for r in d["rivals"]]
        field.sort(reverse=True)
        for rank, award in enumerate(awards, 1):
            if award:
                gap = points - field[rank - 1] if len(field) == p["entries"] and rank <= len(field) else None
                rows.append(
                    (
                        f"{scope.title()} #{rank} prize gap",
                        f"{gap:+} pts relative to prize line" if gap is not None else "Unavailable",
                    )
                )
        for rank in ("first", "second"):
            value = m.get(f"{scope}_{rank}")
            rows.append((f"{scope.title()} {rank} (tie-weighted)", pct(value), value))
        rows.append((f"{scope.title()} expected payout", cash(m.get(scope + "_ev"))))
    rows += [
        (label, cash(m.get(key)))
        for label, key in (
            ("Week + season EV", "combined_ev"),
            ("Later weekly EV", "future_weekly_ev"),
            ("Total EV", "total_ev"),
        )
    ]
    sections.append(("League outlook", rows))
    history = []
    for h in d.get("history", [])[-12:]:
        v = h["values"]
        history.append(
            (
                f'W{h["week"]} · {date(h["at"])}',
                f'Season {pct(v.get("season_any"))} · first {pct(v.get("season_first"))} · second {pct(v.get("season_second"))}'
                + (f' · weekly {pct(v.get("weekly_any"))}' if h["week"] == d["week"] else ""),
                v.get("season_any"),
            )
        )
    sections.append(("Prize probability history · latest 12 comparable projections", history))
    picks = []
    predictions = []
    people = [r for r in d["rivals"] if r["season"]["show"] or r["weekly"]["show"]]
    for g in d["games"]:
        title = f'{g["favorite"]} vs {g["dog"]} · spread {g["spread"] if g["spread"] is not None else "Off"}'
        chosen, saved = g["chosen"], g["saved"]
        comparison = " · differs" if chosen and saved and chosen != saved else ""
        picks.append(
            (
                title,
                f'Model {chosen or "—"} · saved {saved or g["saved_state"]}{comparison} · {g["status"]} · lock {date(g["lock"])}',
            )
        )
        if people:
            values = []
            for r in people:
                c = g["cells"].get(r["id"], {})
                forecast = pct(c.get(d["assumptions"]["model"]))
                actual = c.get("team") or c.get("state", "unknown")
                values.append(f'{r["name"]}: {forecast} ({actual}; submit {pct(c.get("submission"))})')
            predictions.append((title, "\n".join(values)))
    sections.append(("Recommended selections · archived at cutoff", picks))
    rivals = []
    for r in people:
        s, w = r["season"], r["weekly"]
        rivals.append(
            (
                r["name"],
                f'Season #{s["rank"]} · {s["points"]} pts ({s["gap"]:+}) · week #{w["rank"]} · {w["points"]} pts\n'
                f'You ahead {pct(s["beat"])} · tie {pct(s["tie"])} · relevance season {pct(s["relevance"])} / week {pct(w["relevance"])}\n'
                f'Favorite {pct(r["favorite"])} · consensus {pct(r["consensus"])} · home {pct(r["home"])} · submit {pct(r["submission"])} · ATS {pct(r["ats"])} · {r["n"]} picks',
            )
        )
    sections.append(("Relevant competitors · full field remains in optimizer", rivals))
    sections.append(("Predicted competitor selections · favorite given submission", predictions))
    strategies = []
    for cohort in d["cohorts"]:
        for name, results in leaders(cohort):
            hits = sum(r["points"] for r in results)
            graded = hits + sum(r["incorrect"] for r in results)
            last = results[-1]
            prizes = [r["weekly_prize"] for r in results if r["weekly_prize"]]
            total = [sum(pair[i] for pair in prizes) for i in (0, 1)] if prizes else None
            strategies.append(
                (
                    f'Cohort {cohort["id"]} · {name}',
                    f'From W{cohort["start"]} · {last["total"]} pts · ATS {pct(hits/graded if graded else None)} · {graded} graded · {sum(r["missing"] for r in results)} missing · rank {span(last["total_rank"])} · settled weekly prizes {span(total, True)} · season prize {span(last["season_prize"], True)}',
                )
            )
        strategies.extend(("Cohort warning", warning) for warning in cohort["warnings"])
    sections.append(("Prospective strategy performance · hypothetical payouts", strategies))
    health = [("Execution started", date(d["health"].get("started")))]
    health += [(name, date(value)) for name, value in d["observed"].items()]
    health += [
        (key.replace("_", " ").title(), str(value) if value is not None else "—")
        for key, value in d["health"].items()
        if key in ("checks", "missing", "tracking", "quota", "odds", "mail", "publication", "recent")
    ]
    health += [("Warning", issue) for issue in d["issues"]]
    sections.append(("Data freshness and operations", health))
    return sections


def message(d, alert, recipient, sender):
    synthetic = d.get("synthetic")
    league = d["league"]
    label = "SYNTHETIC DEMO" if synthetic else league["name"]
    title = f'NFL Pick’em | {label} | Week {d["week"] or "—"} · {alert.title}'
    body = [title, "", league["name"]]
    rows = []
    sections = analytical_sections(d) if alert.kind == "report" else [(None, alert.lines)]
    for heading, items in sections:
        if heading:
            body.append("\n" + heading)
            rows.append(
                f'<tr><td colspan="2" style="background:#e6eff3;color:#122338;padding:14px 8px;font-size:17px;font-weight:bold">{e(heading)}</td></tr>'
            )
        if not items:
            items = [("Unavailable", "No eligible observations")]
        for name, value, *series in items:
            body.append(f"{name}  {value}")
            bar = ""
            if series and series[0] is not None:
                width = round(100 * series[0])
                if width:
                    bar = (
                        f'<table role="presentation" width="100%" bgcolor="#e2eaf0" cellspacing="0"><tr>'
                        f'<td width="{width}%" height="6" bgcolor="#10876e"></td><td></td></tr></table>'
                    )
            rows.append(
                f'<tr><td style="padding:11px 8px;border-bottom:1px solid #dae3eb">{e(name)}</td>'
                f'<td align="{"left" if alert.kind == "report" else "right"}" style="padding:11px 8px;border-bottom:1px solid #dae3eb;overflow-wrap:anywhere">'
                f"<strong>{e(value).replace(chr(10), '<br>')}</strong>{bar}</td></tr>"
            )
    link = ""
    if not synthetic:
        url = f'{BASE}/pickem/{int(league["id"])}'
        body.append(url)
        link = f'<a href="{url}" style="color:#09624f">Open Yahoo league</a>'
    footer = (
        f'Cutoff {date(d.get("cutoff"))} · Revision {d.get("revision","—")} · '
        f'{d.get("assumptions",{}).get("model","Operations")} · {d.get("status","Check status")}. '
        "Probabilities are simulated positive payouts. Check Yahoo before submitting."
    )
    if alert.kind == "report":
        footer += " — means unavailable. Historical recommendations may have expired. Relevance measures payout impact of removing a rival."
    body.append(footer)
    html = f"""<!doctype html><html lang="en"><body style="background:#eff4f7;color:#192d40;font:15px Arial,sans-serif">
<table role="presentation" align="center" width="100%" style="max-width:610px;background:white;border-collapse:collapse">
<tr><td style="background:#122338;color:white;padding:25px"><strong style="color:#73e6cb">{e(label)} · WEEK {e(d["week"])}</strong>
<h1 style="font-size:24px;margin-bottom:0">{e(alert.title)}</h1></td></tr><tr><td style="padding:17px">
<table width="100%" cellspacing="0" style="font-size:14px">{"".join(rows)}</table>
<p>{link}</p><p style="font-size:12px;color:#51667b">{e(footer)}</p></td></tr></table></body></html>"""
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, recipient, title
    msg["Message-ID"] = make_msgid(domain="pickem.local")
    msg.set_content("\n".join(body))
    msg.add_alternative(html, subtype="html")
    return msg


def preview(d, alert, directory):
    msg = message(d, alert, "preview@example.invalid", "pickem@example.invalid")
    for suffix, kind in (("html", "html"), ("txt", "plain")):
        atomic_write(
            directory / f"email-{alert.kind}.{suffix}", msg.get_body((kind,)).get_content(), replace=True
        )


def smtp_send(msg, expires=None):
    password = os.getenv("PICKEM_SMTP_PASSWORD")
    if not password or not os.getenv("PICKEM_SMTP_USER"):
        raise DataError("SMTP credentials unavailable")
    with smtplib.SMTP_SSL(
        os.getenv("PICKEM_SMTP_HOST", "smtp.gmail.com"), 465, timeout=25, context=ssl.create_default_context()
    ) as smtp:
        smtp.login(os.environ["PICKEM_SMTP_USER"], password)
        if expires and utc() >= utc(expires):
            raise DataError("Expired during SMTP login")
        smtp.send_message(msg)


def deliver(db, d, alert, settings, directory, dry=False):
    if dry or d.get("synthetic"):
        preview(d, alert, directory)
        return True
    if alert.kind not in ("test", "report") and alert.kind not in settings["alerts"]:
        return True
    ok = True
    for recipient in settings["recipients"]:
        if alert.expires and utc() >= utc(alert.expires):
            continue
        key = digest([d["league"]["season"], d["league"]["id"], alert.kind, alert.event, recipient.lower()])
        with db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM notices WHERE key=?", (key,)).fetchone()
            if old and (old["status"] != "failed" or old["attempts"] >= settings["attempts"]):
                ok &= old["status"] == "sent"
                continue
            now = stamp()
            db.execute(
                """INSERT INTO notices VALUES(?,?,?,?,?,?,?,'sending',1,?,NULL)
                          ON CONFLICT(key) DO UPDATE SET status='sending',attempts=attempts+1,
                          report_id=excluded.report_id,updated=excluded.updated""",
                (
                    key,
                    alert.kind,
                    str(d["league"]["id"]),
                    alert.event,
                    d.get("revision"),
                    recipient,
                    now,
                    now,
                ),
            )
            attempt = db.execute(
                "INSERT INTO attempts(key,at,status) VALUES(?,?,'sending')", (key, now)
            ).lastrowid
        try:
            msg = message(d, alert, recipient, os.getenv("PICKEM_SMTP_USER", "pickem@example.invalid"))
            smtp_send(msg, alert.expires)
            status, detail = "sent", None
        except (smtplib.SMTPServerDisconnected, TimeoutError) as exc:
            status, detail = "uncertain", type(exc).__name__
            ok = False
        except Exception as exc:
            # SMTP replies may quote recipient, provider data or credentials.
            status, detail = "failed", type(exc).__name__
            ok = False
        with db:
            db.execute(
                "UPDATE notices SET status=?,updated=?,detail=? WHERE key=?", (status, stamp(), detail, key)
            )
            db.execute("UPDATE attempts SET status=? WHERE id=?", (status, attempt))
    return ok
