"""Local append-only selection forecasts and reveal evidence."""
from dataclasses import dataclass
import json

from .domain import DataError, stamp, utc
from .opponent_features import (CONFLICTS, Example, deadlines, source_ids, visible_result)
from .state import Match, make_week

MIGRATION = (
    """CREATE TABLE opponent_forecasts (
       id INTEGER PRIMARY KEY, season INTEGER NOT NULL, league_id INTEGER NOT NULL,
       week INTEGER NOT NULL, game_key TEXT NOT NULL REFERENCES games(game_key),
       cutoff TEXT NOT NULL, lock_at TEXT NOT NULL, recorded_at TEXT, payload TEXT NOT NULL,
       FOREIGN KEY(season, league_id) REFERENCES leagues(season, league_id)
    )""",
    """CREATE TABLE opponent_reveals (
       id INTEGER PRIMARY KEY, season INTEGER NOT NULL, league_id INTEGER NOT NULL, week INTEGER NOT NULL,
       game_key TEXT NOT NULL REFERENCES games(game_key), recorded_at TEXT NOT NULL, payload TEXT NOT NULL,
       FOREIGN KEY(season, league_id) REFERENCES leagues(season, league_id)
    )""",
    """CREATE TABLE opponent_context (
       forecast_id INTEGER PRIMARY KEY REFERENCES opponent_forecasts(id),
       recorded_at TEXT NOT NULL, payload TEXT NOT NULL
    )""",
    "CREATE INDEX opponent_forecast_key ON opponent_forecasts(season, league_id, game_key, id)",
    "CREATE INDEX opponent_reveal_key ON opponent_reveals(season, league_id, game_key, id)",
)


def installed(store):
    return bool(store.query("SELECT 1 FROM sqlite_master WHERE name='opponent_schema' AND type='table'"))


def migrate(store):
    with store.transaction():
        store.db.execute("CREATE TABLE IF NOT EXISTS opponent_schema (version INTEGER PRIMARY KEY)")
        version = store.query("SELECT max(version) FROM opponent_schema")[0][0]
        if version is None:
            for statement in MIGRATION:
                store.db.execute(statement)
            store.db.execute("INSERT INTO opponent_schema VALUES (1)")
        elif version != 1:
            raise DataError(f"Unsupported opponent forecast schema {version}")


def prior_deadline(store, key):
    row = store.query("""
        SELECT min(lock_at) FROM opponent_forecasts WHERE season=? AND league_id=? AND game_key=?
        AND recorded_at IS NOT NULL
    """, (*store.identity, key))[0][0]
    evidence = latest_reveal(store, key)
    return min(filter(None, (row, evidence.get("earliest_lock"))), default=None)


def latest_reveal(store, key):
    rows = store.query("""
        SELECT payload FROM opponent_reveals WHERE season=? AND league_id=? AND game_key=? ORDER BY id DESC LIMIT 1
    """, (*store.identity, key))
    return json.loads(rows[0][0]) if rows else {}


def latest(store, key, deadline):
    return next(iter(store.query("""
        SELECT * FROM opponent_forecasts WHERE season=? AND league_id=? AND game_key=?
        AND cutoff <= recorded_at AND recorded_at < min(lock_at, ?)
        ORDER BY recorded_at DESC, id DESC LIMIT 1
    """, (*store.identity, key, deadline))), None)


def source_eligible(store, ex):
    ids = set(ex.sources.values()) | set(ex.other.get("odds", []))
    if not ids or ex.cutoff is None:
        return False
    bind = ",".join("?" for _ in ids)
    rows = store.query(f"""
        SELECT id FROM snapshots WHERE season=? AND league_id=? AND observed_at<=? AND acquired_at<=?
        AND id IN ({bind})
    """, (*store.identity, ex.cutoff, ex.cutoff, *sorted(ids)))
    return len(rows) == len(ids)


@dataclass
class Recording:
    recorded: int = 0
    reused: int = 0
    retained: int = 0
    missing: int = 0

    def unavailable(self, previous, block):
        archived = json.loads(previous["payload"])["predictions"] if previous else {}
        if block and archived.keys() == {str(pid) for pid in block} and all(
            archived[str(pid)].keys() >= predictions.keys() for pid, predictions in block.items()
        ):
            self.retained += 1
        else:
            self.missing += 1


def record(store, examples, predictions, model_metadata):
    coverage = Recording()
    batches = []
    with store.transaction():
        for ex, block in zip(examples, predictions, strict=True):
            prior = prior_deadline(store, ex.game.key)
            lock = min(ex.lock, prior or ex.lock) if ex.lock else None
            now = stamp()
            old = latest(store, ex.game.key, lock) if lock else None
            if (not lock or not ex.cutoff or not ex.cutoff <= now < lock or ex.game.status != "upcoming"
                    or ex.game.visibility == "revealed" or not block or not source_eligible(store, ex)):
                coverage.unavailable(old, block)
                continue
            payload = json.dumps({
                "models": model_metadata, "sources": ex.sources, "features": ex.common, "features_by_pid": ex.people,
                "predictions": block, "favorite": ex.game.favorite, "underdog": ex.game.underdog,
                "spread": ex.game.spread, "national": ex.public, "reproducibility": ex.other,
                "aggregate": {name: sum(p[name] * p["submission"] for p in block.values())
                              / sum(p["submission"] for p in block.values())
                              for name in next(iter(block.values())) if name != "submission"},
            }, sort_keys=True)
            if old and old["lock_at"] == lock:
                # Elapsed clock time is descriptive and has no effect on the fitted models.
                previous = json.loads(old["payload"])
                current = json.loads(payload)
                for item in (previous, current):
                    item["features"].pop("hours_to_lock", None)
                    item["models"].pop("cutoff", None)
                if previous == current:
                    coverage.reused += 1
                    continue
            row = store.db.execute("""
                INSERT INTO opponent_forecasts(season, league_id, week, game_key, cutoff, lock_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (*store.identity, ex.week, ex.game.key, ex.cutoff, lock, payload))
            batches.append((row.lastrowid, ex.cutoff, lock, old, block))
    if not batches:
        return coverage
    recorded = stamp()
    with store.transaction():
        store.db.executemany("UPDATE opponent_forecasts SET recorded_at=? WHERE id=?",
                             [(recorded, row) for row, *_ in batches])
    for _, cutoff, lock, previous, block in batches:
        if cutoff <= recorded < lock:
            coverage.recorded += 1
        else:
            coverage.unavailable(previous, block)
    return coverage


def record_context(store, examples, relevant):
    """Attach pre-lock pilot membership to the eligible forecast without changing its payload."""
    payload = json.dumps({scope: list(result["thresholds"][0.05]["relevant"])
                          for scope, result in relevant.items()}, sort_keys=True)
    with store.transaction():
        now = stamp()
        for ex in examples:
            lock = prior_deadline(store, ex.game.key)
            if lock is None or now >= lock:
                continue
            row = latest(store, ex.game.key, lock)
            if row and row["cutoff"] <= ex.cutoff:
                # Deduplicated repeats with identical features retain the first pilot.
                store.db.execute("INSERT OR IGNORE INTO opponent_context VALUES (?, ?, ?)",
                                 (row["id"], now, payload))


def verified_choices(game, roster, lock, cutoff, observed, conflicts):
    """Use exactly the same reveal gate for settlement and offline inspection."""
    if game and lock and lock <= cutoff and observed and observed >= lock and not conflicts:
        return visible_result(game, roster)


def settle(store, through, cutoff):
    cutoff = stamp(cutoff)
    weeks = store.query("""SELECT DISTINCT week FROM opponent_forecasts WHERE season=? AND league_id=? AND week<=?""",
                        (*store.identity, through))
    for (week,) in weeks:
        if not store.latest("group", week, as_of=cutoff, available_by=cutoff):
            continue
        view = make_week(store, week, cutoff, available_by=cutoff)
        locks = deadlines(store, view)
        roster = tuple(pid for pid in view.people if pid != store.league.my_pick_set)
        conflicts = bool(CONFLICTS.intersection(code for code, _ in view.issues))
        matches = {game.key: game for game in view.games}
        keys = store.query("""SELECT DISTINCT game_key FROM opponent_forecasts
                           WHERE season=? AND league_id=? AND week=?""", (*store.identity, week))
        with store.transaction():
            for (key,) in keys:
                game = matches.get(key)
                lock = locks.get(key)
                prior = prior_deadline(store, key)
                earliest = min(prior or lock, lock) if lock else prior
                old = latest_reveal(store, key)
                if not earliest or (earliest > cutoff and not old):
                    continue
                choices = verified_choices(game, roster, lock, cutoff, view.group["observed_at"], conflicts)
                # Reconciled kickoff moving later cannot reopen a recorded lock.
                state = {"earliest_lock": earliest, "lock": lock, "choices": choices}
                if json.dumps(state, sort_keys=True) == json.dumps({key: old.get(key) for key in state}, sort_keys=True):
                    continue
                store.db.execute("""
                    INSERT INTO opponent_reveals(season, league_id, week, game_key, recorded_at, payload)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (*store.identity, week, key, stamp(),
                      json.dumps({**state, "sources": source_ids(view)}, sort_keys=True)))


def settled_examples(store, through):
    examples = []
    coverage = {"forecast_games": 0, "revealed_games": 0, "scored_games": 0}
    if not installed(store):
        return examples, coverage
    for key, week in store.query("""SELECT DISTINCT game_key, week FROM opponent_forecasts
                                 WHERE season=? AND league_id=? AND week<=? ORDER BY week, game_key""",
                                 (*store.identity, through)):
        coverage["forecast_games"] += 1
        evidence = latest_reveal(store, key)
        if evidence.get("choices") is None:
            continue
        coverage["revealed_games"] += 1
        row = latest(store, key, evidence["earliest_lock"])
        if not row:
            continue
        data = json.loads(row["payload"])
        favorite, dog = data["favorite"], data["underdog"]
        actual = evidence["choices"]
        if set(actual) != set(data["predictions"]) or any(team not in (None, favorite, dog) for team in actual.values()):
            continue
        block = {int(pid): pred for pid, pred in data["predictions"].items()}
        game = Match(key, favorite, dog, data["spread"], "revealed", "locked", None, None, None,
                     row["lock_at"], data["national"], None, {})
        outcome = {int(pid): None if team is None else int(team == favorite) for pid, team in actual.items()}
        example = Example(week, game, tuple(block), row["cutoff"], row["lock_at"], data["sources"],
                          data["features"], {int(pid): features for pid, features in data["features_by_pid"].items()},
                          outcome, other=data["reproducibility"])
        context = store.query("SELECT recorded_at, payload FROM opponent_context WHERE forecast_id=?", (row["id"],))
        if context and context[0]["recorded_at"] < evidence["earliest_lock"]:
            example.other["relevant"] = json.loads(context[0]["payload"])
        examples.append((example, block))
        coverage["scored_games"] += 1
    return examples, coverage
