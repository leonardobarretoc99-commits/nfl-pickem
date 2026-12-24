from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import math
import tomllib


class DataError(ValueError):
    """Data could not be identified or reconciled."""


@dataclass(frozen=True)
class League:
    season: int
    id: int
    name: str
    my_pick_set: int
    participants: int
    regular_weeks: int
    playoff_games: tuple[int, ...]
    lock_minutes: int
    weekly: tuple[float, ...]
    final: tuple[float, ...]

    @property
    def periods(self):
        return self.regular_weeks + len(self.playoff_games)

    def payout(self, week):
        return self.weekly if 1 <= week <= self.regular_weeks else (0, 0)

    def check_week(self, week):
        if not 1 <= week <= self.periods:
            raise DataError(f"Week {week} is outside 1–{self.periods}")
        return week


def load_league(path):
    with Path(path).open("rb") as source:
        settings = tomllib.load(source)
    info = settings["league"]
    info["playoff_games"] = tuple(info["playoff_games"])
    league = League(**info, weekly=tuple(settings["payouts"]["weekly"]),
                    final=tuple(settings["payouts"]["season"]))
    for prizes in (league.weekly, league.final):
        if (not 2 <= len(prizes) <= league.participants or any(type(x) not in (float, int) or
                not math.isfinite(x) or x < 0 for x in prizes) or sorted(prizes, reverse=True) != list(prizes)):
            raise DataError("Configure nonnegative payouts in descending order, padded to at least two places")
    if (league.participants < 2 or league.regular_weeks < 1 or league.lock_minutes < 0
            or any(count < 1 for count in league.playoff_games)):
        raise DataError("Invalid league settings")
    return league


def utc(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.utcoffset() is None:
        raise DataError("Timestamps require an explicit UTC offset or Z")
    return value.astimezone(timezone.utc)


def stamp(value=None):
    return utc(value).isoformat(timespec="microseconds")


TEAM_NAMES = {
    "ARI": "Arizona Cardinals", "ATL": "Atlanta Falcons", "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills", "CAR": "Carolina Panthers", "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals", "CLE": "Cleveland Browns", "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos", "DET": "Detroit Lions", "GB": "Green Bay Packers",
    "HOU": "Houston Texans", "IND": "Indianapolis Colts", "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs", "LAC": "Los Angeles Chargers", "LAR": "Los Angeles Rams",
    "LV": "Las Vegas Raiders", "MIA": "Miami Dolphins", "MIN": "Minnesota Vikings",
    "NE": "New England Patriots", "NO": "New Orleans Saints", "NYG": "New York Giants",
    "NYJ": "New York Jets", "PHI": "Philadelphia Eagles", "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks", "SF": "San Francisco 49ers", "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans", "WAS": "Washington Commanders",
}
ALIASES = {
    **{name.upper(): code for code, name in TEAM_NAMES.items()},
    "LA": "LAR", "STL": "LAR", "SD": "LAC", "SDG": "LAC", "OAK": "LV", "LVR": "LV",
    "JAC": "JAX", "WSH": "WAS", "GNB": "GB", "KAN": "KC", "KCC": "KC", "NOR": "NO",
    "NWE": "NE", "NEP": "NE", "NOS": "NO", "SFO": "SF", "TAM": "TB", "TBB": "TB",
    "GBP": "GB", "WFT": "WAS", "WASHINGTON FOOTBALL TEAM": "WAS",
    "WASHINGTON REDSKINS": "WAS", "SAN DIEGO CHARGERS": "LAC",
    "ST. LOUIS RAMS": "LAR", "OAKLAND RAIDERS": "LV",
}


def team(value):
    code = " ".join(value.upper().split())
    code = ALIASES.get(code, code)
    if code not in TEAM_NAMES:
        raise DataError(f"Unknown NFL team {value!r}")
    return code


def game_key(season, week, first, second):
    if first == second:
        raise DataError(f"Both sides of a game identify {first}")
    a, b = sorted((first, second))
    return f"{season}_{week:02}_{a}_{b}"


def grade(home, away, home_score, away_score, home_threshold):
    """Positive threshold means home lays points. None means Yahoo's 'Off'."""
    edge = home_score - away_score - (home_threshold or 0)
    return home if edge > 0 else away if edge < 0 else "PUSH"
