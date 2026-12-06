"""Cross-source reconciliation and a point-in-time view of the contest."""
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from .domain import DataError, grade, stamp, utc


@dataclass
class Match:
    key: str
    favorite: str
    underdog: str
    spread: float | None
    visibility: str
    status: str
    yahoo_winner: str | None
    resolved_winner: str | None
    kickoff: str | None
    closes: str | None
    national_fav: float | None
    nfl: dict | None
    cells: dict

    @property
    def home_threshold(self):
        if not self.nfl or self.spread is None:
            return None
        return self.spread if self.nfl["home"] == self.favorite else -self.spread

    def pick_state(self, pid, own_id):
        cell = self.cells[pid]
        if cell["team"]:
            return "submitted"
        if self.visibility == "revealed" or self.status in ("graded", "push"):
            return "missing"
        if self.visibility == "masked" and pid == own_id:
            return "unsubmitted"
        if cell["cell_state"] == "mask":
            return "hidden"
        return "unknown"


@dataclass
class WeekView:
    week: int
    group: dict
    distribution: dict | None
    performance: dict | None
    schedule: dict | None
    people: dict
    before: dict
    cumulative: dict
    games: list[Match]
    issues: list
    status: str


def rows_by_key(store, table, snapshot):
    if snapshot is None:
        return {}
    tables = {"schedule", "group_games", "distribution"}
    if table not in tables:
        raise ValueError("Unsupported matchup lookup")
    return {row["game_key"]: dict(row) for row in store.query(
        f"SELECT * FROM {table} WHERE snapshot_id=?", (snapshot["id"],))}


def standings(store, snapshot):
    if snapshot is None:
        return {}
    return {row["pid"]: dict(row) for row in store.query(
        "SELECT * FROM standings WHERE snapshot_id=? ORDER BY yahoo_rank", (snapshot["id"],))}


def points_before(store, performance, week):
    if performance is None:
        return {}
    return {row["pid"]: row["total"] for row in store.query("""
        SELECT pid, coalesce(sum(CASE WHEN week<? THEN points END),0) AS total
        FROM period_points WHERE snapshot_id=? GROUP BY pid
    """, (week, performance["id"]))}


def result_state(row, nfl, at, closes):
    if row["yahoo_winner"]:
        return "graded", row["yahoo_winner"]
    if nfl and nfl["home_score"] is not None:
        threshold = row["spread"]
        if threshold is not None and row["favorite"] == nfl["away"]:
            threshold = -threshold
        winner = grade(nfl["home"], nfl["away"], nfl["home_score"], nfl["away_score"], threshold)
        if winner == "PUSH" and row["visibility"] == "revealed":
            return "push", winner
        return "awaiting_yahoo", None
    if row["visibility"] == "revealed":
        return "locked", None
    if closes and utc(closes) <= at:
        return "awaiting_reveal", None
    if row["visibility"] == "masked" or closes:
        return "upcoming", None
    return "unknown", None


def make_week(store, week, as_of=None, *, clock=None, available_by=None):
    at = utc(clock if clock is not None else as_of)
    group = store.latest("group", week, as_of=as_of, available_by=available_by)
    if group is None:
        raise DataError(f"No eligible Group Picks capture for week {week}")
    dist = store.latest("distribution", week, as_of=as_of, available_by=available_by)
    perf = store.latest("performance", as_of=as_of, available_by=available_by)
    schedule = store.latest("schedule", as_of=as_of, available_by=available_by)
    games = rows_by_key(store, "group_games", group)
    public = rows_by_key(store, "distribution", dist)
    nfl = rows_by_key(store, "schedule", schedule)
    people = standings(store, group)
    cumulative = standings(store, perf)
    before = points_before(store, perf, week)
    issues = []
    if perf is not None and set(people) != set(cumulative):
        issues.append(("roster", "Group Picks and Weekly Performance identify different rosters"))
    if dist is not None and set(games) != set(public):
        issues.append(("distribution", "Group Picks and Spread Only have different game sets"))
    group_picks = {key: {} for key in games}
    for row in store.query("SELECT * FROM picks WHERE snapshot_id=?", (group["id"],)):
        group_picks[row["game_key"]][row["pid"]] = dict(row)
    matches = []
    for key, row in sorted(games.items(), key=lambda pair: pair[1]["column_order"]):
        yahoo = public.get(key)
        result = nfl.get(key)
        if schedule is not None and result is None:
            issues.append(("join", f"No nflverse match for {key}"))
        kickoff = yahoo["kickoff"] if yahoo else None
        national = None
        if yahoo:
            y_spread = yahoo["favorite_line"]
            if row["favorite"] == yahoo["underdog"] and y_spread is not None:
                y_spread = -y_spread
            expected = -row["spread"] if row["spread"] is not None else None
            if expected != y_spread:
                issues.append(("line", f"Yahoo Group Picks and national distribution lines differ for {key}"))
            shares = {yahoo["favorite"]: yahoo["favorite_share"], yahoo["underdog"]: yahoo["dog_share"]}
            own, other = shares[row["favorite"]], shares[row["underdog"]]
            if own is not None and other is not None and (own + other) > 0:
                national = own / (own + other)
        if result:
            if kickoff and result["kickoff"] and abs(utc(kickoff) - utc(result["kickoff"])) > timedelta(minutes=15):
                issues.append(("join", f"Yahoo and nflverse kickoff conflict for {key}"))
            if yahoo and yahoo["home"] and yahoo["home"] != result["home"]:
                issues.append(("join", f"Yahoo and nflverse home team conflict for {key}"))
            kickoff = kickoff or result["kickoff"]
        closes = stamp(utc(kickoff) - timedelta(minutes=store.league.lock_minutes)) if kickoff else None
        status, winner = result_state(row, result, at, closes)
        if row["yahoo_winner"] and result and result["home_score"] is not None:
            threshold = row["spread"]
            if threshold is not None and result["away"] == row["favorite"]:
                threshold = -threshold
            from_scores = grade(result["home"], result["away"], result["home_score"],
                                result["away_score"], threshold)
            if from_scores != winner:
                issues.append(("grade", f"NFL scores at Yahoo's line imply {from_scores}, Yahoo shows {winner}: {key}"))
        if group["observed_at"] and closes and row["visibility"] == "revealed" and utc(group["observed_at"]) < utc(closes):
            issues.append(("timestamp", f"Opponent picks or grades appear before the recorded lock in {key}"))
        if status == "push":
            if any(p["mark"] for p in group_picks[key].values()):
                issues.append(("grade", f"Yahoo grades shown on a push in {key}"))
        matches.append(Match(key, row["favorite"], row["underdog"], row["spread"], row["visibility"],
                             status, row["yahoo_winner"], winner, kickoff, closes, national, result, group_picks[key]))

    if matches and all(g.status in ("push", "graded") for g in matches):
        status = "final"
    elif any(g.visibility == "revealed" for g in matches):
        status = "active"
    else:
        status = "upcoming" if all(g.status == "upcoming" for g in matches) else "unconfirmed"
    if perf:
        perf_rows = store.query("""
            SELECT pid, points, yahoo_winner_mark FROM period_points WHERE snapshot_id=? AND week=?
        """, (perf["id"], week))
        discrepancies = sum(p["pid"] in people and p["points"] != people[p["pid"]]["points"] for p in perf_rows)
        if discrepancies:
            code = "score" if status == "final" else "timing"
            issues.append((code, f"Group Picks and Weekly Performance differ for {discrepancies} pick sets in week {week}"))
        winners = [p["pid"] for p in perf_rows if p["yahoo_winner_mark"]]
        top_pid = min(people, key=lambda pid: people[pid]["yahoo_rank"])
        if status == "final" and winners and winners != [top_pid]:
            issues.append(("rank", f"Yahoo Group Picks and Weekly Performance disagree on week {week}'s winner"))
    return WeekView(week, dict(group), dict(dist) if dist else None, dict(perf) if perf else None,
                    dict(schedule) if schedule else None, people, before, cumulative, matches, issues, status)


def audit_inventory(store, through=None):
    league = store.league
    active = through or store.active_week()
    perf = store.latest("performance")
    result = []
    for week in range(1, league.periods + 1):
        group = store.latest("group", week)
        dist = store.latest("distribution", week)
        record = {"week": week, "group": group["id"] if group else None,
                  "distribution": dist["id"] if dist else None, "performance": perf["id"] if perf else None,
                  "status": "past_only_scores" if week < active and perf else
                            "future" if week > active else "unknown", "games": 0, "issues": []}
        if group:
            view = make_week(store, week)
            record.update(status=view.status, games=len(view.games), issues=view.issues, game_states=dict(
                Counter(game.status for game in view.games)))
        result.append(record)
    return active, result


def historical_views(store, exclusive_week, as_of=None, *, available_by=None):
    for week in range(1, exclusive_week):
        if not store.latest("group", week, as_of=as_of, available_by=available_by):
            continue
        view = make_week(store, week, as_of, available_by=available_by)
        if view.status == "final" and not any(code in ("join", "grade", "score", "rank", "roster", "timestamp")
                                             for code, _ in view.issues):
            yield view
