"""Read-only prospective observations. Only recorded probabilities enter scoring."""
import csv
from dataclasses import dataclass, field, replace
from datetime import timedelta
import io
import json
import math
from types import SimpleNamespace

from . import opponent_ledger as ledger
from .domain import stamp, utc
from .opponent_features import CONFLICTS, History, deadlines, source_ids
from .opponent_forecast import CHALLENGER, LEGACY
from .state import make_week

MODELS = ("national", LEGACY, CHALLENGER)
LABELS = ("Yahoo national", "Legacy", "Pooled-history")
NEUTRAL = "pooled-history-neutral-team"


def annotate(forecast, prices):
    """Freeze evaluation-only predictions before recording. Leave the live blocks intact."""
    model = forecast.models.get(CHALLENGER)
    for ex, block in zip(forecast.examples, forecast.blocks, strict=True):
        ex.other["market_home_threshold"] = prices[ex.game.key].get("market_home_threshold")
        if model:
            neutral = replace(
                ex, people={pid: dict(values, team_history=0.0) for pid, values in ex.people.items()}
            )
            values = model.predict([(neutral, pid) for pid in block])
            ex.other["without_team"] = {str(pid): float(p) for pid, p in zip(block, values, strict=True)}


@dataclass
class Observation:
    week: int
    key: str
    pid: int
    favorite: str
    dog: str
    home: str | None
    spread: float | None
    actual: str | None
    probabilities: dict
    submission: float | None
    status: str = "revealed"
    features: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)

    @property
    def y(self):
        return int(self.favorite == self.actual) if self.actual else None

    @property
    def matched(self):
        return all(self.probabilities.get(m) is not None for m in MODELS)

    @property
    def p(self):
        return self.probabilities[CHALLENGER]

    @property
    def confidence(self):
        return max(self.p, 1 - self.p)

    @property
    def hit(self):
        return (self.p >= 0.5) == self.y

    @property
    def home_spread(self):
        if self.home and self.spread is not None:
            return -self.spread if self.home == self.favorite else self.spread

    def orient(self, value):
        return value if self.home == self.favorite else 1 - value


def eligible(store, week, game, deadline):
    """Recheck availability, including upstream archived training inputs, newest first."""
    rows = store.query(
        """SELECT * FROM opponent_forecasts WHERE season=? AND league_id=? AND week=? AND game_key=?
        AND cutoff<=recorded_at AND recorded_at<min(lock_at,?) ORDER BY recorded_at DESC,id DESC""",
        (*store.identity, week, game.key, deadline),
    )
    for row in rows:
        data = json.loads(row["payload"])
        src, other, meta = data["sources"], data["reproducibility"], data["models"]
        ids = set(other.get("odds", []))
        for history in other.get("history_sources", []):
            ids.update(history.values())
        for name in ("training_sources", "training_odds_sources"):
            ids.update(meta.get(name, []))
        if not ledger.source_eligible(
            store, SimpleNamespace(sources=src, cutoff=row["cutoff"], other={"odds": ids})
        ):
            continue
        joined = store.query(
            """SELECT d.*,s.home AS host,s.away,s.neutral,s.kickoff AS nfl_time
            FROM distribution d JOIN schedule s USING(game_key)
            WHERE d.snapshot_id=? AND s.snapshot_id=? AND game_key=?""",
            (src.get("distribution"), src.get("schedule"), game.key),
        )
        if not joined:
            continue
        line = joined[0]
        fav, dog = data["favorite"], data["underdog"]
        original = store.query(
            """SELECT * FROM group_games WHERE game_key=? AND snapshot_id=?""", (game.key, src.get("group"))
        )
        if (
            not original
            or original[0]["visibility"] == "revealed"
            or (original[0]["favorite"], original[0]["underdog"], original[0]["spread"])
            != (fav, dog, data["spread"])
            or not line["kickoff"]
            or not line["nfl_time"]
            or utc(line["kickoff"]) != utc(line["nfl_time"])
            or utc(row["recorded_at"]) >= utc(line["kickoff"]) - timedelta(minutes=store.league.lock_minutes)
            or {line["host"], line["away"]} != {fav, dog}
            or (line["home"] and line["home"] != line["host"])
            or {fav, dog} != {game.favorite, game.underdog}
        ):
            continue
        shares = {line["favorite"]: line["favorite_share"], line["underdog"]: line["dog_share"]}
        public = data.get("national")
        expected = None if data["spread"] is None else data["spread"] * (-1 if line["favorite"] == fav else 1)
        if (
            line["favorite_line"] != expected
            or set(shares) != {fav, dog}
            or None in shares.values()
            or sum(shares.values()) <= 0
            or public is None
            or not math.isclose(public, shares[fav] / sum(shares.values()))
        ):
            public = None
        context = store.query(
            "SELECT payload FROM opponent_context WHERE forecast_id=? AND recorded_at<?",
            (row["id"], deadline),
        )
        pilot = json.loads(context[0][0]) if context else {}
        return row, data, line, public, pilot


def load(store, through, roster):
    """Use the same verified reveal rules as settlement, including newer offline corrections."""
    now = stamp()
    enabled = ledger.installed(store)
    pids = sorted(set(roster) - {store.league.my_pick_set})
    history = History()
    people = {pid: {"name": f"Entry {pid}"} for pid in pids}
    observations = []
    for week in range(1, through + 1):
        if not store.latest("group", week, as_of=now, available_by=now):
            continue
        view = make_week(store, week, now, available_by=now)
        people.update({pid: view.people[pid] for pid in pids if pid in view.people})
        locks = deadlines(store, view)
        conflict = bool(CONFLICTS.intersection(code for code, _ in view.issues))
        for game in view.games:
            lock = locks.get(game.key)
            prior = ledger.prior_deadline(store, game.key) if enabled else None
            deadline = min(lock, prior or lock) if lock else None
            result = ledger.verified_choices(game, pids, lock, now, view.group["observed_at"], conflict)
            state = "revealed" if result is not None else "unresolved"
            if result is None and not conflict and lock and game.visibility != "revealed":
                state = "hidden"
            if result is not None:
                nfl = game.nfl or {}
                history.add(game, pids, game.national_fav, None if nfl.get("neutral") else nfl.get("home"))
            selected = eligible(store, week, game, deadline) if enabled and deadline else None
            proof = dict(
                lock=deadline,
                verified_lock=lock,
                reveal_sources=source_ids(view),
                reveal_observed=view.group["observed_at"],
                reveal_acquired=view.group["acquired_at"],
                reveal_state=state,
                forecast_state="eligible" if selected else "missing",
            )
            if not selected:
                for pid in pids:
                    observations.append(
                        Observation(
                            week,
                            game.key,
                            pid,
                            game.favorite,
                            game.underdog,
                            None,
                            game.spread,
                            (result or {}).get(pid),
                            {},
                            None,
                            "missing forecast" if state == "revealed" else state,
                            evidence=proof,
                        )
                    )
                continue
            row, data, line, public, pilot = selected
            if set(data["predictions"]) != {str(pid) for pid in pids}:
                state = proof["reveal_state"] = "unresolved"
                result = None
            other = data["reproducibility"]
            proof.update(
                revision=row["id"],
                cutoff=row["cutoff"],
                recorded=row["recorded_at"],
                original_lock=row["lock_at"],
                sources=data["sources"],
                models=data["models"],
                common=data["features"],
                history_sources=other.get("history_sources"),
                odds=other.get("odds"),
                cover=other.get("cover") if other.get("odds") else None,
                market_threshold=other.get("market_home_threshold") if other.get("odds") else None,
                home=line["host"],
                away=line["away"],
                neutral=line["neutral"],
                pilot=pilot,
            )
            for pid in pids:
                block = data["predictions"].get(str(pid), {})
                probs = {name: block.get(name) for name in MODELS}
                probs["national"] = public  # Never use the historical-frequency fallback.
                probs[NEUTRAL] = other.get("without_team", {}).get(str(pid))
                actual = (result or {}).get(pid)
                observations.append(
                    Observation(
                        week,
                        game.key,
                        pid,
                        data["favorite"],
                        data["underdog"],
                        None if line["neutral"] else line["host"],
                        data["spread"],
                        actual,
                        probs,
                        block.get("submission"),
                        "blank" if result is not None and not actual else state,
                        data["features_by_pid"].get(str(pid), {}),
                        proof,
                    )
                )
    return observations, people, history


def export(observations, profile, identity, people):
    buf = io.StringIO()
    writer = csv.writer(buf)
    keys = (
        "revision",
        "cutoff",
        "recorded",
        "original_lock",
        "lock",
        "verified_lock",
        "home",
        "away",
        "neutral",
        "market_threshold",
        "cover",
        "forecast_state",
        "reveal_state",
        "sources",
        "reveal_sources",
        "reveal_observed",
        "reveal_acquired",
        "odds",
        "common",
        "history_sources",
        "pilot",
        "models",
    )
    writer.writerow(
        (
            "profile",
            "season",
            "league",
            "week",
            "game",
            "pid",
            "name",
            "model",
            "version",
            "code",
            "fallback",
            "favorite",
            "underdog",
            "yahoo_spread",
            "national_favorite",
            "p_fav_given_pick",
            "p_dog_given_pick",
            "p_fav",
            "p_dog",
            "p_blank",
            "actual",
            "status",
            "features",
            *keys,
        )
    )
    for r in observations:
        meta = r.evidence.get("models", {})
        for model in (*MODELS, NEUTRAL):
            p, s = r.probabilities.get(model), r.submission
            if model == NEUTRAL and p is None:
                continue
            name = people[r.pid]["name"]
            if name.lstrip().startswith(("=", "+", "-", "@")):
                name = "'" + name
            writer.writerow(
                (
                    profile,
                    *identity,
                    r.week,
                    r.key,
                    r.pid,
                    name,
                    model,
                    meta.get("version"),
                    meta.get("code"),
                    meta.get("fallback") if model == CHALLENGER else None,
                    r.favorite,
                    r.dog,
                    r.spread,
                    r.probabilities.get("national"),
                    p,
                    None if p is None else 1 - p,
                    None if None in (p, s) else p * s,
                    None if None in (p, s) else (1 - p) * s,
                    None if s is None else 1 - s,
                    r.actual,
                    r.status,
                    json.dumps(r.features, sort_keys=True),
                    *(
                        json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v
                        for v in (r.evidence.get(k) for k in keys)
                    ),
                )
            )
    return buf.getvalue()
