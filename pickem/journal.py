"""Private per-profile execution journal. Report data are immutable revisions."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3

from .domain import DataError, stamp


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(data):
    return sha256(encode(data).encode()).hexdigest()


SCHEMA = """
CREATE TABLE owner(identity TEXT PRIMARY KEY);
CREATE TABLE jobs(id INTEGER PRIMARY KEY, event TEXT, started TEXT, ended TEXT, status TEXT,
                  stage TEXT, detail TEXT, report_id INTEGER, seconds REAL);
CREATE INDEX events ON jobs(event,status);
CREATE TABLE captures(id INTEGER PRIMARY KEY, at TEXT, status TEXT, snapshot INTEGER, hash TEXT,
                      observed TEXT, kind TEXT, week INTEGER, url TEXT, reason TEXT);
CREATE TABLE reports(id INTEGER PRIMARY KEY, recorded TEXT, week INTEGER, series TEXT, fingerprint TEXT,
                     run_id INTEGER, prior INTEGER, data TEXT NOT NULL);
CREATE INDEX projections ON reports(series,id);
CREATE TABLE notices(key TEXT PRIMARY KEY, kind TEXT, league TEXT, event TEXT, report_id INTEGER,
                     recipient TEXT, created TEXT, status TEXT, attempts INTEGER, updated TEXT, detail TEXT);
CREATE TABLE attempts(id INTEGER PRIMARY KEY, key TEXT REFERENCES notices, at TEXT, status TEXT);
PRAGMA user_version=1;
"""


@contextmanager
def journal(folder, identity):
    with closing(sqlite3.connect(folder / "journal.sqlite", timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            with db:
                db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
                db.execute("INSERT INTO owner VALUES (?)", (identity,))
        if version not in (0, 1) or db.execute("SELECT identity FROM owner").fetchone()[0] != identity:
            raise DataError("Unknown journal version or wrong league profile")
        yield db


def last_success(db):
    return db.execute("SELECT max(ended) FROM jobs WHERE status='ok' AND report_id IS NOT NULL").fetchone()[0]


def previous(db, series, week=None):
    row = db.execute(
        """SELECT data FROM reports WHERE series=? AND (? IS NULL OR week=?)
                        ORDER BY id DESC LIMIT 1""",
        (series, week, week),
    ).fetchone()
    return json.loads(row[0]) if row else None


def persist(db, data):
    """Collapse exact retries. A changed snapshot or settlement is a new revision."""
    series, week = data["series"], data["week"]
    fingerprint = digest(
        {
            # Rendered cutoffs change on retries. Preserve the original snapshot
            # unless section availability or analytical evidence changes.
            k: (v["cohorts"], sorted(v["reports"])) if k == "markdown" else v
            for k, v in data.items()
            if k not in ("cutoff", "generated", "health", "history", "previous", "revision", "prior")
        }
    )
    old = db.execute(
        "SELECT id,fingerprint,data FROM reports WHERE series=? ORDER BY id DESC LIMIT 1", (series,)
    ).fetchone()
    if old and old["fingerprint"] == fingerprint:
        return json.loads(old["data"])
    prior = json.loads(old["data"]) if old else {}
    data["prior"] = old["id"] if old else None
    data["previous"] = {k: prior.get(k) for k in ("week", "metrics", "position", "games", "revision")}
    history = list(prior.get("history", []))
    if data["metrics"]:
        history.append(dict(week=week, at=data["cutoff"], values=data["metrics"]))
    data["history"] = history
    with db:
        data["revision"] = db.execute("SELECT coalesce(max(id),0)+1 FROM reports").fetchone()[0]
        db.execute(
            "INSERT INTO reports VALUES (?,?,?,?,?,?,?,?)",
            (
                data["revision"],
                stamp(),
                week,
                series,
                fingerprint,
                data["run_id"],
                data["prior"],
                encode(data),
            ),
        )
    return data
