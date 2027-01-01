"""Private designations, paired totals in odds metadata and frozen journal evaluation."""
from datetime import timedelta
import json
import math

from . import providers, __version__
from .domain import stamp, utc, game_key, TEAM_NAMES
from .tiebreak import forecast, baseline


def configuration(folder, season):
    path = folder / "tiebreakers.json"
    try:
        if not path.exists():
            return {}, {}, ""
        doc = json.loads(path.read_text())
        if doc["season"] != season:
            raise ValueError
        result = {}
        for week, rows in doc.get("weeks", {}).items():
            if not 1 <= len(rows) <= 2:
                raise ValueError
            games = result[int(week)] = {}
            for item in rows:
                h, a = item["home"], item["away"]
                key = game_key(season, int(week), h, a)
                if (
                    key in games
                    or h not in TEAM_NAMES
                    or a not in TEAM_NAMES
                    or h == a
                    or not isinstance(item["lock"], str)
                    or not item["lock"]
                ):
                    raise ValueError
                games[key] = dict(home=h, away=a, lock=stamp(item["lock"]))
        team_locks = {}
        for week, value in doc.get("team_locks", {}).items():
            if not isinstance(value, str):
                raise ValueError
            team_locks[int(week)] = stamp(value)
        return result, team_locks, ""
    except (OSError, ValueError, AttributeError, TypeError, KeyError, OverflowError, RecursionError):
        return {}, {}, "Invalid tiebreakers.json. Check season, ordered matchups and ISO deadlines."


def totals(raw, schedule, observed):
    pairs = []
    for event in json.loads(raw):
        g, at, _, _ = providers.matched_game(event, schedule, 60)
        if not g or min(at, utc(g["kickoff"])) <= observed:
            continue
        for book in event["bookmakers"]:
            for market in book["markets"]:
                if market["key"] != "totals" or len(market.get("outcomes", [])) != 2:
                    continue
                try:
                    updated = market.get("last_update") or book.get("last_update")
                    if not updated or utc(updated) > observed:
                        continue
                    sides = {o["name"]: o for o in market["outcomes"]}
                    o, u = sides["Over"], sides["Under"]
                    line, op, up = float(o["point"]), float(o["price"]), float(u["price"])
                    if (
                        line != float(u["point"])
                        or not 0 < line < 150
                        or min(op, up) <= 1
                        or not math.isfinite(op + up)
                    ):
                        continue
                    pairs.append(
                        dict(
                            key=g["game_key"],
                            book=book["key"],
                            at=stamp(updated),
                            total=line,
                            over=op,
                            under=up,
                        )
                    )
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                    continue
    return pairs


def combined(store, *, schedule_snapshot, request_id):
    schedule = store.query(
        """SELECT s.* FROM schedule s JOIN games g USING(game_key)
        WHERE s.snapshot_id=? AND g.season=?""",
        (schedule_snapshot["id"], store.league.season),
    )
    endpoint = providers.ODDS_BASE + "/odds"
    raw, at, quota = providers.read_url(
        endpoint,
        "The Odds API",
        dict(
            apiKey=providers.require_odds_key(), regions="us", markets="spreads,totals", oddsFormat="decimal"
        ),
    )
    try:
        rows, problems = providers.parse_odds(raw, schedule, at)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise providers.DataError("The Odds API returned invalid market data") from None
    try:
        pairs = totals(raw, schedule, at)
    except Exception:
        pairs = []
        problems.append("Could not decode totals")
    meta = dict(request_id=request_id, quota=quota, unmatched=problems, pairs=len(rows), totals=pairs)
    sid, _ = store.add_provider("odds", rows, raw, "The Odds API", endpoint, at, meta)
    return sid, rows, problems, quota


def quote(store, key, cutoff, minutes):
    lower = utc(cutoff) - timedelta(minutes=minutes)
    rows = store.query(
        """SELECT id,metadata_json FROM snapshots WHERE season=? AND league_id=?
        AND kind='odds' AND observed_at BETWEEN ? AND ? AND acquired_at<=?
        ORDER BY observed_at DESC,id DESC""",
        (*store.identity, stamp(lower), cutoff, cutoff),
    )
    for row in rows:
        pairs = [
            q
            for q in json.loads(row["metadata_json"]).get("totals", [])
            if q["key"] == key and lower <= utc(q["at"]) <= utc(cutoff)
        ]
        if pairs:
            pairs.sort(key=lambda q: (q["total"], q["book"]))
            return dict(pairs[(len(pairs) - 1) // 2], snapshot=row["id"])


def archived(db):
    history = {}
    for rid, recorded, blob in db.execute(
        "SELECT id,recorded,json_extract(data,'$.tiebreakers.games') FROM reports ORDER BY id"
    ):
        for row in json.loads(blob or "[]"):
            key = row["key"]
            old = history.setdefault(key, dict(lock=row["lock"], versions=[]))
            old["lock"] = min(old["lock"], row["lock"])
            if "use" in row:
                row.pop("plots", None)
                old["versions"].append((rid, recorded, row))
    return history


def settlement(store, sid, history, cutoff):
    results = []
    for key, entry in history.items():
        if entry["lock"] > cutoff:
            continue
        eligible = [(rid, at, r) for rid, at, r in entry["versions"] if at < entry["lock"] and at <= cutoff]
        if not eligible:
            continue
        rid, at, r = eligible[-1]
        record = dict(key=key, revision=rid, recorded=at, lock=entry["lock"])
        rows = store.query(
            """SELECT home_score,away_score FROM schedule
            WHERE snapshot_id=? AND game_key=? AND home=? AND away=?""",
            (sid, key, r["home"], r["away"]),
        )
        if rows and None not in tuple(rows[0]):
            h, a = rows[0]
            record.update(
                actual=[h, a],
                errors={
                    k: [u - h, v - a, u + v - h - a]
                    for k, (u, v) in dict(r["scores"], production=r["scores"][r["use"]]).items()
                },
            )
        results.append(record)
    return results


def build(store, db, data, cfg, view, choices):
    history = archived(db)
    context = getattr(cfg, "tie_context", {})
    games = []
    week = data["week"]
    from .weekly_scores import designations, weekly, settle

    locks = {g["key"]: g["lock"] for g in data["games"]}
    specs, source = designations(store, view, locks, cfg.tie_config.get(week))
    freeze = min(locks.values()) if locks and all(locks.values()) else None
    freeze = cfg.team_locks.get(week, freeze)
    if cfg.tie_warning.startswith("Invalid"):
        specs, freeze = {}, None
    result = dict(
        version=__version__,
        games=games,
        context=context,
        diagnostic=cfg.tie_warning or source,
        team_history=settle(db, store, view.schedule["id"], data["cutoff"]),
        settled=settlement(store, view.schedule["id"], history, data["cutoff"]),
    )
    matches = {g.key: g for g in view.games}
    training = [
        tuple(r)
        for r in store.query(
            """SELECT home_score,away_score,home_threshold,market_total
        FROM schedule JOIN games USING(game_key) WHERE snapshot_id=? AND season<?
        AND season>=2010 AND home_score IS NOT NULL AND away_score IS NOT NULL AND home_threshold IS NOT NULL
        AND market_total IS NOT NULL ORDER BY game_key""",
            (view.schedule["id"], store.league.season),
        )
    ]
    try:
        result["teams"] = weekly(store, view, data, cfg, training, freeze, quote)
    except Exception as exc:
        result["teams"] = dict(error=f"Weekly scores unavailable ({type(exc).__name__})")
    for key, spec in specs.items():
        row = dict(spec, key=key, submissions={})
        games.append(row)
        g = matches.get(key)
        if (
            not g
            or not g.nfl
            or (g.nfl["home"], g.nfl["away"]) != (spec["home"], spec["away"])
            or not locks[key]
        ):
            row["error"] = "Unverified matchup or deadline"
            continue
        row["lock"] = min(spec["lock"], stamp(locks[key]), history.get(key, spec)["lock"])
        if g.status != "upcoming" or row["lock"] <= max(data["cutoff"], stamp()):
            row["error"] = "Locked · no new prediction"
            continue
        q = quote(store, key, data["cutoff"], cfg.odds_max_age_minutes)
        if not q or key not in choices:
            row["error"] = "Missing or stale paired totals or ATS decision"
            continue
        price = choices[key]
        line = price["market_home_threshold"]
        pick = int(price["chosen"] != spec["home"])
        order = [0, 1, 2] if g.favorite == spec["home"] else [1, 0, 2]
        ats = [price["probabilities"][i] for i in order]
        shares = context.get("shares", {}).get(key)
        row.update(
            quote=q,
            line=line,
            ats=ats,
            chosen=price["chosen"],
            yahoo=g.home_threshold or 0.0,
            scores=dict(B0=baseline(line, q["total"])),
        )
        try:
            row.update(
                forecast(
                    training,
                    line,
                    q["total"],
                    q["under"] / (q["over"] + q["under"]),
                    row["yahoo"],
                    ats,
                    pick,
                    [shares[i] for i in order] if shares else None,
                    context.get("ess", 0),
                )
            )
        except ValueError:
            row["error"] = "Insufficient historical scores or incompatible calibration"
    for row in games:
        if "use" in row and row["lock"] <= stamp():
            key, lock = row["key"], row["lock"]
            row.clear()
            row.update(specs[key], key=key, error="Locked during evaluation")
            row["lock"] = lock
    return result
