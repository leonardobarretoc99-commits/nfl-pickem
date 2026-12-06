"""Versioned prospective ledger. Existing decision-run tables are independent."""
import json

from .domain import DataError, stamp, utc

MIGRATION = (
    """CREATE TABLE strategy_cohorts (
        id INTEGER PRIMARY KEY, season INTEGER NOT NULL, league_id INTEGER NOT NULL,
        first_week INTEGER NOT NULL, enabled_at TEXT NOT NULL, config TEXT NOT NULL,
        code_version TEXT NOT NULL, started_at TEXT, opening_points INTEGER,
        opening_snapshot INTEGER REFERENCES snapshots(id),
        UNIQUE(season, league_id, first_week, code_version, config),
        FOREIGN KEY(season, league_id) REFERENCES leagues(season, league_id)
    )""",
    """CREATE TABLE strategy_versions (
        id INTEGER PRIMARY KEY, cohort_id INTEGER NOT NULL REFERENCES strategy_cohorts(id),
        policy TEXT NOT NULL, UNIQUE(cohort_id, policy)
    )""",
    """CREATE TABLE strategy_batches (
        id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES strategy_versions(id),
        week INTEGER NOT NULL, cutoff TEXT NOT NULL, recorded_at TEXT, inputs TEXT NOT NULL
    )""",
    """CREATE TABLE strategy_picks (
        batch_id INTEGER NOT NULL REFERENCES strategy_batches(id),
        game_key TEXT NOT NULL REFERENCES games(game_key), team TEXT NOT NULL,
        favorite TEXT NOT NULL, spread REAL, lock_at TEXT NOT NULL, forecast TEXT,
        PRIMARY KEY(batch_id, game_key)
    )""",
    """CREATE TABLE strategy_frozen (
        version_id INTEGER NOT NULL REFERENCES strategy_versions(id),
        game_key TEXT NOT NULL REFERENCES games(game_key), batch_id INTEGER,
        lock_at TEXT NOT NULL, frozen_at TEXT NOT NULL,
        PRIMARY KEY(version_id, game_key),
        FOREIGN KEY(batch_id, game_key) REFERENCES strategy_picks(batch_id, game_key)
    )""",
    """CREATE TABLE strategy_results (
        id INTEGER PRIMARY KEY, cohort_id INTEGER NOT NULL REFERENCES strategy_cohorts(id),
        game_key TEXT NOT NULL REFERENCES games(game_key), recorded_at TEXT NOT NULL, evidence TEXT NOT NULL
    )""",
    "CREATE INDEX strategy_batches_version ON strategy_batches(version_id, week, recorded_at)",
    "CREATE INDEX strategy_results_game ON strategy_results(cohort_id, game_key, id)",
)


def installed(store):
    return bool(store.query("SELECT 1 FROM sqlite_master WHERE name='strategy_schema' AND type='table'"))


def migrate(store):
    with store.transaction():
        store.db.execute("CREATE TABLE IF NOT EXISTS strategy_schema (version INTEGER PRIMARY KEY)")
        rows = store.query("SELECT max(version) FROM strategy_schema")
        version = rows[0][0]
        if version not in (None, 1):
            raise DataError(f"Unsupported strategy schema version {version}")
        if version is None:
            for statement in MIGRATION:
                store.db.execute(statement)
            store.db.execute("INSERT INTO strategy_schema VALUES (1)")


def cohorts(store):
    if not installed(store):
        return []
    return store.query("SELECT * FROM strategy_cohorts WHERE season=? AND league_id=? ORDER BY id", store.identity)


def versions(store, cohort):
    return store.query("SELECT * FROM strategy_versions WHERE cohort_id=? ORDER BY id", (cohort["id"],))


def record_batch(store, version, week, cutoff, inputs, picks):
    """Confirm only after SQLite has durably stored the batch, using the observed completion time."""
    now = utc()
    if utc(cutoff) > now:
        raise DataError("Strategy input cutoff is in the future")
    encoded = json.dumps(inputs, sort_keys=True)
    with store.transaction():
        eligible = []
        for key, team, favorite, spread, lock, forecast in picks:
            if now >= utc(lock) or store.query(
                "SELECT 1 FROM strategy_frozen WHERE version_id=? AND game_key=?", (version, key)
            ):
                continue
            previous = latest_pick(store, version, key, lock)
            if previous and (previous["team"], previous["inputs"], previous["lock_at"]) == (team, encoded, lock):
                continue
            eligible.append((key, team, favorite, spread, lock, json.dumps(forecast)))
        if not eligible:
            return 0
        batch = store.db.execute("""
            INSERT INTO strategy_batches(version_id, week, cutoff, inputs) VALUES (?, ?, ?, ?)
        """, (version, week, stamp(cutoff), encoded)).lastrowid
        store.db.executemany("INSERT INTO strategy_picks VALUES (?, ?, ?, ?, ?, ?, ?)",
                             [(batch, *row) for row in eligible])
    completed = stamp()
    with store.transaction():
        store.db.execute("UPDATE strategy_batches SET recorded_at=? WHERE id=?", (completed, batch))
    return sum(completed < row[4] for row in eligible)


def eligible_pick(pick, lock):
    """A recorded pick must precede every applicable, reconciled deadline."""
    if not lock or not pick["team"] or not pick["recorded_at"]:
        return False
    if "cutoff" in pick.keys() and pick["cutoff"] > pick["recorded_at"]:
        return False
    frozen_lock = pick["frozen_lock"] if "frozen_lock" in pick.keys() else None
    return pick["recorded_at"] < min(lock, pick["lock_at"], frozen_lock or lock)


def latest_pick(store, version, key, lock):
    rows = store.query("""
        SELECT p.*, b.cutoff, b.recorded_at, b.inputs FROM strategy_picks p JOIN strategy_batches b ON b.id=p.batch_id
        WHERE b.version_id=? AND p.game_key=? AND b.recorded_at<?
        ORDER BY b.recorded_at DESC, b.id DESC
    """, (version, key, lock))
    return next((pick for pick in rows if eligible_pick(pick, lock)), None)


def freeze(store, version, key, lock, at):
    pick = latest_pick(store, version, key, lock)
    store.db.execute("INSERT OR IGNORE INTO strategy_frozen VALUES (?, ?, ?, ?, ?)",
                     (version, key, pick["batch_id"] if pick else None, lock, stamp(at)))


def results(store, cohort):
    return {row["game_key"]: json.loads(row["evidence"]) for row in store.query("""
        SELECT r.game_key, r.evidence FROM strategy_results r
        WHERE r.cohort_id=? AND r.id=(SELECT max(s.id) FROM strategy_results s
                                   WHERE s.cohort_id=r.cohort_id AND s.game_key=r.game_key)
    """, (cohort["id"],))}


def pick_history(store, cohort, week):
    """Derive revision disposition without changing any recorded pick."""
    evidence = results(store, cohort)
    rows = store.query("""
        SELECT v.policy, p.*, b.cutoff, b.recorded_at, b.inputs, f.batch_id AS frozen_batch,
               f.lock_at AS frozen_lock
        FROM strategy_picks p JOIN strategy_batches b ON p.batch_id=b.id
        JOIN strategy_versions v ON b.version_id=v.id
        LEFT JOIN strategy_frozen f ON f.version_id=v.id AND f.game_key=p.game_key
        WHERE v.cohort_id=? AND b.week=?
        ORDER BY v.policy, p.game_key, b.recorded_at DESC, b.id DESC
    """, (cohort["id"], week))
    seen = set()
    revisions = []
    for row in rows:
        entry = dict(row)
        actual_lock = evidence.get(row["game_key"], {}).get("lock", row["lock_at"])
        key = (row["policy"], row["game_key"])
        if row["recorded_at"] is None:
            status = "unconfirmed"
        elif actual_lock is None:
            status = "lock unresolved"
        elif not eligible_pick(row, actual_lock):
            status = "late or invalidated"
        elif row["frozen_lock"]:
            status = "frozen" if row["batch_id"] == row["frozen_batch"] else "superseded"
        else:
            status = "superseded" if key in seen else "eligible"
        if status in ("eligible", "frozen"):
            seen.add(key)
        forecast = json.loads(row["forecast"])
        cover = None if forecast is None else forecast[0 if row["team"] == row["favorite"] else 1]
        entry.update(status=status, inputs=json.loads(row["inputs"]), forecast=forecast,
                     selected_cover_probability=cover)
        revisions.append(entry)
    for row in store.query("""
        SELECT v.policy, f.game_key, f.lock_at, f.frozen_at
        FROM strategy_frozen f JOIN strategy_versions v ON f.version_id=v.id
        JOIN games g ON g.game_key=f.game_key
        WHERE v.cohort_id=? AND g.week=? AND f.batch_id IS NULL ORDER BY v.policy, f.game_key
    """, (cohort["id"], week)):
        unresolved = evidence.get(row["game_key"], {}).get("lock", row["lock_at"]) is None
        revisions.append({**dict(row), "team": None, "status": "lock unresolved" if unresolved else "missing"})
    return revisions
