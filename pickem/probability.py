"""Translate prices at a market threshold into probabilities at Yahoo's threshold."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

import numpy as np

from .domain import DataError, stamp, utc
from .providers import decimal_price


@dataclass(frozen=True)
class Quote:
    threshold: float
    home_price: float
    away_price: float
    book: str
    market: str

    @property
    def conditional_home(self):
        h, a = 1 / self.home_price, 1 / self.away_price
        return h / (h + a)

    @property
    def overround(self):
        return 1 / self.home_price + 1 / self.away_price - 1


class MarginModel:
    """Historical integer margins conditioned on the market line, with light tail smoothing."""
    grid = np.arange(-100, 101)
    sigma = 13.7

    def __init__(self, margins, lines):
        self.margins = np.asarray(margins, dtype=int)
        self.lines = np.asarray(lines, dtype=float)
        if len(self.margins) < 100 or len(self.margins) != len(self.lines):
            raise DataError("Need at least 100 completed NFL games with spread lines to fit integer margins")
        if np.any(np.abs(self.margins) > self.grid[-1]) or not np.all(np.isfinite(self.lines)):
            raise DataError("Historical margins or lines exceed the model's supported range")
        self.indices = self.margins - self.grid[0]
        self.cache = {}

    def base(self, line, bandwidth=2.5, plain=False):
        key = (line, bandwidth, plain)
        if key not in self.cache:
            normal = np.exp(-0.5 * ((self.grid - line) / self.sigma) ** 2)
            normal /= normal.sum()
            if plain:
                self.cache[key] = normal
            else:
                weights = np.exp(-0.5 * ((self.lines - line) / bandwidth) ** 2)
                histogram = np.bincount(self.indices, weights=weights, minlength=len(self.grid))
                self.cache[key] = (histogram + 25 * normal) / (histogram.sum() + 25)
        return self.cache[key]

    def probabilities(self, quote, yahoo_threshold, bandwidth=2.5, plain=False):
        mass = self.base(quote.threshold, bandwidth, plain)
        above, below = self.grid > quote.threshold, self.grid < quote.threshold
        at_market = mass[~(above | below)].sum()
        conditional_up = quote.conditional_home
        adjusted = mass.copy()
        adjusted[above] *= (1 - at_market) * conditional_up / mass[above].sum()
        adjusted[below] *= (1 - at_market) * (1 - conditional_up) / mass[below].sum()
        return np.array([adjusted[self.grid > yahoo_threshold].sum(),
                         adjusted[self.grid < yahoo_threshold].sum(),
                         adjusted[self.grid == yahoo_threshold].sum()])


def fit_from_store(store, snapshot, before_season):
    rows = store.query("""
        SELECT s.home_score - s.away_score AS margin, s.home_threshold AS line
        FROM schedule s JOIN games g USING(game_key)
        WHERE s.snapshot_id=? AND g.season<? AND s.home_score IS NOT NULL AND s.home_threshold IS NOT NULL
          AND g.season>=2010 AND s.game_type IN ('REG','WC','DIV','CON','SB')
    """, (snapshot["id"], before_season))
    return MarginModel([r["margin"] for r in rows], [r["line"] for r in rows])


def current_quotes(store, at, hours=18, *, available_by=None):
    """Keep a recent main quote per book, plus recent alternate thresholds."""
    rows = store.query("""
        SELECT o.*, s.observed_at, s.id AS source_id
        FROM odds o JOIN snapshots s ON s.id=o.snapshot_id
        WHERE s.season=? AND s.league_id=? AND s.observed_at<=? AND s.observed_at>=?
            AND (? IS NULL OR s.acquired_at<=?)
        ORDER BY s.observed_at DESC, s.id DESC
    """, (*store.identity, stamp(at), stamp(at - timedelta(hours=hours)),
          stamp(available_by) if available_by is not None else None,
          stamp(available_by) if available_by is not None else None))
    quotes = defaultdict(list)
    seen = set()
    for row in rows:
        timestamp = utc(row["quote_at"] or row["observed_at"])
        if timestamp < at - timedelta(hours=hours) or timestamp > at or timestamp >= utc(row["kickoff"]):
            continue
        key = (row["game_key"], row["book"], row["market"])
        if row["market"] != "spreads":
            key += (row["home_threshold"],)
        if key in seen:
            continue
        seen.add(key)
        quotes[row["game_key"]].append((Quote(row["home_threshold"], row["home_price"],
                                            row["away_price"], row["book"], row["market"]), row["source_id"]))
    return quotes


def indicative_quote(nfl):
    if not nfl or nfl["home_threshold"] is None:
        return None
    h = decimal_price(nfl["home_ats_price"])
    a = decimal_price(nfl["away_ats_price"])
    if h is None or a is None:
        return None
    return Quote(nfl["home_threshold"], h, a, "nflverse (untimed prices)", "spreads")


def at_yahoo(model, game, observations, preview=False):
    if game.nfl is None:
        raise DataError(f"Missing validated home/away mapping for {game.key}")
    yahoo = game.home_threshold or 0.0
    quotes = [quote for quote, _ in observations]
    main = [quote for quote in quotes if quote.market == "spreads"]
    source = "The Odds API"
    if not quotes and preview:
        quote = indicative_quote(game.nfl)
        if quote:
            main = quotes = [quote]
            source = "nflverse (indicative, untimed prices)"
    if not quotes:
        raise DataError(f"No paired pregame sportsbook prices for {game.key}")
    exact = [quote for quote in quotes if quote.threshold == yahoo]
    preferred = exact or main
    if not preferred:
        preferred = [min(quotes, key=lambda quote: abs(quote.threshold - yahoo))]
    # A bookmaker counts once even when it publishes the same line in multiple markets.
    preferred_by_book = {}
    for quote in preferred:
        if quote.book not in preferred_by_book or quote.market == "spreads":
            preferred_by_book[quote.book] = quote
    preferred = list(preferred_by_book.values())
    translated = [model.probabilities(q, yahoo) for q in preferred]
    best = np.mean(translated, axis=0)
    alternatives = [*translated,
                    *(model.probabilities(q, yahoo, bandwidth=b) for q in preferred for b in (1.5, 3.5))]
    if game.favorite == game.nfl["away"]:
        best = best[[1, 0, 2]]
        alternatives = [q[[1, 0, 2]] for q in alternatives]
    return {
        "probabilities": best.tolist(),
        "spread": game.spread,
        "market_home_threshold": float(np.median([q.threshold for q in main or preferred])),
        "home": game.nfl["home"],
        "source": source,
        "method": "exact Yahoo line" if exact else "discrete margin translation",
        "books": len(preferred),
        "overround_range": [min(q.overround for q in preferred), max(q.overround for q in preferred)],
        "favorite_cover_range": [min(float(p[0]) for p in alternatives),
                                 max(float(p[0]) for p in alternatives)],
        "underdog_cover_range": [min(float(p[1]) for p in alternatives),
                                max(float(p[1]) for p in alternatives)],
        "odds_snapshot_ids": sorted({sid for _, sid in observations}),
    }
