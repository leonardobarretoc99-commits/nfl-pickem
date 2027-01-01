import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from pickem.domain import League
from pickem.tiebreak import distribution, exposure, forecast, optimum, baseline, mix
from pickem.tie_workflow import archived, settlement, quote
from pickem.tie_report import render


HISTORY = [(h, a, 3, 45) for h in range(10, 36) for a in range(10, 36)]


class ScoreTests(unittest.TestCase):
    def test_signed_lines_and_zero_push(self):
        for y in (-3, 3, -3.5, 3.5, 0):
            ats = [0.45, 0.45, 0.1] if y == int(y) else [0.55, 0.45, 0]
            h, a, s, p = distribution(HISTORY, -2, 45, 0.53, y, ats)
            self.assertTrue((p >= 0).all() and np.issubdtype(h.dtype, np.integer))
            self.assertAlmostEqual(p.sum(), 1)
            self.assertTrue(((h - a > y) == (s == 0)).all())
            np.testing.assert_allclose(np.bincount(s, weights=p, minlength=3), ats, atol=1e-10)
            self.assertAlmostEqual(p[h + a > 45].sum() / p[h + a != 45].sum(), 0.53)
            self.assertEqual(np.count_nonzero(mix(p, s, [0, 1, 0])[h - a >= y]), 0)
        self.assertEqual(baseline(-4, 44), (20, 24))

    def test_lexicographic(self):
        h, a, p = np.array([10, 21, 23]), np.array([20, 14, 12]), np.array([0.5, 0.25, 0.25])
        loss = lambda x, y: tuple(p @ abs(v) for v in (h + a - x - y, h - x, a - y))
        self.assertEqual(loss(*optimum(h, a, p)), min(loss(i, j) for i in range(40) for j in range(40)))

    def test_fallback_and_support(self):
        args = HISTORY, 3, 45, 0.5, 3, [0.45, 0.45, 0.1], 0, [0, 1, 0]
        self.assertEqual(forecast(*args, 399)["use"], "B1")
        f = forecast(*args, 400)
        self.assertEqual(f["stats"]["B3"][-1], 0)
        self.assertAlmostEqual(f["stats"]["B2"][-1], 1)
        self.assertEqual(f["grade"], "loss")
        with self.assertRaises(ValueError):
            forecast([], *args[1:])
        with self.assertRaises(ValueError):
            distribution([(24, 20, 4, 44)] * 110, 3, 45, 0.5, 3, [0.45, 0.45, 0.1])

    def context(self, gap, same=False, prizes=(5, 0), week=1, objective="total", prior=0):
        league = League(2024, 1, "Test", 1, 2, 2, (), 5, prizes, (10, 0))
        hits = np.arange(1000) % 2
        weekly = np.column_stack((hits * 0 + 2 + gap, 2 + (hits if same else 1 - hits)))
        cap = dict(weekly=weekly, season=weekly + [prior, 0], outcomes=dict(a=1 - hits, b=hits))
        c = exposure(league, week, 0, cap, hits, objective)
        np.testing.assert_array_equal(cap["weekly"], weekly)
        return c

    def test_position_and_shared_scenarios(self):
        self.assertEqual(self.context(-1)["shares"]["a"], [1, 0, 0])
        self.assertEqual(self.context(1)["shares"], dict(a=[0, 1, 0], b=[1, 0, 0]))
        self.assertEqual(self.context(0, True)["shares"]["a"], [0.5, 0.5, 0])
        self.assertEqual(self.context(0, True, (5, 5))["n"], 0)
        self.assertEqual(self.context(0, True, objective="weighted:0")["n"], 0)

    def test_final_week_tie_requires_equal_weekly_points(self):
        self.assertIsNone(self.context(0, True)["season"])
        self.assertEqual(self.context(0, True, (0, 0), 2)["season"], 1)
        self.assertEqual(self.context(0, False, week=2, prior=1)["season"], 0)
        self.assertEqual(self.context(0, True, week=2, objective="weighted:2")["weight"], 20)

    def test_lock_and_settle(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE reports(id INTEGER,recorded TEXT,data TEXT)")
        for i in [1, 2, 3, 4]:
            row = dict(
                key="a",
                lock="3" if i < 3 else "5",
                home="KC",
                away="BAL",
                use="B1",
                scores=dict(B1=[20 + i, 17]),
            )
            db.execute(
                "INSERT INTO reports VALUES(?,?,?)",
                (i, str(i), json.dumps(dict(tiebreakers=dict(games=[row])))),
            )
        store = Mock()
        store.query.return_value = [(21, 14)]
        self.assertFalse(settlement(store, 1, archived(db), "2"))
        (frozen,) = settlement(store, 1, archived(db), "4")
        self.assertEqual(frozen["revision"], 2)
        self.assertEqual(frozen["errors"]["production"], [1, 3, 4])
        self.assertIn("1 settled", render(dict(settled=[frozen])))

    def test_stale_and_missing(self):
        store = SimpleNamespace(identity=(2024, 1), query=Mock(return_value=[]))
        self.assertIsNone(quote(store, "a", "2024-01-01T10:00Z", 30))
        store.query.return_value = [
            dict(id=1, metadata_json=json.dumps(dict(totals=[dict(key="a", at="2024-01-01T09:00Z")])))
        ]
        self.assertIsNone(quote(store, "a", "2024-01-01T10:00Z", 30))


class WeeklyTests(unittest.TestCase):
    def test_unusual_and_ambiguous(self):
        from pickem.weekly_scores import identify, explicit

        def game(key, h, a, day):
            at = f"2027-01-{day}T09:13Z"
            return SimpleNamespace(key=key, kickoff=at, nfl=dict(home=h, away=a, kickoff=at))

        games = [game("a", "KC", "BAL", 12), game("b", "SEA", "ARI", 14), game("c", "GB", "MIN", 13)]
        self.assertEqual([g.key for g in identify(games)], ["b", "c"])
        self.assertEqual(identify(games[:1]), games[:1])
        games[0] = game("a", "KC", "BAL", 13)
        self.assertFalse(identify(games))
        labels = explicit(b"<label>Tiebreak Game 1: BAL at KC</label>", games)
        self.assertEqual(identify(games, labels), games[:1])

    def test_scores_preserve_outcomes(self):
        from pickem.weekly_scores import sample, rank

        model = distribution(HISTORY, 3, 45, 0.51, 3, [0.45, 0.45, 0.1])
        y = np.arange(3000) % 3
        a = sample(model, y, np.random.default_rng(42))
        np.testing.assert_array_equal(a, sample(model, y, np.random.default_rng(42)))
        np.testing.assert_array_equal(np.sign(a[:, 0] - a[:, 1] - 3), np.array([1, -1, 0])[y])
        r = rank(dict(KC=[20, 20], BAL=[20, 14], SEA=[7, 30]), np.array([0, 1]))
        self.assertEqual(r["highest"][0]["p"], 0.5)
        self.assertEqual(r["highest"][0]["solo"], 0)
        self.assertEqual(r["highest"][-1]["conditional"], 1)

    def test_completed_and_incomplete(self):
        from pickem.weekly_scores import weekly

        g = SimpleNamespace(
            key="g", status="graded", nfl=dict(home="KC", away="BAL", home_score=24, away_score=17)
        )
        view = SimpleNamespace(games=[g])
        cfg = SimpleNamespace(seed=1, simulations=100, tie_context=dict(ess=0))
        args = None, view, dict(cutoff="2027"), cfg, [], "2099", lambda *args: None
        self.assertEqual(weekly(*args)["highest"][0]["team"], "KC")
        g.status = "upcoming"
        self.assertEqual(weekly(*args)["missing"], ["g"])

    def test_settlement(self):
        from pickem.weekly_scores import settle

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE reports(id INTEGER,week INTEGER,recorded TEXT,data TEXT)")
        for i in (1, 2, 3):
            t = dict(
                keys=["g"],
                freeze="3",
                highest=[dict(team="KC" if i == 2 else "SEA")],
                lowest=[dict(team="BAL")],
            )
            db.execute(
                "INSERT INTO reports VALUES(?,1,?,?)",
                (i, str(i), json.dumps(dict(tiebreakers=dict(teams=t)))),
            )
        store = Mock()
        store.query.return_value = [("KC", "BAL", 17, 17)]
        (row,) = settle(db, store, 1, "4")
        self.assertTrue(row["highest"]["hit"] and row["lowest"]["hit"])
