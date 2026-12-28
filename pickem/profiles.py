"""Guided setup and strict local Yahoo export intake. Never drives or logs into a browser."""
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from lxml import html, etree

from . import opponent_ledger, yahoo
from .cli import file_signature, html_files
from .domain import DataError, League, load_league, stamp, utc
from .decision import OPTIMIZATION_DEFAULTS, validate_optimization
from .journal import digest, encode, journal
from .store import Store
from .update import atomic_write, update_lock

STANDARD = ("reminder", "change", "outlook", "weekly", "failure")
KINDS = (*STANDARD, "diagnostic")
DEFAULTS = dict(
    reminder=30,
    preview=720,
    reveal=10,
    results=240,
    retry=10,
    attempts=4,
    poll=60,
    quota=10,
    change=1.0,
    relevance=0.05,
    model="legacy",
    odds_age=60,
    **OPTIMIZATION_DEFAULTS,
    recipients=[],
    alerts=[],
)


def validate(settings):
    # Older profiles stored both budgets. Inherit only fields introduced in v0.9.
    new_keys = {"search", "optimization_mode", "candidates", "validation_simulations"}
    settings = {**{k: DEFAULTS[k] for k in new_keys}, **settings}
    if set(settings) != set(DEFAULTS):
        raise DataError("Invalid preferences. Repeat setup with --preferences.")
    validate_optimization(settings["optimization_mode"], settings["search"], settings["candidates"],
                          settings["validation_simulations"])
    for name in (
        "reminder",
        "preview",
        "reveal",
        "results",
        "retry",
        "attempts",
        "poll",
        "quota",
        "odds_age",
        "simulations",
        "optimization_simulations",
    ):
        if type(settings[name]) is not int or settings[name] <= 0:
            raise DataError(f"Expected a positive integer for {name}")
    if (
        settings["simulations"] < 1000
        or not 1000 <= settings["optimization_simulations"] <= 50000
        or settings["odds_age"] > 1080
        or settings["preview"] < settings["reminder"]
        or settings["reminder"] > 1440
        or settings["poll"] > 3600
        or settings["model"] not in ("legacy", "pooled-history")
        or not 0 < settings["relevance"] <= 1
        or not math.isfinite(settings["change"])
        or settings["change"] < 0
        or not set(settings["alerts"]) <= set(KINDS)
    ):
        raise DataError("Invalid model, interval, alert or threshold")
    for address in settings["recipients"]:
        if not re.fullmatch(r"[\w.+%-]+@[\w.-]+\.[a-zA-Z]{2,}", address, re.ASCII):
            raise DataError("Expected plain recipient addresses")
    return settings


def preferences(overrides=None):
    recipients = input("Recipient addresses separated by commas (blank disables delivery): ")
    p = dict(DEFAULTS, recipients=[s.strip() for s in recipients.split(",") if s.strip()])
    if p["recipients"]:
        alerts = input(f"Alerts separated by commas, diagnostic optional [{','.join(STANDARD)}]: ")
        p["alerts"] = [x.strip() for x in alerts.split(",")] if alerts else list(STANDARD)
    p["reminder"] = int(input("Minutes before first lock [30]: ") or 30)
    p["change"] = float(input("Minimum switch benefit in objective units [1]: ") or 1)
    p.update(overrides or {})
    return validate(p)


def profile_folder(name):
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,48}", name):
        raise DataError("Use a short alphanumeric profile name")
    root = Path(os.environ.get("PICKEM_HOME", "~/.pickem")).expanduser().resolve()
    folder = root / name
    if folder.is_symlink():
        raise DataError("Profiles may not be symlinks")
    return folder


@dataclass
class Profile:
    folder: Path
    league: League
    database: Path
    inbox: Path
    roster: set
    settings: dict

    @property
    def identity(self):
        return digest([asdict(self.league), sorted(self.roster), str(self.database)])

    @property
    def reports(self):
        return self.folder / "reports"


def load_profile(name):
    folder = profile_folder(name)
    if not (folder / "profile.json").exists():
        raise DataError("Run pickem setup for this profile first")
    meta = json.loads((folder / "profile.json").read_text())
    config = load_league(folder / "league.toml")
    prefs = validate(json.loads((folder / "preferences.json").read_text()))
    profile = Profile(folder, config, Path(meta["db"]), Path(meta["inbox"]), set(meta["roster"]), prefs)
    if profile.identity != meta["identity"]:
        raise DataError("Profile identity or rules changed. Check the registered configuration.")
    return profile


def document(raw):
    try:
        doc = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    except (etree.ParserError, ValueError):
        raise DataError("Unreadable HTML export") from None
    if doc.xpath(
        '//input[@type="password" or @id="login-username"]|//form[contains(@action,"login.yahoo.com")]'
        '|//link[@rel="canonical" and contains(@href,"login.yahoo.com")]'
    ):
        raise DataError("Yahoo sign-in required. Reauthenticate interactively and export again.")
    return doc


def discover(url, inbox):
    parsed = urlsplit(url)
    match = re.match(r"/pickem/(\d+)(?:/|$)", parsed.path)
    if not match or parsed.hostname != urlsplit(yahoo.BASE).hostname or parsed.scheme != "https":
        raise DataError("Provide the HTTPS Yahoo Pro Football Pick'em group URL")
    lid = int(match[1])
    for file in html_files([inbox]):
        doc = document(file.read_bytes())
        if not yahoo.page_urls(doc, rf"/pickem/{lid}/grouppicks/?"):
            continue
        nodes = doc.xpath('//*[@id="ysf-group-picks"]//tr[td[contains(@class,"sum")]]/td[1]/a')
        roster = {}
        for a in nodes:
            m = re.fullmatch(rf"/pickem/{lid}/(\d+)/?", urlsplit(a.get("href", "")).path)
            if m:
                roster[int(m[1])] = yahoo.value(a)
        if len(roster) < 2:
            raise DataError("Incomplete Group Picks roster")
        headers = doc.xpath('//*[contains(@class,"group-header")]/h1|//*[@data-league-name]')
        name = ""
        if headers:
            name = (headers[0].get("data-league-name") or headers[0].text or "").strip()
        own = {
            int(m[1])
            for link in doc.xpath('//*[@id="ysf-gamenav-mypicksgroups"]//a/@href')
            if (m := re.fullmatch(rf"/pickem/{lid}/(\d+)/?", urlsplit(link).path)) and int(m[1]) in roster
        }
        return lid, name, roster, next(iter(own)) if len(own) == 1 else None
    raise DataError("No matching Group Picks export in this inbox")


def prizes(text):
    amounts = tuple(float(x) for x in text.split(",") if x.strip())
    return amounts + (0,) * max(0, 2 - len(amounts))


def setup_config(inbox):
    lid, name, roster, own = discover(input("Yahoo league URL: ").strip(), inbox)
    today = utc()
    year = today.year - int(today.month < 3)
    season = int(input(f"NFL season [{year}]: ") or year)
    name = input(f"League name [{name}]: ").strip() or name
    if not name or not 2021 <= season <= today.year + 1:
        raise DataError("Supply the league name and a supported season")
    ids = sorted(roster)
    print(f"Found {len(ids)} entries")
    if not own or input(f"Use {roster[own]} as your entry? [Y/n] ").lower() not in ("", "y", "yes"):
        for index, pid in enumerate(ids, 1):
            print(f"{index}. {roster[pid]}")
        index = int(input("Choose your entry number: "))
        if not 1 <= index <= len(ids):
            raise DataError("Invalid roster selection")
        own = ids[index - 1]
    if (
        input(
            "Confirm full roster, ATS, one point per correct pick, no confidence or drops, "
            "18 weeks + 6/4/2/1 playoffs, reveal at 5 minutes before kickoff [yes/no]: "
        ).lower()
        != "yes"
    ):
        raise DataError("Unsupported or unconfirmed league format")
    weekly = prizes(input("Weekly awards in rank order, comma separated (blank for none): "))
    final = prizes(input("Season awards in rank order (blank for none): "))
    config = (
        f"[league]\nseason = {season}\nid = {lid}\nname = {json.dumps(name, ensure_ascii=False)}\n"
        f"my_pick_set = {own}\nparticipants = {len(ids)}\nregular_weeks = 18\n"
        f"playoff_games = [6,4,2,1]\nlock_minutes = 5\n\n[payouts]\n"
        f"weekly = {list(weekly)}\nseason = {list(final)}\n"
    )
    return config, set(ids)


def check_database(path, league, roster=None, *, initializing=False):
    """Reject foreign data before calling the writable constructor, which upserts leagues."""
    store = Store.readonly(path, league)
    with closing(store.db):
        rows = store.query("SELECT * FROM leagues")
        if (
            len(rows) != 1
            or json.loads(rows[0]["config_json"]) != json.loads(encode(asdict(league)))
            or (rows[0]["season"], rows[0]["league_id"]) != store.identity
        ):
            raise DataError("Database belongs to another league, season, rules or entry")
        for table in (
            "participants",
            "snapshots",
            "model_runs",
            "strategy_cohorts",
            "opponent_forecasts",
            "opponent_reveals",
        ):
            if store.query(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ) and store.query(
                f"SELECT 1 FROM {table} WHERE season IS NOT ? OR league_id IS NOT ? LIMIT 1", store.identity
            ):
                raise DataError("Mixed league or season data")
        found = {row[0] for row in store.query("SELECT pid FROM participants")}
        if initializing and not found and roster:
            return roster
        if (
            len(found) != league.participants
            or league.my_pick_set not in found
            or roster is not None
            and roster != found
        ):
            raise DataError("Roster does not match registered league")
        return found


def acquire(profile, store, db, expected_week=None):
    inbox = profile.inbox
    archive = (store.path.parent / "raw").resolve()
    if not inbox.is_dir() or inbox.resolve().is_relative_to(archive):
        raise DataError("Unavailable browser export inbox")
    imported = set()
    for path in html_files([inbox]):
        observed = checksum = page = None
        try:
            if (
                not path.is_relative_to(inbox.resolve())
                or path.is_relative_to(archive)
                or re.fullmatch("[0-9a-f]{64}", path.stem)
            ):
                raise DataError("Archive or external file in browser inbox")
            sig = file_signature(path)
            raw = path.read_bytes()
            checksum = sha256(raw).hexdigest()
            if file_signature(path) != sig or len(raw) != sig[0]:
                raise DataError("Export is still changing")
            observed = stamp(datetime.fromtimestamp(sig[1] / 1e9, timezone.utc))
            seen = db.execute(
                "SELECT snapshot FROM captures WHERE hash=? AND observed=? AND status='accepted'",
                (checksum, observed),
            ).fetchone()
            if seen and store.query(
                "SELECT id FROM snapshots WHERE id=? AND sha256=? AND observed_at=?",
                (seen[0], checksum, observed),
            ):
                continue
            doc = document(raw)
            rules = " ".join(doc.xpath('//th/text()|//*[@id="ysf-group-settings"]//text()'))
            if re.search(r"confidence points|straight.up|drop (?:the )?lowest|survivor", rules, re.I):
                raise DataError("Unsupported league format")
            page = yahoo.parse(raw, profile.league)
            if page is None:
                continue
            if expected_week and page.week and page.week != expected_week:
                raise DataError("Unexpected Yahoo scoring period")
            if page.people and {p[0] for p in page.people} != profile.roster:
                raise DataError("Inconsistent Yahoo roster")
            sid, inserted = store.add_yahoo(page, raw, path, observed, time_basis="browser file mtime")
            if inserted:
                imported.add(sid)
        except (ValueError, OSError, sqlite3.Error) as exc:
            reason = (
                "Yahoo sign-in expired"
                if "sign-in required" in str(exc)
                else "Rejected Yahoo export. Check format, league, roster, timing and complete tables"
            )
            if str(exc) in (
                "Unexpected Yahoo scoring period",
                "Unsupported league format",
                "Inconsistent Yahoo roster",
            ):
                reason = str(exc)
            with db:
                db.execute(
                    "INSERT INTO captures VALUES(NULL,?,'rejected',NULL,?,?,?,?,?,?)",
                    (
                        stamp(),
                        checksum,
                        observed,
                        getattr(page, "kind", None),
                        getattr(page, "week", None),
                        getattr(page, "url", None),
                        reason,
                    ),
                )
            raise DataError(reason) from None
        with db:
            db.execute(
                "INSERT INTO captures VALUES(NULL,?,'accepted',?,?,?,?,?,?,NULL)",
                (stamp(), sid, checksum, observed, page.kind, page.week, page.url),
            )
    return imported


def setup(args):
    overrides = {name: value for name in DEFAULTS if (value := getattr(args, name, None)) is not None}
    folder = profile_folder(args.profile)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    if args.preferences:
        current = load_profile(args.profile)
        if overrides and set(overrides) <= OPTIMIZATION_DEFAULTS.keys():
            settings = validate({**current.settings, **overrides})
            atomic_write(folder / "preferences.json", encode(settings), replace=True)
            return
        defaults = {
            key: value
            for key, value in current.settings.items()
            if key not in ("recipients", "alerts", "reminder", "change")
        }
        atomic_write(
            folder / "preferences.json", encode(preferences({**defaults, **overrides})), replace=True
        )
        return
    if (folder / "profile.json").exists():
        raise DataError("Profile already exists. Use --preferences or another profile.")
    if args.track_from and (args.existing or not args.confirm_prizes):
        raise DataError("Use --track-from only for new leagues with --confirm-prizes")
    path = args.existing.resolve() if args.existing else folder / "pool.sqlite"
    inbox = (args.inbox or path.parent / "inbox").expanduser().resolve()
    inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = folder / "league.toml"
    with update_lock(path):
        if args.existing:
            raw, roster = args.league.read_text(), None
        else:
            print(f"Using signed-in browser exports in {inbox}")
            raw, roster = setup_config(inbox)
        atomic_write(config, raw, replace=True)
        league = load_league(config)
        if (league.regular_weeks, league.playoff_games, league.lock_minutes) != (18, (6, 4, 2, 1), 5):
            raise DataError("Unsupported period or deadline settings")
        if path.exists() or args.existing:
            roster = check_database(path, league, roster, initializing=not args.existing)
        settings = preferences(overrides)
        profile = Profile(folder, league, path, inbox, roster, settings)
        for other in folder.parent.glob("*/profile.json"):
            if Path(json.loads(other.read_text())["db"]).resolve() == path:
                raise DataError("Database already registered")
        if path.exists():
            backup = path.with_name(f"{path.name}.before-setup-{utc():%Y%m%dT%H%M%S%fZ}")
            backup.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, closing(
                sqlite3.connect(backup)
            ) as target:
                source.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise DataError("Backup verification failed")
        with journal(folder, profile.identity) as db:
            store = Store(path, league)
            with closing(store.db):
                opponent_ledger.migrate(store)
                acquire(profile, store, db)
                if not store.latest("performance") or not store.query(
                    "SELECT 1 FROM snapshots WHERE kind='group'"
                ):
                    raise DataError("Supply Weekly Performance and Group Picks. Retry setup.")
                last = store.query("SELECT max(week) FROM snapshots WHERE kind='group'")[0][0]
                for kind in ("group", "distribution"):
                    gaps = [w for w in range(1, last + 1) if not store.latest(kind, w)]
                    print(f"{kind} missing periods through {last}: {gaps}")
                if args.track_from:
                    from .cli import cli_parser
                    from .strategy import enroll

                    enrollment = cli_parser().parse_args(
                        [
                            "strategy",
                            "enroll",
                            "--start-week",
                            str(args.track_from),
                            "--confirm-prizes",
                            "--optimization-simulations",
                            str(settings["optimization_simulations"]),
                        ]
                    )
                    if not any(league.weekly + league.final):
                        enrollment.objective = "accuracy"
                    enroll(store, enrollment)
        atomic_write(folder / "preferences.json", encode(settings), replace=True)
        atomic_write(
            folder / "profile.json",
            encode(dict(identity=profile.identity, db=str(path), inbox=str(inbox), roster=sorted(roster))),
        )
    print(f"Registered {league.name} · {league.season} · {len(roster)} entries · {folder}")
    print(
        "ODDS_API_KEY present (untested)" if os.getenv("ODDS_API_KEY") else "Set ODDS_API_KEY before live use"
    )
