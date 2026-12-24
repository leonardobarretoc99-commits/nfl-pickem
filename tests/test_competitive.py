"""Analytically tractable synthetic slates and pre-v0.7 parity."""
from dataclasses import replace
from pathlib import Path
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from pickem import __version__, application, profiles, target, update
from pickem.cli import cli_parser
from pickem.decision import ObjectiveError, validate_week
from pickem.domain import DataError
from pickem.opponents import train
from pickem.policy_archive import APPLICATION, PRE_RELEASE, archived_policy
from pickem.simulate import PROBABILITIES, optimize, simulate
from pickem.state import Match
from pickem.target_report import feasibility
from test_project import LEAGUE


class CompetitiveTests(unittest.TestCase):
    def test_profile_objective_after_week_detection(self):
        weekly_only = replace(LEAGUE, final=(0, 0))
        unpaid = replace(weekly_only, weekly=(0, 0))
        for league, week, requested, expected in (
            (weekly_only, 19, "season-first", "season-first"),
            (unpaid, 19, "weekly-first", "weekly-first"),
            (unpaid, 1, "season-first", "season-first"),
            (weekly_only, 19, None, "accuracy"),
            (unpaid, 1, None, "accuracy"),
            (weekly_only, 1, None, "total"),
            (LEAGUE, 19, None, "total"),
            (weekly_only, 19, "weekly", None),
            (weekly_only, 19, "weekly-prize", None),
            (weekly_only, 19, "total", None),
            (weekly_only, 1, "season-prize", None),
            (weekly_only, 1, "season", None),
        ):
            with self.subTest(week=week, requested=requested, expected=expected):
                args = cli_parser().parse_args(["run"] + (["--objective", requested] if requested else []))
                profile = SimpleNamespace(league=league, settings=profiles.DEFAULTS)
                cfg = application.settings_for(profile, args, SimpleNamespace(week=0))
                with patch.object(update, "refresh_schedule"), patch.object(update, "detect_week", return_value=week), \
                     patch.object(update, "week_inputs", side_effect=StopIteration) as inputs:
                    if expected:
                        with self.assertRaises(StopIteration):
                            update.run_update(profile, cfg, None, imported=[])
                        self.assertEqual(cfg.objective, expected)
                    else:
                        with self.assertRaises(ObjectiveError) as error:
                            update.run_update(profile, cfg, None, imported=[])
                        inputs.assert_not_called()
                        problem, _ = application.failure_reason("decision", error.exception)
                        self.assertIn(requested, problem)
                        self.assertRegex(problem, "payout|prize")

    def test_pre_release_cohort_still_loads(self):
        self.assertEqual(archived_policy(PRE_RELEASE).implementation_version(), PRE_RELEASE)

    def test_version_matches_distribution(self):
        project = Path(__file__).resolve().parents[1] / "pyproject.toml"
        self.assertEqual(__version__, tomllib.loads(project.read_text())["project"]["version"])

    def setUp(self):
        self.league = replace(LEAGUE, weekly=(100, 0), final=(100, 0))
        self.field = train([1, 2, 3], [])
        self.field.submitted[:] = 1
        self.view = SimpleNamespace(week=1, before={1: 0, 2: 0, 3: 0},
                                    people={i: dict(points=0, name=f"Club {i}") for i in (1, 2, 3)})
        self.g = Match("A", "KC", "BAL", 3, "masked", "upcoming", None, None, None, "lock",
                       .65, None, {1: {"team": "KC"}, 2: {"team": None}, 3: {"team": None}})
        self.games = [self.g]
        self.markets = {k: dict(probabilities=[.6, .4, 0]) for k in "AB"}
        self.selections = {k: np.array([.5, 1, 0]) for k in "AB"}

    def draw(self, **kwargs):
        return simulate(self.league, self.view, self.games, self.markets, self.field, [], 12000, 11,
                        selections=self.selections, target=2, **kwargs)

    def test_one_game_strict_win_conflicts_with_full_field_ev(self):
        sc = self.draw()
        for method in ("exhaustive", "coordinate"):
            self.assertEqual(optimize(sc, "total", [0], search=method)[0], 0)
            self.assertEqual(optimize(sc, "beat", [0], search=method)[0], 1)
            self.assertEqual(optimize(sc, "catch", [1], search=method)[0], 0)
        self.assertEqual(sc.values(sc.hits(0), "catch").mean(), 1)
        self.assertEqual(sc.values(sc.hits(0), "beat").mean(), 0)
        self.assertAlmostEqual(sc.values(sc.hits(1), "beat").mean(), .4, delta=.02)
        self.assertAlmostEqual(sc.values(sc.hits(0), "weekly-first").mean(), .3, delta=.02)

    def test_two_game_catch_and_feasibility(self):
        self.view.people[2]["points"] = 2
        self.games.append(replace(self.g, key="B"))
        sc = self.draw()
        self.assertEqual(optimize(sc, "catch", [0]), (3, "exhaustive", 4))
        self.assertAlmostEqual(sc.values(sc.hits(3), "catch").mean(), .16, delta=.02)
        self.assertEqual(sc.values(sc.hits(3), "beat").sum(), 0)
        for market in self.markets.values():
            market["probabilities"] = [1 - 1e-10, 1e-10, 0]
        sc = self.draw()
        self.assertEqual(sc.values(sc.hits(3), "catch").sum(), 0)
        def check(scope):
            return feasibility(target.bounds(self.view, self.games, [(2, 2)], 1, 2, scope))
        self.assertIn("Catch requires", check("weekly"))
        self.view.people[2]["points"] = 3
        self.assertIn("Catch is mathematically impossible", check("weekly"))
        self.assertIn("Catch requires", check("season"))
        self.view.before[1] = 5
        self.assertEqual(self.draw(scope="season").values(sc.hits(0), "beat").mean(), 1)

    def test_locked_same_side_can_change_full_field_prize(self):
        self.g.status = "locked"
        self.g.cells[2]["team"] = "KC"
        self.g.cells[3]["team"] = "BAL"
        capture = {}
        sc = self.draw(capture=capture)
        self.assertTrue(np.all(sc.target_gap == 0))
        row = target.matchup_rows(sc, capture, self.games, [], self.field, {}, 1, 2, 0, "weekly", "beat")["A"]
        self.assertEqual((row["gain"], row["loss"], row["switch"]), (0, 0, None))
        self.assertEqual(set(sc.values(sc.hits(0), 'weekly-prize')), {0, 1})
        self.assertEqual(target.bounds(self.view, self.games, [], 1, 2, "weekly")["locked"], 0)
        self.g.cells[2]["team"] = None
        self.assertEqual(target.bounds(self.view, self.games, [], 1, 2, "weekly")["locked"], 1)
        self.assertAlmostEqual((self.draw().target_gap > 0).mean(), .6, delta=.02)

    def test_masked_non_submission_push(self):
        self.markets["A"]["probabilities"] = [.55, .35, .1]
        self.field.submitted[1] = .4
        capture = {}
        sc = self.draw(capture=capture)
        self.assertAlmostEqual((capture["target"]["A"] == -1).mean(), .6, delta=.02)
        pushes = sc.outcomes[:, 0] == 2
        self.assertTrue(pushes.any())
        self.assertFalse(sc.hits(1)[pushes].any())

    def test_prize_structures_and_no_weekly_award(self):
        self.markets["A"]["probabilities"] = [0, 0, 1]
        for prizes, chance in [((0, 0), 0), ((1, 0), 1/3), ((8, 4), 2/3), ((8, 4, 1), 1)]:
            self.league = replace(self.league, weekly=prizes, final=prizes)
            sc = self.draw()
            for scope in ("season", "weekly"):
                self.assertAlmostEqual(sc.paid_rank(sc.hits(0), scope).mean(), chance)
                self.assertEqual(sc.values(sc.hits(0), scope + "-prize").mean(), float(chance > 0))
                self.assertAlmostEqual(sc.values(sc.hits(0), scope + "-first").mean(), 1/3)
        self.view.week = 19
        self.view.issues, self.view.games = [], self.games
        self.view.group = self.view.performance = self.view.schedule = {"observed_at": "known"}
        with self.assertRaisesRegex(DataError, "no weekly payout"):
            validate_week(self.league, self.view, "weekly-prize", 1000)
        self.assertEqual(self.draw().objective_table("weekly-prize").sum(), 0)

    def test_table_and_coordinate_parity_with_direct_evaluation(self):
        sc = self.draw()
        for objective in (*PROBABILITIES, "beat", "catch"):
            scores = [sc.values(sc.hits(mask), objective).mean() for mask in range(2)]
            for mask in range(2):
                np.testing.assert_array_equal(sc.objective_table(objective)[np.arange(12000), sc.hits(mask)],
                                              sc.values(sc.hits(mask), objective))
            for search in ("auto", "coordinate"):
                self.assertEqual(optimize(sc, objective, [0], search=search)[0], np.argmax(scores))

    def test_v06_reproduction_including_future_games(self):
        old = archived_policy(APPLICATION)
        args = (self.league, self.view, self.games, self.markets, self.field, [(2, 4)], 1200, 9)
        a, b = old.simulate(*args), simulate(*args)
        for objective in ("accuracy", "weekly", "season", "total"):
            np.testing.assert_array_equal(a.objective_table(objective), b.objective_table(objective))
            self.assertEqual(old.optimize(a, objective, [0]), optimize(b, objective, [0]))

    def test_name_resolution_and_historical_guards(self):
        self.view.people[3]["name"] = "club 2"
        with self.assertRaisesRegex(DataError, "Ambiguous"):
            target.resolve(self.view.people, 1, "Club 2", None)
        self.assertEqual(target.resolve(self.view.people, 1, None, 3), 3)
        with self.assertRaisesRegex(DataError, "Cannot reproduce"):
            target.restore(self.league, {}, "legacy")
        with self.assertRaisesRegex(DataError, "Simulator version"):
            target.restore(self.league, {"replay": {"v": 1}, "assumptions": {"engine": "other"}}, "legacy")
