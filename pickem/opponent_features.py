"""Game-blocked examples with explicit capture provenance and missing targets."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from zoneinfo import ZoneInfo

import numpy as np

from .domain import DataError, stamp, utc
from .probability import at_yahoo, current_quotes, fit_from_store, indicative_quote
from .state import make_week, rows_by_key

SOURCES = ("group", "distribution", "performance", "schedule")
CONFLICTS = {"join", "line", "distribution", "roster", "timestamp"}
DIVISION = {team: i for i, division in enumerate((
    "BUF MIA NE NYJ", "BAL CIN CLE PIT", "HOU IND JAX TEN", "DEN KC LAC LV",
    "DAL NYG PHI WAS", "CHI DET GB MIN", "ATL CAR NO TB", "ARI LAR SEA SF",
)) for team in division.split()}


def source_ids(view):
    return {kind: snapshot["id"] for kind in SOURCES if (snapshot := getattr(view, kind)) is not None}


def deadlines(store, view, distribution=None):
    if distribution is None:
        distribution = rows_by_key(store, "distribution", view.distribution)
    result = {}
    for game in view.games:
        yahoo = distribution.get(game.key, {}).get("kickoff")
        nfl = (game.nfl or {}).get("kickoff")
        if yahoo and nfl and utc(yahoo) == utc(nfl):
            result[game.key] = stamp(utc(yahoo) - timedelta(minutes=store.league.lock_minutes))
    return result


def visible_result(game, pids):
    # A blank on a fully revealed grid is a non-submission. A mask, absent cell or
    # partially imported roster is indeterminate even when some choices are visible.
    if (game.visibility != "revealed" or any(pid not in game.cells for pid in pids)
            or any(cell["cell_state"] == "mask" for cell in game.cells.values())):
        return None
    if any(cell["team"] not in (None, game.favorite, game.underdog) for cell in game.cells.values()):
        return None
    return {pid: game.cells[pid]["team"] for pid in pids}


@dataclass
class Example:
    week: int
    game: object
    pids: tuple
    cutoff: str | None
    lock: str | None
    sources: dict
    common: dict
    people: dict
    outcome: dict | None = None
    label_at: str | None = None
    other: dict = field(default_factory=dict)

    @property
    def public(self):
        return self.game.national_fav


class History:
    def __init__(self):
        # submissions, confirmed rows, favorites, consensus, consensus n, popularity,
        # home picks, home n, ATS wins, ATS n, residual, market n, large fav, large n.
        self.totals = defaultdict(lambda: np.zeros(14))
        self.recent = defaultdict(lambda: np.zeros(3))
        self.teams = defaultdict(lambda: np.zeros(2))

    def add(self, game, pids, public=None, home=None, price=None, decay=1.0):
        result = visible_result(game, pids)
        if result is None:
            return
        for pid, team in result.items():
            stats = self.totals[pid]
            stats[1] += 1
            recent = self.recent[pid]
            recent[:] *= decay
            recent[1] += 1
            if team is None:
                continue
            favorite = team == game.favorite
            stats[0] += 1
            stats[2] += favorite
            recent[0] += 1
            recent[2] += favorite
            for candidate in (game.favorite, game.underdog):
                record = self.teams[pid, candidate]
                record[0] += team == candidate
                record[1] += 1
            if public is not None:
                if public != 0.5:
                    stats[3] += favorite == (public > 0.5)
                    stats[4] += 1
                stats[5] += (public if favorite else 1 - public) - 0.5
            if home:
                stats[6] += team == home
                stats[7] += 1
            if game.status == "graded":
                hit = team == game.resolved_winner
                stats[8] += hit
                stats[9] += 1
                if price:
                    stats[10] += hit - price["probabilities"][0 if favorite else 1]
                    stats[11] += 1
            if game.spread is not None and game.spread >= 6:
                stats[12] += favorite
                stats[13] += 1

    def profile(self, pid, game):
        made, played, fav, cons, cons_n, pop, home, home_n, wins, graded, resid, priced, big, big_n = self.totals[pid]
        short_made, _, short_fav = self.recent[pid]
        favorite = (fav + 12) / (made + 24)
        f, nf = self.teams[pid, game.favorite]
        d, nd = self.teams[pid, game.underdog]
        return {
            "favorite_history": favorite - 0.5,
            "consensus_history": (cons - 0.5 * cons_n) / (24 + cons_n),
            "popularity_history": pop / (24 + cons_n),
            "home_history": (home - 0.5 * home_n) / (24 + home_n),
            "spread_history": (big + 12) / (24 + big_n) - favorite,
            "recent_history": (short_fav + 6) / (12 + short_made) - favorite,
            "team_history": (f + 12) / (24 + nf) - (d + 12) / (24 + nd),
            "submission_history": (made + 23) / (24 + played),
            "ats_history": (wins - 0.5 * graded) / (90 + graded),
            "market_residual_history": resid / (90 + priced),
            "played": int(played), "made": int(made), "favorites": int(fav), "consensus_n": int(cons_n),
            "home_n": int(home_n), "graded": int(graded), "priced": int(priced),
        }


def examples_for_view(store, view, pids, records, prices, cutoff, games, locks, *, retrospective=False,
                      settled_weeks=None):
    prices = prices or {}
    if view.before and all(pid in view.before for pid in pids):
        weekly = {pid: 0 if retrospective else view.people[pid]["points"] for pid in pids}
        cumulative = {pid: view.before[pid] + weekly[pid] for pid in pids}
        weekly_order = sorted(weekly.values(), reverse=True)
        order = sorted(cumulative.values(), reverse=True)
    else:
        weekly, cumulative, weekly_order, order = {}, {}, [], []
    remaining = sum(g.status not in ("graded", "push") for g in view.games)
    remaining = len(view.games) if retrospective else remaining
    own = store.league.my_pick_set
    examples = []
    for game in games:
        public = game.national_fav
        home = (game.nfl or {}).get("home")
        price = prices.get(game.key)
        market = price["probabilities"] if price else None
        fair = market[0] / (market[0] + market[1]) if market and market[0] + market[1] else None
        move = ((price["market_home_threshold"] - (game.home_threshold or 0))
                * (1 if home == game.favorite else -1) if price else None)
        kickoff = utc(game.kickoff).astimezone(ZoneInfo("America/New_York")) if game.kickoff else None
        lock = locks.get(game.key)
        common = {
            "consensus": float(np.log(np.clip(public, .005, .995) / np.clip(1 - public, .005, .995)))
            if public is not None else 0.0,
            "no_public": float(public is None),
            "spread": (game.spread - 4) / 4 if game.spread is not None else 0.0,
            "off": float(game.spread is None),
            "home": 0.0 if home is None or (game.nfl or {}).get("neutral") else (1.0 if home == game.favorite else -1.0),
            "division": float(DIVISION.get(game.favorite) == DIVISION.get(game.underdog)),
            "primetime": float(kickoff.hour >= 19) if kickoff else 0.0,
            "week": (view.week - 9) / 8,
            "market": 10 * (fair - 0.5) if fair is not None else 0.0,
            "move": float(np.clip(move, -7, 7)) / 3 if move is not None else 0.0,
            # Residual response beyond separate cover and popularity terms.
            "value": 4 * ((fair - public) * abs(fair - public)) if fair is not None and public is not None else 0.0,
            "no_market": float(fair is None),
            "hours_to_lock": (utc(lock) - utc(cutoff)).total_seconds() / 3600 if lock and cutoff else None,
        }
        people = {}
        for pid in pids:
            profile = records.profile(pid, game)
            points = cumulative.get(pid)
            if points is not None:
                rank = order.index(points) + 1
                edge = points - (order[rank] if rank < len(order) else points)
                urgency = np.clip((order[min(1, len(order) - 1)] - points) / max(1, remaining), -1, 2)
                profile.update(urgency=float(urgency), protect=float(min(edge / max(1, remaining), 1)),
                               rank=rank, weekly_rank=weekly_order.index(weekly[pid]) + 1,
                               lead_gap=order[0] - points, relative=points - cumulative.get(own, points))
            people[pid] = profile
        examples.append(Example(view.week, game, pids, stamp(cutoff) if cutoff else None, lock, source_ids(view),
                                common, people, other={
                                    "odds": price.get("odds_snapshot_ids", []) if price else [],
                                    "cover": market, "remaining": remaining,
                                    "history_sources": settled_weeks or [],
                                }))
    return examples


def history_at(store, views, pids, training=()):
    records = History()
    indexed = {ex.game.key: ex for ex in training}
    for view in views:
        for game in sorted(view.games, key=lambda game: (game.closes is None, game.closes, game.key)):
            source = indexed.get(game.key)
            public = source.public if source else None
            if source and source.game.favorite != game.favorite and public is not None:
                public = 1 - public
            price = {"probabilities": source.other["cover"]} if source and source.other["cover"] else None
            if price and source.game.favorite != game.favorite:
                a, b, push = price["probabilities"]
                price["probabilities"] = (b, a, push)
            records.add(game, pids, public, (game.nfl or {}).get("home"), price, decay=0.965)
    return records


def archived_views(store, before_week, as_of=None, *, retrospective=False):
    for week in range(1, before_week):
        if not store.latest("group", week, as_of=as_of, available_by=as_of):
            continue
        view = make_week(store, week, as_of, available_by=as_of)
        # Partial current periods can supply selection targets as soon as picks are revealed.
        if not any(code in CONFLICTS - ({"line", "distribution", "timestamp"} if retrospective else set())
                   for code, _ in view.issues):
            yield view


def dataset(store, through, mode, *, as_of=None, with_market=True):
    """Replay at lock minus 1s, or explicitly use archived features at week granularity."""
    retrospective = mode != "strict"
    closing = mode == "closing"
    if not retrospective and as_of is None:
        as_of = utc()
    market_cache = {}

    def market_for(view):
        sid = view.schedule["id"]
        if sid not in market_cache:
            market_cache[sid] = fit_from_store(store, view.schedule, store.league.season)
        return market_cache[sid]

    prior = []
    examples = []
    expected = 0
    for final in archived_views(store, through + 1, as_of, retrospective=retrospective):
        pids = tuple(sorted(final.people))
        opponents = tuple(pid for pid in pids if pid != store.league.my_pick_set)
        expected += sum(visible_result(g, opponents) is not None for g in final.games)
        final_locks = deadlines(store, final)
        retrospective_history = history_at(store, prior, pids, examples) if retrospective else None
        for actual in final.games:
            target = visible_result(actual, opponents)
            if target is None:
                continue
            lock = final_locks.get(actual.key)
            before = utc(lock) - timedelta(seconds=1) if lock else None
            strict_view, pregame, price = None, None, None
            if before and store.latest("group", final.week, as_of=before, available_by=before):
                trial = make_week(store, final.week, before, available_by=before)
                available = next((g for g in trial.games if g.key == actual.key and g.status == "upcoming"), None)
                if (available and deadlines(store, trial).get(actual.key) == lock
                        and not any(code in CONFLICTS for code, _ in trial.issues)
                        and final.group["observed_at"] and final.group["observed_at"] >= lock):
                    strict_view, pregame = trial, available
                    quotes = current_quotes(store, before, available_by=before).get(actual.key, []) if with_market else []
                    if quotes:
                        try:
                            price = at_yahoo(market_for(trial), pregame, quotes)
                        except DataError:
                            pass
            if not retrospective and strict_view is None:
                continue
            if retrospective:
                view, game = final, actual
                records = retrospective_history
                history = prior
                if price and pregame.favorite != actual.favorite:
                    price = None
                if price and pregame.spread != actual.spread:
                    price = None
                if closing and price is None and (quote := indicative_quote(game.nfl)) is not None:
                    try:
                        price = at_yahoo(market_for(view), game, [(quote, view.schedule["id"])])
                    except DataError:
                        pass
            else:
                view, game = strict_view, pregame
                history = list(archived_views(store, final.week, before))
                records = history_at(store, history, pids, examples)
            ex = examples_for_view(store, view, pids, records, {game.key: price},
                                   None if retrospective else before, [game], final_locks,
                                   retrospective=retrospective, settled_weeks=[source_ids(v) for v in history])[0]
            ex.outcome = {pid: None if picked is None else int(picked == game.favorite)
                          for pid, picked in target.items()}
            ex.label_at = max(final.group["observed_at"], final.group["acquired_at"]) if final.group["observed_at"] else None
            # Earliest eligible capture of the same revealed labels can precede the latest final capture.
            if not retrospective:
                for snap in store.query("""
                    SELECT s.id, s.acquired_at, s.observed_at FROM snapshots s JOIN group_games g
                    ON s.id=g.snapshot_id WHERE s.kind='group' AND s.season=? AND s.league_id=?
                    AND g.game_key=? AND g.visibility='revealed' AND s.observed_at>=? AND s.acquired_at<=?
                    ORDER BY max(s.acquired_at, s.observed_at), s.id
                """, (*store.identity, game.key, lock, stamp(as_of))):
                    rows = store.query("SELECT pid, team, cell_state FROM picks WHERE snapshot_id=? AND game_key=?",
                                       (snap["id"], game.key))
                    if {r["pid"]: r["team"] for r in rows if r["pid"] in opponents and r["cell_state"] != "mask"} == target:
                        # Use availability of the actual training label, not grade availability.
                        ex.label_at = max(snap["observed_at"], snap["acquired_at"])
                        ex.other["label_source"] = snap["id"]
                        break
            examples.append(ex)
        prior.append(final)
    return examples, expected
