"""Read documented NFL data feeds and pair opposing prices before they reach the model."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
import io
import json
import math
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .domain import DataError, game_key, stamp, team, utc

SCHEDULE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
ODDS_BASE = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
PLAYOFF_ROUNDS = {"WC": 1, "DIV": 2, "CON": 3, "SB": 4}
MISSING = {"", "NA", "NaN", "null"}


def read_url(url, provider, query=None):
    try:
        target = url + ("?" + urlencode(query) if query else "")
        with urlopen(Request(target, headers={"User-Agent": "local-nfl-pickem/0.1"}), timeout=35) as response:
            data = response.read()
            limits = {header: response.headers.get(header) for header in
                      ("x-requests-remaining", "x-requests-used", "x-requests-last")}
    except HTTPError as exc:
        raise DataError(f"{provider} returned HTTP {exc.code}") from None
    except (OSError, URLError):
        raise DataError(f"Could not reach {provider} from this machine") from None
    return data, utc(), limits


def numeric(value, converter=float):
    if value is None or str(value) in MISSING:
        return None
    try:
        number = converter(value)
    except (ValueError, TypeError) as err:
        raise DataError(f"Invalid provider numeric value {value!r}") from err
    if not math.isfinite(number):
        raise DataError(f"Nonfinite provider numeric value {value!r}")
    return number


def schedule_rows(raw, league, from_season=2010):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    fields = {"game_id", "season", "game_type", "week", "gameday", "gametime", "away_team",
              "home_team", "away_score", "home_score", "result", "total", "spread_line", "total_line",
              "home_spread_odds", "away_spread_odds", "location"}
    if not fields.issubset(reader.fieldnames or []):
        raise DataError("CSV is missing fields from nflverse's games.csv")
    seen = set()
    result = []
    eastern = ZoneInfo("America/New_York")
    for item in reader:
        season = int(item["season"])
        if not from_season <= season <= league.season:
            continue
        game_type = item["game_type"]
        season_regular_weeks = league.regular_weeks if season == league.season else (18 if season >= 2021 else 17)
        if game_type == "REG":
            week = int(item["week"])
        elif game_type in PLAYOFF_ROUNDS:
            week = season_regular_weeks + PLAYOFF_ROUNDS[game_type]
        else:
            continue
        home, away = team(item["home_team"]), team(item["away_team"])
        key = game_key(season, week, home, away)
        if key in seen:
            raise DataError(f"Duplicate nflverse matchup {key}")
        seen.add(key)
        game_time = item["gametime"]
        kickoff = None
        if game_time not in MISSING:
            dt = datetime.fromisoformat(item["gameday"] + "T" + game_time).replace(tzinfo=eastern)
            kickoff = stamp(dt)
        hs, ats = numeric(item["home_score"], int), numeric(item["away_score"], int)
        margin, total = numeric(item["result"], int), numeric(item["total"], int)
        if (hs is None) != (ats is None) or (hs is not None and (hs - ats != margin or hs + ats != total)):
            raise DataError(f"Inconsistent nflverse scores, margin or total for {key}")
        result.append((key, item["game_id"], game_type, kickoff, home, away, hs, ats,
                       numeric(item["spread_line"]), numeric(item["total_line"]),
                       numeric(item["home_spread_odds"]), numeric(item["away_spread_odds"]),
                       item["location"].lower() == "neutral"))
    if not result:
        raise DataError("No nflverse games in the requested season range")
    return result


def fetch_schedule(store, from_season=2010):
    raw, observed_at, _ = read_url(SCHEDULE_URL, "nflverse")
    rows = schedule_rows(raw, store.league, from_season)
    return store.add_provider("schedule", rows, raw, "nflverse games.csv", SCHEDULE_URL,
                              observed_at, {"from_season": from_season, "rows": len(rows)})


def decimal_price(american):
    if american is None or abs(american) < 100:
        return None
    return 1 + (american / 100 if american > 0 else 100 / -american)


def require_odds_key():
    key = os.environ.get("ODDS_API_KEY")
    if not key:
        raise DataError("Set ODDS_API_KEY in your local environment to collect sportsbook snapshots")
    return key


def market_feed(store, event_id=None):
    key = require_odds_key()
    if event_id and (len(event_id) != 32 or not all(c in "0123456789abcdef" for c in event_id)):
        raise DataError("Pass a 32-character event ID from a captured Odds API snapshot")
    tail = f"/events/{event_id}/odds" if event_id else "/odds"
    market = "alternate_spreads" if event_id else "spreads"
    return read_url(ODDS_BASE + tail, "The Odds API",
                    {"apiKey": key, "regions": "us", "markets": market, "oddsFormat": "decimal"})


def matched_game(event, schedule, tolerance_minutes):
    home, away = (team(event[side + "_team"]) for side in ("home", "away"))
    at = utc(event["commence_time"])
    candidate = [
        row for row in schedule if row["home"] == home and row["away"] == away and row["kickoff"]
        and abs(utc(row["kickoff"]) - at) <= timedelta(minutes=tolerance_minutes)
    ]
    if len(candidate) != 1:
        return None, at, home, away
    return candidate[0], at, home, away


def parse_odds(raw, schedule, observed_at, tolerance_minutes=60):
    payload = json.loads(raw)
    events = [payload] if isinstance(payload, dict) else payload
    seen = set()
    rows, problems = [], []
    for event in events:
        game, at, home, away = matched_game(event, schedule, tolerance_minutes)
        if game is None:
            problems.append(f"Unmatched {away} at {home} ({stamp(at)})")
            continue
        # Exclude in-game markets. A live line would leak partial game outcomes.
        if at <= observed_at or utc(game["kickoff"]) <= observed_at:
            continue
        for book in event["bookmakers"]:
            for market in book["markets"]:
                if market["key"] not in ("spreads", "alternate_spreads"):
                    continue
                updated = market.get("last_update") or book.get("last_update")
                quote_at = utc(updated) if updated else None
                if quote_at and (quote_at > observed_at + timedelta(minutes=1) or quote_at >= at):
                    problems.append(f"Excluded invalid quote time for {event['id']} / {book['key']}")
                    continue
                price_pairs = defaultdict(dict)
                for quote in market["outcomes"]:
                    code = team(quote["name"])
                    point, price = numeric(quote.get("point")), numeric(quote.get("price"))
                    if code not in (home, away) or point is None or price is None or price <= 1:
                        raise DataError("Invalid team, price or handicap in a spread market")
                    threshold = -point if code == home else point
                    pair = price_pairs[threshold]
                    if code in pair and pair[code] != price:
                        raise DataError(f"Conflicting same-book quote for {event['id']} {code} {point}")
                    pair[code] = price
                for threshold, pair in price_pairs.items():
                    if set(pair) != {home, away}:
                        continue
                    key = (game["game_key"], book["key"], market["key"], threshold)
                    if key in seen:
                        raise DataError(f"Duplicate odds market for {event['id']}")
                    seen.add(key)
                    rows.append((game["game_key"], event["id"], book["key"], market["key"], threshold,
                                 pair[home], pair[away], stamp(quote_at) if quote_at else None, stamp(at)))
    return rows, problems


def fetch_odds(store, event_id=None, *, schedule_snapshot=None, request_id=None):
    slate = schedule_snapshot if schedule_snapshot is not None else store.latest("schedule")
    if slate is None:
        raise DataError("Import or fetch the nflverse schedule before collecting odds")
    schedule = store.query("""
        SELECT s.* FROM schedule s JOIN games g USING(game_key)
        WHERE s.snapshot_id=? AND g.season=?
    """, (slate["id"], store.league.season))
    if event_id and not store.query("SELECT 1 FROM odds WHERE event_id=? LIMIT 1", (event_id,)):
        raise DataError("First collect the main slate and use an event ID from it")
    raw, observed, limits = market_feed(store, event_id)
    try:
        rows, problems = parse_odds(raw, schedule, observed)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise DataError("The Odds API returned invalid market data") from None
    endpoint = ODDS_BASE + (f"/events/{event_id}/odds" if event_id else "/odds")
    metadata = {"quota": limits, "unmatched": problems, "pairs": len(rows)}
    if request_id is not None:
        metadata["request_id"] = request_id
    sid, _ = store.add_provider("odds", rows, raw, "The Odds API", endpoint, observed, metadata)
    return sid, rows, problems, limits
