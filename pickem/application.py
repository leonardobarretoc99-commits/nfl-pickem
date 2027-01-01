"""Local application entry points and orchestration. Advanced CLI commands remain independent."""
from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import sqlite3
from uuid import uuid4

from . import analytics, dashboard, markdown, notifications, publication, scheduler, update
from .domain import DataError, stamp, utc
from .journal import encode, journal, last_success
from .profiles import acquire, check_database, load_profile, setup
from .store import Store


def add_commands(commands):
    from .cli import add_optimization_flags, relevance_threshold
    from .simulate import OBJECTIVES
    from .target import add_command

    add_command(commands)
    for name, help_text in (
        ("setup", "Discover an exported league or register an existing store"),
        ("run", "Reconcile, decide, settle, publish and notify"),
        ("report", "Render a saved projection offline"),
        ("cleanup", "Preview removal of regenerable historical presentations"),
        ("status", "Inspect profile execution and delivery history"),
        ("start", "Enable and run the local scheduler in the foreground"),
        ("stop", "Disable this profile's schedule"),
        ("tick", "Process due work for an enabled profile"),
        ("test-email", "Send an explicit email test"),
        ("demo", "Create offline synthetic dashboards and mail previews"),
    ):
        p = commands.add_parser(name, help=help_text)
        p.set_defaults(application=True)
        if name == "demo":
            p.add_argument("--output", type=Path, default=Path("reports/demo"))
            continue
        p.add_argument("--profile", default="default")
        if name in ("setup", "run"):
            add_optimization_flags(p, inherit=True)
        if name == "setup":
            p.add_argument("--existing", type=Path, help="Existing SQLite file to register in place")
            p.add_argument("--league", type=Path, default=Path("league.toml"))
            p.add_argument("--inbox", type=Path)
            p.add_argument("--preferences", action="store_true")
            p.add_argument(
                "--track-from", type=int, help="New league only. Start prospective tracking at this week"
            )
            p.add_argument("--confirm-prizes", action="store_true")
            for name in (
                "preview",
                "reveal",
                "results",
                "retry",
                "attempts",
                "poll",
                "quota",
                "odds_age",
            ):
                p.add_argument("--" + name.replace("_", "-"), type=int)
            p.add_argument("--relevance", type=float)
            p.add_argument("--model", choices=("legacy", "pooled-history"))
        if name == "run":
            p.add_argument("--week", type=int)
            p.add_argument("--relevance-threshold", type=relevance_threshold)
            p.add_argument("--force-odds-refresh", action="store_true")
            goal=p.add_mutually_exclusive_group()
            goal.add_argument("--objective", choices=OBJECTIVES, help="Override only this execution")
            goal.add_argument("--weekly-weight", type=float)
        if name == "cleanup":
            p.add_argument("--apply", action="store_true")
        if name == "report":
            p.add_argument("--frontier", action="store_true")
            p.add_argument("--weekly-weight", type=float)
            p.add_argument("--revision", type=int)
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--preview", action="store_true")
            mode.add_argument("--markdown", action="store_true", help="Regenerate Markdown and print analysis.md")
            mode.add_argument(
                "--email", action="store_true", help="Email saved report without refreshing data"
            )
        if name == "start":
            p.add_argument("--enable-only", action="store_true")
        if name in ("run", "test-email", "tick", "start"):
            p.add_argument(
                "--dry-run", action="store_true", help="Preview mail only. A run still updates the store."
            )


def mail_status(db):
    rows = db.execute("SELECT status,count(*) FROM notices GROUP BY status")
    return ", ".join(f"{n} {status}" for status, n in rows) or "No deliveries"


def health(store, db, data, start, seconds, tracking):
    counts = dict(db.execute("SELECT status,count(*) FROM captures GROUP BY status"))
    odds = store.latest("odds", as_of=data["cutoff"])
    quota = json.loads(odds["metadata_json"]).get("quota", {}).get("x-requests-remaining") if odds else None
    if odds:
        data["observed"]["Latest odds capture"] = odds["observed_at"]
    missing = [
        f"W{week} {kind}"
        for week in range(1, data["week"] + 1)
        for kind in ("group", "distribution")
        if not store.latest(kind, week)
    ]
    return dict(
        success=last_success(db),
        started=start,
        duration=f"{seconds:.1f} s to analysis",
        accepted=counts.get("accepted", 0),
        rejected=counts.get("rejected", 0),
        checks=", ".join(data["issues"]) or "Passed",
        missing=", ".join(missing) or "None",
        tracking=tracking,
        quota=quota,
        odds=f'{len(data["odds"])}/{data["position"]["remaining"]}',
        publication="Prepared",
        mail=mail_status(db),
    )


def current_health(db, d):
    """An operational overlay can change independently of the immutable projection."""
    job = db.execute(
        "SELECT * FROM jobs WHERE report_id=? ORDER BY id DESC LIMIT 1", (d["revision"],)
    ).fetchone()
    if job:
        totals = dict(db.execute("SELECT status,count(*) FROM captures GROUP BY status"))
        latest = db.execute(
            "SELECT started,status,stage,detail FROM jobs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        d["health"].update(
            accepted=totals.get("accepted", 0),
            rejected=totals.get("rejected", 0),
            recent=" · ".join(filter(None, latest)),
            publication=f'{job["status"]} · {job["stage"]}',
            mail=mail_status(db),
            success=last_success(db),
            duration=f'{job["seconds"]:.2f} s' if job["seconds"] else "In progress",
        )
    return d


def report(profile, db, args):
    row = db.execute(
        """SELECT data FROM reports WHERE id=coalesce(?,(SELECT report_id FROM jobs
        WHERE status='ok' AND report_id IS NOT NULL ORDER BY id DESC LIMIT 1))""", (args.revision,)
    ).fetchone()
    if not row:
        raise DataError("No matching saved report. Run pickem run --dry-run to generate one first.")
    d = current_health(db, json.loads(row["data"]))
    if getattr(args,"frontier",False) or getattr(args,"weekly_weight",None) is not None:
        from .competitive import offline
        if args.email or args.preview:
            raise DataError("Offline trade-offs cannot be emailed or previewed")
        d["competition"]=offline(profile,d,args.weekly_weight)
    directory = profile.reports / str(d["revision"])
    if args.email:
        if not profile.settings["recipients"]:
            raise DataError("Configure recipients with setup --preferences")
        alert = notifications.analytical("on-demand/" + uuid4().hex)
        if not notifications.deliver(db, d, alert, profile.settings, directory):
            raise DataError("Report email delivery failed. Inspect pickem status.")
        print("Analytical report accepted by SMTP")
        return
    if args.revision is None:
        directory = profile.reports / "latest"
        with TemporaryDirectory(dir=profile.folder) as temp:
            analysis = render(profile, d, args, Path(temp))
            publication.publish(profile.reports, Path(temp))
    else:
        analysis = render(profile, d, args, directory)
    if args.markdown:
        print(analysis, end="")
    else:
        print(directory / "index.html")
        if args.preview:
            print(directory / "email-report.html")


def render(profile, d, args, directory):
    analysis = markdown.publish(profile, d, directory)
    dashboard.publish(d, directory)
    if args.preview:
        notifications.preview(d, notifications.analytical("preview"), directory)
        events = list(notifications.triggers(d, profile.settings, utc()))
        if not events:
            events = [
                notifications.Alert("outlook", "preview", "Saved outlook preview", notifications.summary(d))
            ]
        for event in events:
            notifications.preview(d, event, directory)
    return analysis


def settings_for(profile, args, event):
    from .cli import cli_parser
    from .decision import OPTIMIZATION_DEFAULTS

    p = profile.settings
    cfg = cli_parser().parse_args(["update"])
    cfg.profile_run = True
    for key in OPTIMIZATION_DEFAULTS:
        override = getattr(args, key, None)
        setattr(cfg, key, p[key] if override is None else override)
    cfg.week = event.week or None
    cfg.opponent_model, cfg.relevance_threshold = p["model"], getattr(args,"relevance_threshold",None) or p["relevance"]
    cfg.odds_max_age_minutes = p["odds_age"]
    cfg.force_odds_refresh = getattr(args, "force_odds_refresh", False)
    # An omitted objective depends on the scoring period detected by run_update.
    cfg.objective = getattr(args, "objective", None)
    return cfg


def failure_reason(stage, exc):
    from .decision import ObjectiveError, OptimizationError

    if isinstance(exc, OptimizationError):
        return str(exc), "Check pickem run --help for the supported settings."
    if isinstance(exc, ObjectiveError):
        return str(exc), "Choose weekly-first, season-first or accuracy."
    # Never transmit raw exceptions or HTML. Keep categories actionable even without provider logs.
    detail = str(exc).lower()
    for keyword, problem, remedy in (
        ("sign-in", "Yahoo sign-in expired", "Sign in again, remove the login export and save fresh pages."),
        (
            "credit",
            "Odds request outcome uncertain",
            "Check provider usage and the request receipt before a forced refresh.",
        ),
        ("odds", "Missing eligible sportsbook data", "Check ODDS_API_KEY, coverage and provider quota."),
        ("pregame", "Frozen odds unavailable", "Wait for settlement or check pregame capture coverage."),
        (
            "deadline",
            "Unconfirmed or missed deadline",
            "Verify Yahoo and NFL kickoff times. Refresh all exports.",
        ),
        (
            "yahoo",
            "Yahoo validation failed",
            "Check league, roster and week. Replace rejected or old exports.",
        ),
        (
            "lock",
            "Lock reached during processing",
            "Refresh Yahoo exports. Never act on expired recommendations.",
        ),
        ("capture", "Missing or stale observations", "Save all three Yahoo pages for this period."),
        ("smtp", "Email delivery failed", "Check SMTP credentials and local delivery history."),
        ("schedule", "Schedule unavailable", "Check nflverse connectivity and schedule coverage."),
    ):
        if keyword in detail:
            return problem, remedy
    return (
        f"{stage} failed ({type(exc).__name__})",
        "Inspect pickem status, validate inputs and retry pickem run.",
    )


def job(profile, store, db, event, args):
    from .journal import persist

    settings = profile.settings
    dry = getattr(args, "dry_run", False)
    started, clock = stamp(), time.monotonic()
    with db:
        job_id = db.execute(
            "INSERT INTO jobs(event,started,status) VALUES(?,?,'running')", (event.key, started)
        ).lastrowid
    stage, detail, status = "acquisition", None, "interrupted"
    draft = TemporaryDirectory(dir=profile.folder)
    directory = profile.reports / "alerts"
    data = dict(
        league={"id": profile.league.id, "name": profile.league.name, "season": profile.league.season},
        week=event.week or None,
    )

    def send(alert):
        return notifications.deliver(db, data, alert, settings, directory, dry)

    try:
        if event.kind == "schedule":
            update.refresh_schedule(store)
            status = "ok"
            return 0
        if event.kind == "missed":
            stage = "missed reminder"
            alert = notifications.failure(
                event.key,
                "Missed scheduled pre-lock check",
                last_success(db),
                "Review the remaining games on Yahoo. This is not a pre-lock forecast.",
            )
            if not send(alert):
                raise DataError("SMTP unavailable")
            status = "ok"
            return 0
        imported = acquire(profile, store, db, event.week)
        cfg = settings_for(profile, args, event)
        from . import tie_workflow
        cfg.tie_config, cfg.team_locks, cfg.tie_warning = tie_workflow.configuration(profile.folder, store.league.season)
        cfg.new_periods = {}
        # A failed run must not make a wrong-week capture look reusable on retry.
        since = last_success(db) or db.execute("SELECT min(started) FROM jobs").fetchone()[0]
        for kind, period in db.execute(
            "SELECT kind,week FROM captures WHERE at>=? AND status='accepted' AND week IS NOT NULL", (since,)
        ):
            cfg.new_periods.setdefault(kind, set()).add(period)
        result = {}
        stage = "reconciliation and decision"
        output = io.StringIO()
        with TemporaryDirectory(dir=profile.folder) as staging:
            cfg.report_dir = Path(staging)
            with redirect_stdout(output), redirect_stderr(output):
                update.run_update(store, cfg, profile.database, result=result, imported=imported)
            reports = markdown.capture(cfg.report_dir, store, result)
        incomplete = not result.pop("tracking")
        stage = "analysis"
        data = analytics.build(store, cfg, **result)
        try:
            data["tiebreakers"] = tie_workflow.build(store, db, data, cfg, result["view"], result["games"])
        except Exception as exc:
            data["tiebreakers"] = dict(diagnostic=f"Score analysis unavailable ({type(exc).__name__})")
        data["profile"] = args.profile
        data["markdown"] = reports
        data["tracking_incomplete"] = incomplete
        data["health"] = health(
            store,
            db,
            data,
            started,
            time.monotonic() - clock,
            "Check tracking warnings" if incomplete else "Processed active ledgers",
        )
        if any(g["chosen"] and utc(g["lock"]) <= utc() for g in data["games"]):
            raise DataError("Lock crossed during report evaluation")
        stage = "publication"
        latest_health = data["health"]
        data = persist(db, data)
        data["health"] = latest_health
        with db:
            db.execute("UPDATE jobs SET report_id=? WHERE id=?", (data["revision"], job_id))
        directory = Path(draft.name)
        dashboard.publish(data, directory)
        markdown.publish(profile, data, directory)
        stage = "notifications"
        alerts = list(notifications.triggers(data, settings, utc()))
        if "diagnostic" in settings["alerts"]:
            from .monitor_alerts import for_run
            alerts.extend(for_run(store, profile.roster, data))
        if dry and not alerts:
            alerts.append(
                notifications.Alert("outlook", "preview", "League outlook", notifications.summary(data))
            )
        quota = data["health"]["quota"]
        if quota is not None and int(quota) <= settings["quota"]:
            alerts.append(
                notifications.failure(
                    "quota-" + started[:10],
                    "Odds API quota low",
                    last_success(db),
                    "Check remaining provider credits before requesting more odds.",
                )
            )
        # An execution key survives scheduled retries, independently of the analytical revision.
        routine = notifications.analytical(event.key)
        delivered = [send(routine)] + [send(alert) for alert in alerts]
        if not delivered[0] and not dry:
            # Only definite failures are eligible for retry. Accepted and uncertain sends
            # are protected by the durable per-recipient reservation.
            for _ in range(settings["attempts"] - 1):
                if send(routine):
                    delivered[0] = True
                    break
        if not all(delivered):
            detail = "Email delivery incomplete; analytical report saved"
            print(detail + ". Inspect pickem status.")
        if event.kind == "reminder" and not any(
            a.kind == "reminder" and utc(a.expires) > utc() for a in alerts
        ):
            raise DataError("Missed deadline for reminder")
        if incomplete:
            stage = "prospective tracking"
            raise DataError("Tracking failed")
        if "missing frozen pregame prices" in data["issues"]:
            raise DataError("Missing frozen pregame prices")
        if event.kind == "results" and any(
            g["status"] == "locked"
            and (utc() - utc(g["kickoff"])).total_seconds() >= settings["results"] * 60
            for g in data["games"]
        ):
            raise DataError("Awaiting updated Yahoo grades")
        stage = "publication"
        publication.publish(profile.reports, directory)
        status, stage = "ok", "published"
        optimization = data.get("optimization")
        if optimization:
            print(f"Optimization · {optimization['effective_mode']} · {optimization['effective_search']}")
            if optimization["fallback"]:
                print(f"Automatic search used coordinate because {optimization['fallback']}.")
        print(f"Week {data['week']} · revision {data['revision']} · {profile.reports / 'latest/index.html'}")
        return 0
    except Exception as exc:
        status = "failed"
        detail, advice = failure_reason(stage, exc)
        print(f"{detail}. {advice}")
        if "SMTP" not in str(exc):
            alert = notifications.failure(
                f"{started[:10]}/{event.week}/{detail}", detail, last_success(db), advice
            )
            send(alert)
        return 1
    finally:
        with db:
            db.execute(
                "UPDATE jobs SET ended=?,status=?,stage=?,detail=?,seconds=? WHERE id=?",
                (stamp(), status, stage, detail, time.monotonic() - clock, job_id),
            )
        draft.cleanup()
        if status == "ok" and data.get("revision"):
            # A complete monitor is already in the published set. Refresh only its live job overlay.
            try:
                update.atomic_write(
                    profile.reports / "latest/monitor.html",
                    dashboard.render(current_health(db, data), "monitor"),
                    replace=True,
                )
            except (OSError, sqlite3.Error, ValueError):
                print("Live job overlay unavailable. See pickem status.")


def process(profile, db, args):
    with update.update_lock(profile.database):
        with db:
            db.execute("UPDATE jobs SET status='interrupted',ended=? WHERE status='running'", (stamp(),))
        check_database(profile.database, profile.league, profile.roster)
        enabled = profile.folder / "enabled"
        if args.command == "run":
            event = scheduler.Event("manual/" + uuid4().hex, args.week or 0, "manual")
        elif enabled.exists():
            reader = Store.readonly(profile.database, profile.league)
            with closing(reader.db):
                event = scheduler.next_event(reader, db, profile.settings, utc(), utc(enabled.read_text()))
            if not event:
                return 0
        else:
            return 0
        store = Store(profile.database, profile.league)
        with closing(store.db):
            return job(profile, store, db, event, args)


def execute(args):
    if args.command == "setup":
        return setup(args)
    if args.command == "demo":
        from .demo import demo

        return demo(args.output)
    profile = load_profile(args.profile)
    enabled = profile.folder / "enabled"
    if args.command == "stop":
        enabled.unlink(missing_ok=True)
        print("Scheduler disabled. Any active job can finish.")
        return
    with journal(profile.folder, profile.identity) as db:
        if args.command == "status":
            print(
                encode(
                    dict(
                        enabled=enabled.exists(),
                        last_success=last_success(db),
                        mail=mail_status(db),
                        recent=[dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 12")],
                    )
                )
            )
        elif args.command == "target":
            from .target import execute as target
            target(profile, db, args)
        elif args.command in ("report", "cleanup", "opponents"):
            with update.update_lock(profile.database):
                if args.command == "report":
                    report(profile, db, args)
                elif args.command == "cleanup":
                    publication.cleanup(profile, db, args.apply)
                else:
                    from .monitor_report import run
                    check_database(profile.database, profile.league, profile.roster)
                    reader = Store.readonly(profile.database, profile.league)
                    with closing(reader.db):
                        run(profile, db, reader, args)
        elif args.command == "test-email":
            if not args.dry_run and not profile.settings["recipients"]:
                raise DataError("Configure recipients with setup --preferences")
            data = dict(league=vars(profile.league), week=None)
            alert = notifications.Alert(
                "test", stamp(), "Delivery test", [("Status", "Test only. No picks changed.")]
            )
            if not notifications.deliver(db, data, alert, profile.settings, profile.reports, args.dry_run):
                raise DataError("Test email failed. Inspect delivery status.")
            print("Preview written" if args.dry_run else "Test email accepted by SMTP")
        elif args.command == "start":
            if not enabled.exists():
                update.atomic_write(enabled, stamp())
            if args.enable_only:
                return
            print("Scheduler enabled. Use pickem stop to disable it.", flush=True)
            while enabled.exists():
                try:
                    profile = load_profile(args.profile)
                    process(profile, db, args)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    print(
                        f"Scheduler check failed ({type(exc).__name__}). Check profile and lock.", flush=True
                    )
                time.sleep(profile.settings["poll"])
        else:
            return process(profile, db, args)
