"""Synthetic checks for the production optimizer and the v0.8 policy boundary."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from pickem import application, decision, profiles, reports
from pickem.cli import cli_parser
from pickem.domain import DataError, utc
from pickem.policy_archive import V08, archived_policy
from pickem.simulate import Scenarios, shortlist, simulate


def one_game(side):
    """Only a correct selection earns the weekly award."""
    outcomes = np.full((1000, 1), side)
    first = np.tile([0., 1.], (len(outcomes), 1))
    zero = np.zeros_like(first)
    ranks = np.tile([2, 1], (len(outcomes), 1))
    return Scenarios(outcomes, np.zeros(len(outcomes)), first, zero, zero, zero,
                     ranks, ranks, ranks, ranks, np.zeros(len(outcomes)), (100, 0), (0, 0))


class RefinementTests(TestCase):
    def test_ranked_masks_match_direct_scores_and_ties(self):
        rng = np.random.default_rng(16)
        outcomes = rng.integers(0, 3, (97, 8))
        tables = [rng.random((97, 9)) for _ in range(4)]
        sc = Scenarios(outcomes, np.zeros(97), *tables, *([None] * 4), rng.random(97), (5, 2), (8, 3))
        scores = [sc.values(sc.hits(mask), "total").mean() for mask in range(256)]
        expected = sorted(range(256), key=lambda mask: -scores[mask])
        ranked, count = shortlist(sc, "total", 10)
        self.assertEqual(count, 256)
        self.assertEqual([mask for mask, _ in ranked], expected[:10])
        np.testing.assert_allclose([value for _, value in ranked], [scores[i] for i in expected[:10]])
        sc.outcomes[:] = 2
        self.assertEqual([mask for mask, _ in shortlist(sc, "total", 10)[0]], list(range(10)))
        self.assertEqual(shortlist(one_game(1), "total", 10), ([(1, 100.), (0, 0.)], 2))

    def test_limits_objectives_and_fallback_reason(self):
        self.assertEqual(decision.search_plan(16, "total", "auto", None, "consolidated", 10, 50_000),
                         (20_000, "exhaustive", None))
        for width, count in ((17, 1000), (16, 20_001)):
            with self.subTest(width=width):
                _, method, reason = decision.search_plan(width, "total", "auto", count, "single", 10, 50_000)
                self.assertEqual(method, "coordinate")
                self.assertIn("exceed", reason)
                for search, mode in (("auto", "consolidated"), ("exhaustive", "single")):
                    with self.assertRaisesRegex(DataError, "exceed"):
                        decision.search_plan(width, "total", search, count, mode, 10, 50_000)
        for objective in ("accuracy", "weekly", "season", "season-first", "weekly-prize", "catch", "beat"):
            with self.assertRaisesRegex(DataError, "total objective"):
                decision.search_plan(2, objective, "auto", None, "consolidated", 10, 50_000)
        with self.assertRaisesRegex(DataError, "requires exhaustive"):
            decision.search_plan(2, "total", "coordinate", None, "consolidated", 10, 50_000)
        for candidates, validation in ((0, 1000), (101, 1000), (5, 999), (5, 100_001)):
            with self.assertRaises(DataError):
                decision.search_plan(2, "total", "auto", None, "consolidated", candidates, validation)
        self.assertEqual(decision.search_plan(16, "accuracy", "auto", None, "single", 10, 50_000),
                         (0, "marginal", None))

    def test_stage_isolation_and_final_reversal(self):
        from benchmarks.search import synthetic

        (league, view, games, prices, field, _), _ = synthetic(1, 1)
        view.games, view.issues, view.distribution = games, [], None
        view.group = view.schedule = view.performance = dict(id=1, observed_at="2024-01-01T00:00:00Z")
        view.cumulative = view.people
        view.people[0]["yahoo_rank"] = 1
        games[0].closes = "2024-01-02T00:00:00Z"
        clock = utc(view.group["observed_at"])
        for side in (0, 1):
            # Search prefers F. Validation prefers D. Only the final sample changes.
            scenarios = [one_game(s) for s in (0, 1, side, side, side)]
            with patch.multiple(decision, train=lambda *args: field, fit_from_store=lambda *args: None,
                                at_yahoo=lambda *args: prices[0], future_periods=lambda *args: []), \
                    patch.object(decision, "simulate", side_effect=scenarios) as sample:
                result, picks = decision.evaluate_slate(
                    SimpleNamespace(league=league), view, games, games, [], {}, clock, "total", 1000, 11,
                    "live", optimization_mode="consolidated", optimization_simulations=1000,
                    validation_simulations=1000)
            self.assertEqual([c.args[-1] for c in sample.call_args_list], [11, 14, 12, 12, 12])
            self.assertTrue(all(c.args[:6] == sample.call_args_list[0].args[:6] for c in sample.call_args_list))
            info = result["optimization"]
            self.assertEqual(info["selected_rank"], 2)
            self.assertEqual(info["retained"], 2)
            self.assertEqual(picks[0]["chosen"], "D")
            self.assertEqual([r["validation"] for r in info["candidates"]], [0, 100])
            self.assertEqual(info["comparison"]["difference"], 100 if side else -100)
            self.assertEqual("original winner scored higher" in reports.optimization_report(info, "total"), not side)

    def test_validation_tie_uses_lowest_mask(self):
        with patch.object(decision, "simulate", side_effect=[one_game(1), one_game(2)]):
            selected, _, count, rows, *_ = decision.select_slate(
                (), {}, {}, "total", 13, (1000, "exhaustive", None), 10, 1000)
        self.assertEqual(count, 2)
        self.assertEqual([row["mask"] for row in rows], [1, 0])
        self.assertEqual(selected, 0)

    def test_v08_single_mode_parity(self):
        from benchmarks.search import synthetic

        old = archived_policy(V08)
        common, starts = synthetic(2, 2)
        sample = old.simulate(*common, 6000, 9345)
        expected = old.optimize(sample, "total", starts, search="auto")
        selected = decision.select_slate(common, {}, dict(enumerate(starts)), "total", 9345,
                                         (6000, "exhaustive", None), None, 50000)
        self.assertEqual(selected[:3], expected)
        held = old.simulate(*common, 12000, 9346)
        final = simulate(*common, 12000, 9346)
        self.assertEqual(held.summarize(held.hits(expected[0])), final.summarize(final.hits(expected[0])))
        self.assertEqual(old.search_simulations(2, "total", "auto", None), 6000)

    def test_cli_precedence_and_old_profile(self):
        parser = cli_parser()
        for command in ("decide", "update"):
            self.assertEqual(decision.optimization_options(parser.parse_args([command])), decision.OPTIMIZATION_DEFAULTS)
        old = dict(profiles.DEFAULTS, optimization_simulations=6000, simulations=12000)
        for key in ("optimization_mode", "candidates", "validation_simulations", "search"):
            old.pop(key)
        profile = SimpleNamespace(settings=profiles.validate(old))
        event = SimpleNamespace(week=1)
        cfg = application.settings_for(profile, parser.parse_args(["run"]), event)
        self.assertEqual((cfg.optimization_simulations, cfg.simulations, cfg.optimization_mode), (6000, 12000, "single"))
        args = parser.parse_args(["run", "--optimization-mode", "consolidated", "--candidates", "5",
                                  "--validation-simulations", "25000", "--search", "exhaustive",
                                  "--simulations", "100000", "--optimization-simulations", "20000"])
        cfg = application.settings_for(profile, args, event)
        self.assertEqual(decision.optimization_options(cfg), decision.optimization_options(args))
        self.assertEqual(profile.settings["simulations"], 12000)
