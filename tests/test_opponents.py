from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from pickem import opponent_ledger as ledger, strategy_store
from pickem.cli import cli_parser
from pickem.domain import DataError, game_key, stamp, utc
from pickem.opponent_evaluation import metrics
from pickem.opponent_features import Example, History, dataset, deadlines, examples_for_view, visible_result
from pickem.opponent_models import Logistic, Spec, predictions
from pickem.opponent_relevance import relevance
from pickem.opponent_impact import aggregate_shift
from pickem.opponents import train
from pickem.policy_archive import ORIGINAL, archived_policy
from pickem.providers import schedule_rows
from pickem.simulate import optimize, simulate
from pickem.state import Match, make_week
from pickem.store import Store
from pickem.strategy import enroll, hypothetical_view, run_tracking
from pickem.yahoo import parse
from test_project import LEAGUE, group, performance
from test_update import FINAL_GROUP, schedule_csv, spread_only


AT = "2024-09-08T22:00:00Z"
LOCK = "2024-09-08T23:55:00Z"
KEY = game_key(2024, 1, "PHI", "GB")


class OpponentTests(unittest.TestCase):
    def test_monitoring_uses_archived_national_and_latest_prelock_only(self):
        from pickem.monitoring import load, CHALLENGER
        self.inputs()
        ledger.migrate(self.store)
        ex = self.example()
        predictions = {pid: {"national": .6, "submission": .9, "legacy": .6, CHALLENGER: .7}
                       for pid in (2, 3)}
        for at, p in ((AT, .7), ("2024-09-08T23:54Z", .8), (LOCK, .9)):
            predictions[2][CHALLENGER] = p
            with patch("pickem.opponent_ledger.stamp", return_value=stamp(at)):
                ledger.record(self.store, [ex], [predictions], {"version": "test"})

        def current():
            return [r for r in load(self.store, 1, {1, 2, 3})[0] if r.key == KEY]

        self.assertEqual(current()[0].status, "hidden")
        self.capture(group().replace(b"<td>--</td>", b"<td>GB</td>"), "2024-09-09T01:00Z")
        later = spread_only().replace(b"60%", b"90%").replace(b"40%", b"10%")
        self.capture(later, "2024-09-09T01:01Z")
        a, b = current()
        self.assertEqual(a.probabilities["national"], .6)
        self.assertTrue(a.matched)
        self.assertEqual(a.p, .8)
        self.assertEqual(a.evidence["revision"], 2)
        self.assertEqual(a.home, "PHI")
        self.assertEqual(b.status, "blank")
        self.capture(spread_only(phi_line=4), "2024-09-09T01:02Z")
        self.assertEqual(current()[0].status, "unresolved")
        self.assertIsNone(current()[0].actual)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root / "test.sqlite", LEAGUE)
        self.addCleanup(self.store.db.close)

    def capture(self, raw, observed=AT, acquired=None):
        sid, _ = self.store.add_yahoo(parse(raw, LEAGUE), raw, "synthetic.html", observed, False)
        with self.store.transaction():
            self.store.db.execute("UPDATE snapshots SET acquired_at=? WHERE id=?", (stamp(acquired or observed), sid))
        return sid

    def feed(self, raw=None, observed=AT):
        raw = raw or schedule_csv()
        rows = schedule_rows(raw, LEAGUE)
        sid, _ = self.store.add_provider("schedule", rows, raw, "synthetic", None, observed, {})
        with self.store.transaction():
            self.store.db.execute("UPDATE snapshots SET acquired_at=? WHERE id=?", (stamp(observed), sid))
        return sid

    def inputs(self):
        self.capture(group())
        self.capture(performance())
        self.capture(spread_only())
        self.feed()

    def example(self, lookup=AT):
        view = make_week(self.store, 1, lookup, available_by=lookup)
        game = next(g for g in view.games if g.key == KEY)
        result = examples_for_view(self.store, view, (1, 2, 3), History(), {}, lookup, [game],
                                   deadlines(self.store, view))[0]
        return result

    def test_replay_uses_only_ingested_prelock_features_and_final_targets(self):
        self.inputs()
        revised = spread_only().replace(b"60%", b"90%").replace(b"40%", b"10%")
        self.capture(revised, "2024-09-08T23:00Z", "2024-09-09T02:00Z")
        self.capture(FINAL_GROUP, "2024-09-09T03:00Z")
        items, count = dataset(self.store, 1, "strict", as_of="2024-09-09T04:00Z")
        self.assertEqual(count, 3)
        self.assertEqual([ex.game.key for ex in items], [KEY])
        self.assertEqual(items[0].public, 0.6)
        self.assertEqual(items[0].label_at, stamp("2024-09-09T03:00Z"))
        self.assertEqual(items[0].people[2]["made"], 0)
        self.assertIsNone(items[0].other["cover"])
        retrospective, _ = dataset(self.store, 1, "retrospective")
        self.assertEqual(len(retrospective), 3)
        self.assertTrue(all(ex.cutoff is None for ex in retrospective))

    def test_hidden_and_missing_have_distinct_targets(self):
        self.inputs()
        example = self.example()
        game = example.game
        self.assertIsNone(visible_result(game, (2, 3)))
        complete = replace(game, visibility="revealed", cells={2: {"team": "GB", "cell_state": "visible"},
                                                              3: {"team": None, "cell_state": "blank"}})
        self.assertEqual(visible_result(complete, (2, 3)), {2: "GB", 3: None})
        complete.cells[3]["cell_state"] = "mask"
        self.assertIsNone(visible_result(complete, (2, 3)))

    def test_ridge_person_team_orientation_and_strong_shrinkage(self):
        def mock(fav, dog, y1, y2):
            game = SimpleNamespace(favorite=fav, underdog=dog)
            return Example(1, game, (2, 3), None, None, {}, {"consensus": 0.0}, {2: {}, 3: {}},
                           {2: y1, 3: y2})

        kc = mock("KC", "BAL", 1, 0)
        bal = mock("BAL", "KC", 0, 1)
        other = mock("PHI", "GB", 0, 1)
        model = Logistic(Spec(individual=("intercept",), teams=True), [2, 3])
        model.fit([(ex, pid) for ex in [kc, bal, other] * 20 for pid in ex.pids])
        up, down = model.predict([(kc, 2), (bal, 2)])
        self.assertGreater(up, 0.5)
        self.assertLess(down, 0.5)
        self.assertGreater(model.team_effects(2)["KC"], 0)
        self.assertLess(abs(model.team_effects(2)["KC"]), 0.25)
        self.assertAlmostEqual(model.predict([(kc, 9)])[0], 0.5, places=3)

    def test_aggregate_models_and_individual_means(self):
        self.inputs()
        ex = self.example()
        ex.outcome = {2: 1, 3: None}
        p, _ = predictions([ex], [ex], 1, ("aggregate-recal", "pooled-history"))
        self.assertAlmostEqual(p[0][2]["aggregate-recal"], p[0][3]["aggregate-recal"])
        self.assertGreater(p[0][2]["submission"], p[0][3]["submission"])
        field = train([1, 2, 3], [])
        updated = {KEY: np.array([.5, .60, .70])}
        shift = aggregate_shift(field, {KEY: np.array([.5, .50, .55])}, updated, 1)
        self.assertAlmostEqual(np.average(shift[KEY][1:], weights=field.submitted[1:]), .65, places=8)
        summary = metrics([(ex, p[0])], ("legacy", "pooled-history"))
        self.assertEqual(summary["individual"]["legacy"]["n"], 1)
        self.assertEqual(summary["submission"]["n"], 2)
        self.assertIn("coverage_90", summary["aggregate"]["pooled-history"])

    def record(self, ex, p, now):
        staged = {2: {"legacy": p, "submission": 0.95}, 3: {"legacy": 0.6, "submission": 0.96}}
        with patch("pickem.opponent_ledger.stamp", side_effect=lambda value=None: stamp(now if value is None else value)):
            return ledger.record(self.store, [ex], [staged], {"version": "test", "cutoff": ex.cutoff})

    def test_forecast_revisions_reveal_before_grade_and_latest_valid_lock(self):
        self.inputs()
        ledger.migrate(self.store)
        ledger.migrate(self.store)
        ex = self.example()
        self.assertEqual(self.record(ex, .4, AT), ledger.Recording(recorded=1))
        self.assertEqual(self.record(ex, .4, AT), ledger.Recording(reused=1))
        self.assertEqual(self.record(ex, .7, "2024-09-08T23:54Z"), ledger.Recording(recorded=1))
        self.assertEqual(self.record(ex, .8, LOCK), ledger.Recording(retained=1))
        # A revised earlier lock invalidates the newer revision.
        earlier_capture = "2024-09-08T23:53Z"
        self.capture(spread_only(late=utc("2024-09-08T23:58Z")), earlier_capture)
        raw = schedule_csv().replace(b"2024-09-08,20:00", b"2024-09-08,19:58")
        self.feed(raw, earlier_capture)
        reveal = group().replace(b"<td>--</td>", b"<td>GB</td>")
        self.capture(reveal, "2024-09-09T01:00Z")
        ledger.settle(self.store, 1, "2024-09-09T02:00Z")
        ledger.settle(self.store, 1, "2024-09-09T02:00Z")
        examples, coverage = ledger.settled_examples(self.store, 1)
        self.assertEqual(coverage, {"forecast_games": 1, "revealed_games": 1, "scored_games": 1})
        self.assertEqual(examples[0][1][2]["legacy"], .4)
        self.assertIsNone(examples[0][0].game.resolved_winner)
        self.assertEqual(len(self.store.query("SELECT * FROM opponent_reveals")), 1)
        self.assertEqual(len(self.store.query("SELECT * FROM opponent_forecasts")), 2)
        from pickem.monitoring import load
        def observations():
            return [r for r in load(self.store,1,{1,2,3})[0] if r.key==KEY]
        rows = observations()
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0].evidence["revision"],1)
        self.assertEqual(rows[0].probabilities["legacy"],.4)
        self.assertEqual(rows[0].status,"revealed")
        self.assertEqual(rows[1].status,"blank")
        self.assertFalse(rows[0].matched)
        self.assertEqual(rows,observations())
        self.capture(group().replace(b"<td>--</td>",b"<td>Phi</td>"),"2024-09-09T03:00Z")
        corrected = observations()
        self.assertEqual(len(corrected),2)
        self.assertEqual(corrected[0].actual,"PHI")
        self.assertEqual(len(self.store.query("SELECT * FROM opponent_reveals")),1)
        with self.store.transaction():
            self.store.db.execute("UPDATE snapshots SET acquired_at=? WHERE id=?",
                                  (stamp(LOCK),ex.sources["performance"]))
        self.assertEqual(observations()[0].status,"missing forecast")

    def test_forecast_rejects_late_source_and_unconfirmed_batch(self):
        self.inputs()
        ledger.migrate(self.store)
        ex = self.example()
        later = self.capture(spread_only(), AT, "2024-09-09T02:00Z")
        ex.sources["distribution"] = later
        self.assertEqual(self.record(ex, .6, AT), ledger.Recording(missing=1))
        self.capture(spread_only())
        ex = self.example()
        with patch("pickem.opponent_ledger.stamp", side_effect=[stamp(AT), OSError("interrupted")]):
            with self.assertRaises(OSError):
                ledger.record(self.store, [ex], [{2: {"legacy": .4, "submission": .9}}], {})
        self.assertIsNone(ledger.latest(self.store, KEY, stamp(LOCK)))
        self.assertEqual(self.record(ex, .6, AT), ledger.Recording(recorded=1))
        self.assertIsNotNone(ledger.latest(self.store, KEY, stamp(LOCK)))

    def test_forecast_committed_at_lock_does_not_count_as_coverage(self):
        self.inputs()
        ledger.migrate(self.store)
        ex = self.example()
        staged = {2: {"legacy": .4, "pooled-history": .5, "submission": .9}}
        with patch("pickem.opponent_ledger.stamp", side_effect=[stamp(AT), stamp(LOCK)]):
            coverage = ledger.record(self.store, [ex], [staged], {})
        self.assertEqual(coverage, ledger.Recording(missing=1))
        self.assertIsNone(ledger.latest(self.store, KEY, stamp(LOCK)))
        self.assertEqual(self.store.query("SELECT recorded_at FROM opponent_forecasts")[0][0], stamp(LOCK))

    def test_readonly_research_access_and_existing_command_arguments(self):
        local = Store.readonly(self.store.path, LEAGUE)
        self.addCleanup(local.db.close)
        self.assertFalse(ledger.installed(local))
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            local.db.execute("CREATE TABLE prohibited_write (value INTEGER)")
        self.assertEqual(cli_parser().parse_args(["update"]).opponent_model, "legacy")
        self.assertEqual(cli_parser().parse_args(["strategy", "enroll", "--start-week", "2"]).start_week, 2)
        self.assertEqual(cli_parser().parse_args(["opponents", "research"]).mode, "strict")

    def test_direct_rival_flips_optimal_slate_and_revealed_pick_stays_fixed(self):
        league = replace(LEAGUE, final=(100, 0))
        state = SimpleNamespace(week=1, people={1: {"points": 0}, 2: {"points": 0}}, before={1: 0, 2: 1})
        game = Match(KEY, "PHI", "GB", 2.5, "masked", "upcoming", None, None, None, LOCK, .55, None,
                     {1: {"team": None}, 2: {"team": None}})
        market = {KEY: {"probabilities": [.52, .48, 0]}}
        field = train([1, 2], [])
        field.submitted[:] = 1
        a = simulate(league, state, [game], market, field, [], 20000, 33, selections={KEY: np.array([.5, .99])})
        b = simulate(league, state, [game], market, field, [], 20000, 33, selections={KEY: np.array([.5, .01])})
        np.testing.assert_array_equal(a.outcomes, b.outcomes)
        self.assertEqual(optimize(a, "season", [0])[0], 1)
        self.assertEqual(optimize(b, "season", [0])[0], 0)
        locked = replace(game, status="locked", cells={1: {"team": "GB"}, 2: {"team": "PHI"}})
        fixed = [simulate(league, state, [locked], market, field, [], 2000, 33, selections={KEY: np.array([.5, p])})
                 for p in (.01, .99)]
        np.testing.assert_array_equal(fixed[0].season_first, fixed[1].season_first)

    def test_prize_relevance_has_separate_weekly_scope_and_joint_risk(self):
        league = replace(LEAGUE, final=(100, 75), weekly=(100, 0))
        state = SimpleNamespace(week=1, people={1: {"points": 0}, 2: {"points": 0}, 3: {"points": 0}},
                                before={1: 8, 2: 7, 3: 0})
        field = train([1, 2, 3], [])
        scenarios = SimpleNamespace(hits=lambda slate: np.zeros(10, dtype=int))
        weekly_scores = np.array([[0, 0, 0]] * 10)
        season_scores = np.array([[8, 7, 0]] * 9 + [[8, 9, 9]])
        data = relevance(league, state, field, scenarios, {"weekly": weekly_scores, "season": season_scores}, 0)
        self.assertEqual(data["weekly"]["thresholds"][0.20]["relevant"], (2, 3))
        self.assertEqual(data["season"]["thresholds"][0.20]["relevant"], ())
        self.assertAlmostEqual(data["season"]["thresholds"][0.20]["collective"], 0.1)

    def test_paired_enrollment_uses_distinct_versions_and_hypothetical_balances(self):
        args = SimpleNamespace(start_week=1, confirm_prizes=True, objective="total", search="auto",
                               seed=7, optimization_simulations=1000)
        parent = enroll(self.store, args)
        with self.store.transaction():
            self.store.db.execute("UPDATE strategy_cohorts SET started_at=?, opening_points=0 WHERE id=?",
                                  (stamp(AT), parent["id"]))
        args.compare_from = parent["id"]
        args.start_week = 2
        challenger = enroll(self.store, args)
        self.assertEqual([v["policy"] for v in strategy_store.versions(self.store, challenger)],
                         ["optimizer", "opponent challenger"])
        self.assertEqual(len(strategy_store.versions(self.store, parent)), 7)
        self.inputs()
        view = make_week(self.store, 1, AT, available_by=AT)
        opening = dict(challenger, opening_points=8)
        actual = {KEY: {"status": "confirmed", "winner": "PHI", "week": 1, "lock": stamp(LOCK)}}
        recorded = {"recorded_at": stamp(AT), "cutoff": stamp(AT), "lock_at": stamp(LOCK), "team": "PHI"}
        a = hypothetical_view(view, 1, opening, actual, {KEY: recorded})
        b = hypothetical_view(view, 1, opening, actual, {KEY: {**recorded, "team": "GB"}})
        self.assertEqual(a.before[1], b.before[1])
        self.assertEqual(a.people[1]["points"] - b.people[1]["points"], 1)

    def test_archived_policy_dispatches_original_executable(self):
        self.inputs()
        args = SimpleNamespace(start_week=1, confirm_prizes=True, objective="total", search="auto",
                               seed=7, optimization_simulations=1000)
        cohort = enroll(self.store, args)
        with self.store.transaction():
            self.store.db.execute("UPDATE strategy_cohorts SET code_version=?, started_at=?, opening_points=? WHERE id=?",
                                  (ORIGINAL, stamp(AT), 0, cohort["id"]))
        old = archived_policy(ORIGINAL)
        with patch(f"{old.ledger.__name__}.utc", side_effect=lambda value=None: utc(value or AT)), patch(
            f"{old.ledger.__name__}.stamp", side_effect=lambda value=None: stamp(value or AT)
        ), patch(f"{old.__name__}.current_quotes", return_value={KEY: [object()]}), patch(
            f"{old.__name__}.at_yahoo", return_value={"probabilities": [.57, .43, 0], "odds_snapshot_ids": [],
                                                      "home": "PHI", "market_home_threshold": 2.5}
        ), patch("pickem.strategy.generate", side_effect=AssertionError("Changed executable used")):
            run_tracking(self.store, 1, self.root, make_picks=True, cutoff=AT)
        revisions = strategy_store.pick_history(self.store, strategy_store.cohorts(self.store)[0], 1)
        optimizer = next(row for row in revisions if row["policy"] == "optimizer" and row["game_key"] == KEY)
        self.assertEqual(optimizer["status"], "eligible")
        self.assertEqual(optimizer["forecast"], [.57, .43, 0])
        pick = next(row for row in revisions if row["policy"] == "random" and row["game_key"] == KEY)
        expected = old.random_team(7, LEAGUE.season, self.example().game, ORIGINAL)
        self.assertEqual(pick["team"], expected)
        with self.assertRaises(DataError):
            archived_policy("unrecognized-digest")


if __name__ == "__main__":
    unittest.main()
