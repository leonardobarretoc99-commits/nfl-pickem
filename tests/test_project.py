from dataclasses import replace
from datetime import datetime, timezone
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from pickem.decision import decide
from pickem.domain import DataError, League, game_key, grade, team, utc
from pickem.evaluate import field_count_pmf, settled_runs
from pickem.opponents import train
from pickem.probability import MarginModel, Quote
from pickem.providers import parse_odds, schedule_rows
from pickem.simulate import lookup, optimize, paired, rank_prob, simulate, tie_range
from pickem.state import audit_inventory, make_week
from pickem.store import Store
from pickem.yahoo import BASE, parse

LEAGUE = League(2024, 501, "Test Pool", 1, 3, 18, (6, 4, 2, 1), 5, (2200, 1100), (6500, 3000))


def group(marked=True, cycle=1):
    f1 = " class='yspNflPickWin'" if marked else ""
    p1, p2 = (" class='correct'", " class='incorrect'") if marked else ("", "")
    return f"""<link rel='canonical' href='{BASE}/pickem/501/grouppicks'>
    <ul><li class='selected'><a href='/pickem/501/grouppicks?week={cycle}'>{cycle}</a></li></ul>
    <div id='ysf-group-picks'><table class='yspNflPickGroupPickTable'>
    <tr><td>Favored</td><td{f1}>KC</td><td>Buf</td><td>Phi</td><td></td></tr>
    <tr><td>Spread</td><td>3.5</td><td>3.0</td><td>2.5</td><td></td></tr>
    <tr><td>Underdog</td><td>Bal</td><td>NYJ</td><td>GB</td><td></td></tr>
    <tr><th colspan='4'>Team Name</th><th id='sum-header'>Points</th></tr>
    <tr><td><a href='/pickem/501/1'>Entry A</a></td><td{p1}>KC</td><td>NYJ</td><td>Phi</td><td class='sum'>{int(marked)}</td></tr>
    <tr><td><a href='/pickem/501/2'>Entry B</a></td><td{p2}>Bal</td><td>Buf</td><td>--</td><td class='sum'>0</td></tr>
    <tr><td><a href='/pickem/501/3'>Entry C</a></td><td></td><td></td><td></td><td class='sum'>0</td></tr>
    </table></div>""".encode()


def performance(points=1, week=1):
    headers = [f"Wk {i}" for i in range(1, 19)] + [f"P{i}" for i in range(1, 5)]
    labels = "".join(f"<th>{w}</th>" for w in headers)
    data = ""
    for pid in range(1, 4):
        total = points if pid == 1 else 0
        fields = "".join(
            f"<td class='{'weekly-winner' if pid == 1 and w == week else ''}'>{total if w == week else 0}</td>"
            for w in range(1, 23)
        )
        data += f"<tr><td>{pid}</td><td><a href='/pickem/501/{pid}'>Entry {pid}</a></td>{fields}<td>{total}</td></tr>"
    return f"""<link rel='canonical' href='{BASE}/pickem/501/weeklyperformance'>
    <table><tr><th>Rank</th><th>Pick Set Name</th>{labels}<th>Total Pts</th></tr>{data}</table>""".encode()


def distribution(population="s"):
    return f"""<link rel='canonical' href='{BASE}/pickem/pickdistribution?type={population}&amp;week=19'>
    <div class='ysf-matchup-dist'><div class='hd'><h4>Saturday, Jan 11, 8:00 pm EST</h4></div>
    <dl class='favorite'><dd class='team'>@ Washington (-3 pts)</dd><dd class='percent'>75%</dd></dl>
    <dl class='underdog'><dd class='team'>Arizona (3 pts)</dd><dd class='percent'>25%</dd></dl>
    <table><thead><tr><th>WSH</th><th></th><th>ARI</th></tr></thead></table>
    </div>""".encode()


class ParserTests(unittest.TestCase):
    def test_group_scores_and_order(self):
        page = parse(group(), LEAGUE)
        self.assertEqual((page.kind, page.week), ("group", 1))
        self.assertEqual(len(page.picks), 9)
        self.assertEqual([r[2:] for r in page.people], [(1, 1), (2, 0), (3, 0)])
        self.assertEqual([g[-2:] for g in page.games], [("KC", "revealed"), (None, "revealed"), (None, "masked")])
        states = {(p[0], p[2], p[3], p[4]) for p in page.picks}
        self.assertIn((2, None, "mask", None), states)
        self.assertIn((3, None, "blank", None), states)

    def test_parser_rejects_bad_scores(self):
        with self.assertRaisesRegex(DataError, "scores"):
            parse(group().replace(b"sum'>1", b"sum'>2"), LEAGUE)

    def test_group_and_provider_reject_duplicate_records(self):
        with self.assertRaisesRegex(DataError, "Duplicate pick-set"):
            parse(group().replace(b"/501/3", b"/501/2"), LEAGUE)

    def test_personal_page_with_group_class_is_skipped(self):
        personal = b"<link rel='canonical' href='/pickem/501/1/picks?week=1'><table class='yspNflPickGroupPickTable'></table>"
        self.assertIsNone(parse(personal, LEAGUE))

    def test_playoff_performance_and_totals(self):
        page = parse(performance(3, 19), LEAGUE)
        self.assertIn((1, 19, 3, True), page.period_points)
        self.assertEqual(LEAGUE.payout(19), (0, 0))
        self.assertEqual(LEAGUE.payout(18), (2200, 1100))
        with self.assertRaisesRegex(DataError, "cumulative points"):
            parse(performance(3, 19).replace(b"</td><td>3</td></tr>", b"</td><td>1</td></tr>"), LEAGUE)

    def test_spread_only_and_playoff_calendar_year(self):
        self.assertEqual(parse(distribution(), LEAGUE).games[0][0], "2024_19_ARI_WAS")
        self.assertTrue(parse(distribution(), LEAGUE).games[0][-2].startswith("2025-01-12T01:00"))
        with self.assertRaisesRegex(DataError, "Spread Only"):
            parse(distribution("sc"), LEAGUE)

    def test_source_week_conflict(self):
        raw = group().replace(b"501/grouppicks'>", b"501/grouppicks?week=2'>")
        with self.assertRaisesRegex(DataError, "exactly one"):
            parse(raw, LEAGUE)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.s = Store(Path(self.temp.name) / "pool.sqlite", LEAGUE)

    def tearDown(self):
        self.s.db.close()
        self.temp.cleanup()

    def add(self, raw, at=None):
        return self.s.add_yahoo(parse(raw, LEAGUE), raw, "source.html", at)

    def test_snapshot_dedup_and_cutoff(self):
        first, inserted = self.add(group())
        self.assertTrue(inserted)
        self.assertEqual(self.add(group()), (first, False))
        self.assertIsNone(self.s.latest("group", 1, as_of="2024-09-08T15:01Z"))
        a = self.add(group(), "2024-09-08T15:00Z")[0]
        b = self.add(group(), "2024-09-08T16:00Z")[0]
        self.assertNotEqual(a, b)
        self.assertEqual(self.s.latest("group", 1, as_of="2024-09-08T15:01Z")["id"], a)
        self.assertEqual(len(list((self.s.path.parent / "raw").glob("*.html"))), 1)

    def test_push_hidden_missing_and_future_scores(self):
        self.add(group())
        self.add(performance())
        games = (
            ("2024_01_BAL_KC", "nflA", "REG", "2024-09-06T00:00:00Z", "KC", "BAL", 28, 21, 3, 47, -110, -110, False),
            ("2024_01_BUF_NYJ", "nflB", "REG", "2024-09-07T00:00:00Z", "NYJ", "BUF", 21, 24, -3, 43, -110, -110, False),
            ("2024_01_GB_PHI", "nflC", "REG", "2024-09-09T00:00:00Z", "PHI", "GB", None, None, 2.5, 46, -110, -110, False),
        )
        self.s.add_provider("schedule", games, b"test", "nfl", None, "2024-09-08T00:00Z")
        view = make_week(self.s, 1, clock="2024-09-08T22:00Z")
        self.assertEqual([g.status for g in view.games], ["graded", "push", "upcoming"])
        self.assertEqual(view.games[1].pick_state(3, 1), "missing")
        self.assertEqual(view.games[2].pick_state(2, 1), "hidden")
        self.assertEqual(view.games[2].pick_state(3, 1), "unknown")
        self.assertEqual(view.games[2].pick_state(1, 1), "submitted")
        self.assertEqual(audit_inventory(self.s)[1][1]["status"], "future")

    def test_point_in_time_run_and_later_settlement(self):
        decision_time = "2024-09-08T22:00Z"
        schedules = [
            ("2024_01_BAL_KC", "nflA", "REG", "2024-09-06T00:00Z", "KC", "BAL", 28, 21, 3, 47, -110, -110, False),
            ("2024_01_BUF_NYJ", "nflB", "REG", "2024-09-07T00:00Z", "NYJ", "BUF", 21, 24, -3, 43, -110, -110, False),
            ("2024_01_GB_PHI", "nflC", "REG", "2024-09-09T00:00Z", "PHI", "GB", None, None, 2.5, 46, -110, -110, False),
        ]
        for year in range(2010, 2024):
            for week in range(1, 10):
                key = game_key(year, week, "NYJ", "MIA")
                schedules.append((key, key, "REG", None, "NYJ", "MIA", 17 + week, 20, 3,
                                  37 + week, -110, -110, False))
        for week in range(2, 19):
            key = game_key(2024, week, "NYJ", "MIA")
            schedules.append((key, key, "REG", None, "NYJ", "MIA", None, None, None,
                              None, None, None, False))
        self.s.add_provider("schedule", schedules, b"synthetic schedule", "synthetic", None,
                            "2024-09-08T20:15Z")
        self.add(group(), "2024-09-08T21:00Z")
        self.add(performance(), "2024-09-08T21:00Z")
        quote = ("2024_01_GB_PHI", "fixture", "fake book", "spreads", 2.5, 1.75, 2.15,
                 "2024-09-08T20:45Z", "2024-09-09T00:00Z")
        self.s.add_provider("odds", [quote], b"synthetic odds", "synthetic", None, "2024-09-08T21:40Z")
        report, games = decide(self.s, 1, objective="accuracy", n=1000, as_of=decision_time)
        self.assertEqual(report["mode"], "replay")
        self.assertEqual(games["2024_01_GB_PHI"]["chosen"], "PHI")
        self.assertEqual(games["2024_01_GB_PHI"]["method"], "exact Yahoo line")
        self.assertEqual(report["game_state_counts"], {"graded": 1, "push": 1, "upcoming": 1})
        self.s.save_run(1, decision_time, "accuracy", report, games)
        self.assertEqual(settled_runs(self.s), [])
        self.s.save_run(1, decision_time, "accuracy", {**report, "mode": "live"}, games)
        final = (group().replace(b"<td>Phi</td><td></td>", b"<td class='yspNflPickWin'>Phi</td><td></td>")
                 .replace(b"<td>Phi</td><td class='sum'>1", b"<td class='correct'>Phi</td><td class='sum'>2")
                 .replace(b"<td>--</td>", b"<td class='incorrect'>GB</td>"))
        self.add(final, "2024-09-09T03:00Z")
        self.add(performance(points=2), "2024-09-09T03:00Z")
        scored = settled_runs(self.s)
        self.assertEqual(len(scored), 1)
        self.assertEqual(scored[0]["official_weekly_payout"], 2200)
        self.assertEqual(scored[0]["alternative_policies"]["selected slate"]["points"], 2)
        self.assertEqual(make_week(self.s, 1, as_of=decision_time).status, "active")

    def test_failed_provider_batch_rolls_back(self):
        game = ("2024_01_BAL_KC", "id", "REG", None, "KC", "BAL", None, None, 3, 47, -110, -110, False)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
            self.s.add_provider("schedule", [game, game], b"test", "nfl", None, None)
        self.assertIsNone(self.s.latest("schedule"))
        self.assertEqual(self.s.query("SELECT COUNT(*) FROM games")[0][0], 0)


class MarketTests(unittest.TestCase):
    def test_grade_includes_integer_push_and_off(self):
        self.assertEqual(grade("BUF", "KC", 13, 10, 3), "PUSH")
        self.assertEqual(grade("BUF", "KC", 13, 10, 3.5), "KC")
        self.assertEqual(grade("BUF", "KC", 13, 10, None), "BUF")
        self.assertEqual(team("LA"), "LAR")
        self.assertEqual(team("New England Patriots"), "NE")

    def test_devig_and_key_number_translation(self):
        model = MarginModel(np.tile([3, 3, -7, -3, 14, 21, -14, 7, 2, 4], 100), np.full(1000, 3))
        quote = Quote(3, 1.8, 2.10, "test", "spreads")
        at = model.probabilities(quote, 3)
        below, above = (model.probabilities(quote, target) for target in (2.5, 3.5))
        self.assertAlmostEqual(at[0] / (1 - at[2]), quote.conditional_home)
        self.assertAlmostEqual(below[0] - above[0], at[2])
        self.assertAlmostEqual(at.sum(), 1)
        self.assertEqual(above[2], 0)
        self.assertGreater(at[2], 0.10)

    def test_nflverse_normalizes_playoff_round_not_week_number(self):
        headers = ("game_id,season,game_type,week,gameday,gametime,away_team,home_team,away_score,"
                   "home_score,result,total,spread_line,total_line,home_spread_odds,away_spread_odds,location\n")
        first = "game,2024,WC,17,2025-01-11,20:00,WSH,LA,21,24,3,45,3,45.5,-110,-110,Home\n"
        row = schedule_rows((headers + first).encode(), LEAGUE)[0]
        self.assertEqual(row[0], "2024_19_LAR_WAS")
        self.assertTrue(row[3].startswith("2025-01-12T01:00"))
        with self.assertRaisesRegex(DataError, "Duplicate"):
            schedule_rows((headers + first + first).encode(), LEAGUE)

    def test_odds_pairs_and_excludes_in_game(self):
        at = utc("2024-09-08T17:00Z")
        game = {"game_key": game_key(2024, 1, "KC", "BAL"), "home": "KC", "away": "BAL",
                "kickoff": "2024-09-08T18:00Z"}
        event = {"id": "g", "commence_time": game["kickoff"], "home_team": "Kansas City Chiefs",
                 "away_team": "Baltimore Ravens", "bookmakers": [{"key": "book", "markets": [
                     {"key": "alternate_spreads", "last_update": "2024-09-08T16:45Z", "outcomes": [
                         {"name": "Kansas City Chiefs", "point": -3.5, "price": 1.92},
                         {"name": "Baltimore Ravens", "point": 3.5, "price": 1.96},
                         {"name": "Kansas City Chiefs", "point": -2.5, "price": 1.80}]}]}]}
        raw = json.dumps([event]).encode()
        rows, warnings = parse_odds(raw, [game], at)
        self.assertEqual((len(rows), len(warnings), rows[0][4]), (1, 0, 3.5))
        self.assertEqual(parse_odds(raw, [game], utc(game["kickoff"])), ([], []))


class SimulationTests(unittest.TestCase):
    def test_fractional_rank_and_season_secondary(self):
        points = np.array([[10, 10, 10], [10, 13, 8]])
        low, high = tie_range(points, 0)
        np.testing.assert_equal(rank_prob(low, high, 1), [1/3, 0])
        np.testing.assert_equal(rank_prob(low, high, 2), [1/3, 1])
        adjusted = tie_range(points, 0, np.array([[5, 7, 2], [5, 5, 5]]))
        np.testing.assert_equal(adjusted[0], [2, 2])
        both = lookup(points, 0, 2)
        self.assertEqual(both[0].shape, (2, 3))

    def test_outcome_is_shared_and_current_score_added_once(self):
        l = replace(LEAGUE, participants=2)
        group = SimpleNamespace(week=12, people={1: {"points": 2}, 2: {"points": 2}}, before={1: 87, 2: 87})
        game = SimpleNamespace(key="g", status="locked", favorite="KC", underdog="BAL",
                               cells={1: {"team": "KC"}, 2: {"team": "KC"}}, national_fav=0.60)
        dp = {"g": {"probabilities": [0.51, 0.43, 0.06], "favorite_cover_range": [0.49, 0.53]}}
        scen = simulate(l, group, [game], dp, train([1, 2], []), [], 1400, 99)
        flat = scen.summarize(scen.hits(0))
        self.assertEqual(flat["season_first"], 0.5)
        self.assertEqual(flat["weekly_second"], 0.5)
        self.assertGreater(flat["accuracy"], 2.42)
        self.assertLess(flat["accuracy"], 2.60)
        back = replace(l, final=(0, 0))
        playoff = SimpleNamespace(week=22, people=group.people, before=group.before)
        self.assertEqual(simulate(back, playoff, [game], dp, train([1, 2], []), [], 1000, 99)
                         .summarize(scen.hits(0)[:1000])["total_ev"], 0)

    def test_shared_opponent_effect_increases_count_variance_at_fixed_mean(self):
        expected = np.array([0.62, 0.67, 0.80] * 12)
        independent = field_count_pmf(expected, 0)
        dependent = field_count_pmf(expected, 0.45)
        x = np.arange(len(expected) + 1)
        self.assertAlmostEqual(dependent.sum(), 1)
        self.assertAlmostEqual(x @ dependent, expected.sum(), places=4)
        self.assertGreater(((x - expected.sum()) ** 2) @ dependent,
                           ((x - expected.sum()) ** 2) @ independent)

    def test_exhaustive_joint_optimization_and_paired_error(self):
        class Tiny:
            outcomes = np.empty((5, 2))
            def hits(self, mask):
                return mask
            def values(self, mask, objective):
                return np.array([[1, 0, 2, 1, 0], [2, 2, 2, 2, 2],
                                 [1, 1, 1, 1, 1], [3, 0, 2, 1, 1]][mask])
        self.assertEqual(optimize(Tiny(), "weekly", [0, 3]), (1, "exhaustive", 4))
        self.assertEqual(paired(np.array([4, 3]), np.array([3, 2]))["mc_95"], [1.0, 1.0])


if __name__ == "__main__":
    unittest.main()
