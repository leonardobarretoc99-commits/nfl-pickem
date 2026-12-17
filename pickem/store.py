"""Append-only observations in SQLite, with stable pool and matchup identifiers."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from .domain import DataError, stamp, utc


SCHEMA = """
CREATE TABLE IF NOT EXISTS leagues (
    season INTEGER, league_id INTEGER, config_json TEXT NOT NULL,
    PRIMARY KEY (season, league_id)
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, season INTEGER NOT NULL, league_id INTEGER NOT NULL,
    week INTEGER, source TEXT NOT NULL, url TEXT, sha256 TEXT NOT NULL, acquired_at TEXT NOT NULL,
    observed_at TEXT, archive_path TEXT, metadata_json TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS snapshot_identity
    ON snapshots(kind, season, league_id, ifnull(week, 0), sha256, ifnull(observed_at, ''));
CREATE INDEX IF NOT EXISTS snapshot_order ON snapshots(kind, season, league_id, week, observed_at);
CREATE TABLE IF NOT EXISTS participants (
    season INTEGER, league_id INTEGER, pid INTEGER, PRIMARY KEY (season, league_id, pid),
    FOREIGN KEY(season, league_id) REFERENCES leagues
);
CREATE TABLE IF NOT EXISTS games (
    game_key TEXT PRIMARY KEY, season INTEGER NOT NULL, week INTEGER NOT NULL,
    team_a TEXT NOT NULL, team_b TEXT NOT NULL, UNIQUE(season, week, team_a, team_b)
);
CREATE TABLE IF NOT EXISTS standings (
    snapshot_id INTEGER REFERENCES snapshots, pid INTEGER, name TEXT NOT NULL,
    yahoo_rank INTEGER NOT NULL, points INTEGER NOT NULL, PRIMARY KEY(snapshot_id, pid)
);
CREATE TABLE IF NOT EXISTS period_points (
    snapshot_id INTEGER REFERENCES snapshots, pid INTEGER, week INTEGER,
    points INTEGER NOT NULL, yahoo_winner_mark INTEGER NOT NULL,
    PRIMARY KEY(snapshot_id, pid, week)
);
CREATE TABLE IF NOT EXISTS group_games (
    snapshot_id INTEGER REFERENCES snapshots, game_key TEXT REFERENCES games,
    column_order INTEGER NOT NULL, favorite TEXT NOT NULL, underdog TEXT NOT NULL,
    spread REAL, yahoo_winner TEXT, visibility TEXT NOT NULL,
    PRIMARY KEY(snapshot_id, game_key)
);
CREATE TABLE IF NOT EXISTS picks (
    snapshot_id INTEGER, pid INTEGER, game_key TEXT, team TEXT, cell_state TEXT NOT NULL,
    mark TEXT, raw TEXT NOT NULL, PRIMARY KEY(snapshot_id, pid, game_key),
    FOREIGN KEY(snapshot_id, pid) REFERENCES standings,
    FOREIGN KEY(snapshot_id, game_key) REFERENCES group_games
);
CREATE TABLE IF NOT EXISTS distribution (
    snapshot_id INTEGER REFERENCES snapshots, game_key TEXT REFERENCES games,
    favorite TEXT NOT NULL, underdog TEXT NOT NULL, home TEXT, favorite_line REAL,
    favorite_share REAL, dog_share REAL, kickoff TEXT, kickoff_raw TEXT NOT NULL,
    PRIMARY KEY(snapshot_id, game_key)
);
CREATE TABLE IF NOT EXISTS schedule (
    snapshot_id INTEGER REFERENCES snapshots, game_key TEXT REFERENCES games,
    nflverse_id TEXT NOT NULL, game_type TEXT NOT NULL, kickoff TEXT, home TEXT NOT NULL,
    away TEXT NOT NULL, home_score INTEGER, away_score INTEGER, home_threshold REAL,
    market_total REAL, home_ats_price REAL, away_ats_price REAL, neutral INTEGER NOT NULL,
    PRIMARY KEY(snapshot_id, game_key), UNIQUE(snapshot_id, nflverse_id)
);
CREATE TABLE IF NOT EXISTS odds (
    snapshot_id INTEGER REFERENCES snapshots, game_key TEXT REFERENCES games, event_id TEXT NOT NULL,
    book TEXT NOT NULL, market TEXT NOT NULL, home_threshold REAL NOT NULL, home_price REAL NOT NULL,
    away_price REAL NOT NULL, quote_at TEXT, kickoff TEXT NOT NULL,
    PRIMARY KEY(snapshot_id, game_key, book, market, home_threshold)
);
CREATE TABLE IF NOT EXISTS model_runs (
    id INTEGER PRIMARY KEY, season INTEGER NOT NULL, league_id INTEGER NOT NULL, week INTEGER NOT NULL,
    created_at TEXT NOT NULL, decision_at TEXT NOT NULL, objective TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_games (
    run_id INTEGER REFERENCES model_runs, game_key TEXT REFERENCES games, report_json TEXT NOT NULL,
    PRIMARY KEY(run_id, game_key)
);
"""


class Store:
    def __init__(self, path, league):
        from dataclasses import asdict
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.league = league
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        with self.db:
            self.db.execute("""
                INSERT INTO leagues VALUES (?, ?, ?)
                ON CONFLICT(season, league_id) DO UPDATE SET config_json=excluded.config_json
            """, (*self.identity, json.dumps(asdict(self.league), ensure_ascii=False)))

    @classmethod
    def readonly(cls, path, league):
        store = cls.__new__(cls)
        store.path = Path(path)
        store.league = league
        store.db = sqlite3.connect(store.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        store.db.row_factory = sqlite3.Row
        store.db.execute("PRAGMA query_only = ON")
        store.db.execute("BEGIN")
        return store

    @property
    def identity(self):
        return self.league.season, self.league.id

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            yield

    def query(self, sql, bindings=()):
        return self.db.execute(sql, bindings).fetchall()

    def latest(self, kind, week=None, *, as_of=None, available_by=None):
        filters = "" if as_of is None else "AND observed_at <= ?"
        bindings = (kind, *self.identity, week)
        if as_of is not None:
            bindings += (stamp(as_of),)
        if available_by is not None:
            filters += " AND acquired_at <= ?"
            bindings += (stamp(available_by),)
        rows = self.query(f"""
            SELECT * FROM snapshots WHERE kind=? AND season=? AND league_id=? AND week IS ? {filters}
            ORDER BY observed_at IS NOT NULL DESC, observed_at DESC, id DESC LIMIT 1
        """, bindings)
        return rows[0] if rows else None

    def active_week(self):
        week = self.query("""
            SELECT max(week) AS latest FROM (
                SELECT s.week FROM snapshots s JOIN group_games g ON g.snapshot_id=s.id
                  WHERE s.season=? AND s.league_id=? AND g.visibility='revealed'
                UNION ALL
                SELECT p.week FROM snapshots s JOIN period_points p ON p.snapshot_id=s.id
                  WHERE s.season=? AND s.league_id=? AND (p.points>0 OR p.yahoo_winner_mark=1)
            )
        """, (*self.identity, *self.identity))[0]["latest"]
        return week or 1

    def snapshot(self, kind, week, raw, source, url, observed_at, archive, metadata=None):
        acquired_at = utc()
        observed_at = utc(observed_at) if observed_at else None
        if observed_at and observed_at > acquired_at:
            raise DataError("Observation time is in the future")
        digest = sha256(raw).hexdigest()
        args = (kind, *self.identity, week, digest, stamp(observed_at) if observed_at else None)
        old = self.query("""
            SELECT id, archive_path FROM snapshots
            WHERE kind=? AND season=? AND league_id=? AND week IS ? AND sha256=? AND observed_at IS ?
        """, args)
        archive_path = self.archive(raw, digest, archive) if archive else None
        if old:
            if archive_path and not old[0]["archive_path"]:
                self.db.execute("UPDATE snapshots SET archive_path=? WHERE id=?", (archive_path, old[0]["id"]))
            return old[0]["id"], False
        cur = self.db.execute("""
            INSERT INTO snapshots(kind, season, league_id, week, source, url, sha256,
                acquired_at, observed_at, archive_path, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (*args[:4], source, url, digest, stamp(acquired_at), args[-1], archive_path,
              json.dumps(metadata or {})))
        return cur.lastrowid, True

    def archive(self, raw, digest, extension):
        folder = self.path.parent / "raw"
        folder.mkdir(exist_ok=True)
        target = folder / f"{digest}.{extension}"
        if not target.exists():
            with NamedTemporaryFile(dir=folder, delete=False) as work:
                work.write(raw)
            Path(work.name).replace(target)
        return target.relative_to(self.path.parent).as_posix()

    def add_game(self, key):
        season, week, a, b = key.split("_")
        self.db.execute("INSERT OR IGNORE INTO games VALUES (?, ?, ?, ?, ?)", (key, int(season), int(week), a, b))

    def add_yahoo(self, page, raw, path, observed_at=None, archive=True, time_basis=None):
        with self.transaction():
            sid, inserted = self.snapshot(page.kind, page.week, raw, Path(path).name,
                                          page.url, observed_at, "html" if archive else None,
                                          {"time_basis": time_basis or "unknown"})
            if not inserted:
                return sid, False
            for game in page.games:
                self.add_game(game[0])
            self.db.executemany("INSERT OR IGNORE INTO participants VALUES (?, ?, ?)",
                                [(*self.identity, p[0]) for p in page.people])
            self.db.executemany("INSERT INTO standings VALUES (?, ?, ?, ?, ?)",
                                [(sid, *p) for p in page.people])
            if page.kind == "group":
                self.db.executemany("INSERT INTO group_games VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [(sid, *g) for g in page.games])
                self.db.executemany("INSERT INTO picks VALUES (?, ?, ?, ?, ?, ?, ?)",
                                    [(sid, *p) for p in page.picks])
            if page.kind == "distribution":
                self.db.executemany("INSERT INTO distribution VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [(sid, *g) for g in page.games])
            if page.kind == "performance":
                self.db.executemany("INSERT INTO period_points VALUES (?, ?, ?, ?, ?)",
                                    [(sid, *p) for p in page.period_points])
            return sid, True

    def add_provider(self, kind, data, raw, source, url, observed_at, metadata=None, *, archive=True):
        with self.transaction():
            extension = "csv" if kind == "schedule" else "json"
            sid, inserted = self.snapshot(kind, None, raw, source, url, observed_at,
                                          extension if archive else None, metadata)
            if inserted:
                for row in data:
                    self.add_game(row[0])
                if kind == "schedule":
                    self.db.executemany("INSERT INTO schedule VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                        [(sid, *row) for row in data])
                elif kind == "odds":
                    self.db.executemany("INSERT INTO odds VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                        [(sid, *row) for row in data])
                else:
                    raise DataError(f"Unknown provider table {kind}")
            return sid, inserted

    def save_run(self, week, decision_at, objective, report, slugged_games):
        with self.transaction():
            result = self.db.execute("""
                INSERT INTO model_runs(season, league_id, week, created_at, decision_at, objective, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (*self.identity, week, stamp(), stamp(decision_at), objective, json.dumps(report)))
            run_id = result.lastrowid
            self.db.executemany("INSERT INTO model_games VALUES (?, ?, ?)",
                                [(run_id, k, json.dumps(r)) for k, r in slugged_games.items()])
        return run_id
