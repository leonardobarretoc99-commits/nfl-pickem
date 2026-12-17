from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pickem import strategy_store as ledger
from pickem.domain import DataError, game_key, stamp, utc
from pickem.probability import current_quotes
from pickem.state import Match, WeekView
from pickem.store import Store
from pickem.strategy import (activate, eligible_team, enroll, frozen_picks, hypothetical_view,
                             generate, random_team, settle)
from pickem.strategy_report import (markdown as strategy_markdown, payout_range,
                                    performance as strategy_performance, rank_range)
from pickem.yahoo import parse
from test_project import LEAGUE, group, performance


class StrategyTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.store = Store(Path(folder) / "synthetic.sqlite", LEAGUE)
        self.addCleanup(self.store.db.close)
        self.at = utc("2024-09-08T22:00Z")
        self.lock = stamp(self.at + timedelta(minutes=5))
        self.game = game_key(2024, 1, "KC", "BAL")
        self.store.add_yahoo(parse(group(), LEAGUE), group(), "synthetic.html", self.at)
        self.args = SimpleNamespace(start_week=1, confirm_prizes=True, objective="total", seed=20,
                                    search="auto", optimization_simulations=1000)
        self.cohort = enroll(self.store, self.args)
        self.version = ledger.versions(self.store, self.cohort)[0]["id"]

    def start_cohort(self):
        with self.store.transaction():
            self.store.db.execute("UPDATE strategy_cohorts SET started_at=?, opening_points=0 WHERE id=?",
                                  (stamp(self.at), self.cohort["id"]))
        return ledger.cohorts(self.store)[0]

    def record(self, team, at, finished=None):
        with patch("pickem.strategy_store.utc", side_effect=lambda value=None: at if value is None else utc(value)):
            with patch("pickem.strategy_store.stamp",
                       side_effect=lambda value=None: stamp((finished or at) if value is None else value)):
                return ledger.record_batch(self.store, self.version, 1, at, {"team": team},
                                           [(self.game, team, "KC", 3.5, self.lock, [0.5, 0.5, 0])])

    def locked_view(self, kickoff, *, nfl=None):
        match = Match(self.game, "KC", "BAL", 3.5, "revealed", "locked", None, None,
                      kickoff, self.lock, None, {"kickoff": nfl or kickoff},
                      {1: {"team": "KC", "mark": None}, 2: {"team": "BAL"}})
        return WeekView(1, {"id": self.store.latest("group", 1)["id"]}, {"id": 2}, {"id": 3}, {"id": 4},
                        {1: {"points": 0}, 2: {"points": 0}}, {1: 0, 2: 0}, {}, [match], [], "active")

    def test_migration_is_additive_and_new_implementation_has_distinct_versions(self):
        ledger.migrate(self.store)
        same = enroll(self.store, self.args)
        self.assertEqual(same["id"], self.cohort["id"])
        with patch("pickem.strategy.implementation_version", return_value="new-model"):
            changed = enroll(self.store, self.args)
        self.assertNotEqual(same["id"], changed["id"])
        self.assertNotEqual(self.version, ledger.versions(self.store, changed)[0]["id"])
        self.assertIsNotNone(self.store.latest("group", 1))

    def test_arbitrary_policy_membership_uses_present_references_and_common_games(self):
        with self.store.transaction():
            cid = self.store.db.execute("""
                INSERT INTO strategy_cohorts(season, league_id, first_week, enabled_at, config,
                                             code_version, started_at, opening_points)
                SELECT season, league_id, first_week, enabled_at, config, 'arbitrary', ?, 0
                FROM strategy_cohorts WHERE id=?
            """, (stamp(self.at), self.cohort["id"])).lastrowid
            self.store.db.executemany("INSERT INTO strategy_versions(cohort_id, policy) VALUES (?, ?)",
                                      [(cid, name) for name in ("alpha", "beta", "gamma")])
        custom = next(c for c in ledger.cohorts(self.store) if c["id"] == cid)
        original_version = self.version
        for version, team in zip(ledger.versions(self.store, custom), ("KC", "BAL", None), strict=True):
            if team:
                self.version = version["id"]
                self.assertEqual(self.record(team, self.at), 1)
            with self.store.transaction():
                ledger.freeze(self.store, version["id"], self.game, self.lock, self.lock)
        self.version = original_version
        with self.store.transaction():
            self.store.db.execute("""
                INSERT INTO strategy_results(cohort_id, game_key, recorded_at, evidence) VALUES (?, ?, ?, ?)
            """, (cid, self.game, self.lock,
                  json.dumps({"week": 1, "status": "confirmed", "winner": "KC", "actual": "KC",
                              "actual_correct": True, "favorite": "KC", "spread": 3.5, "lock": self.lock})))
        _, pairs, *_ = strategy_performance(self.store, custom, 1, self.at)
        self.assertEqual(pairs, [
            ("beta", "alpha", 1, 1, -1, -1),
            ("gamma", "alpha", 0, 0, 0, -1),
            ("actual", "alpha", 1, 0, 0, 0),
            ("alpha", "actual", 1, 0, 0, 0),
            ("beta", "actual", 1, 1, -1, -1),
            ("gamma", "actual", 0, 0, 0, -1),
        ])

    def test_revisions_stop_at_lock_and_unrecorded_batches_do_not_count(self):
        self.assertEqual(self.record("KC", self.at), 1)
        self.assertEqual(self.record("BAL", self.at + timedelta(minutes=1)), 1)
        self.assertEqual(self.record("KC", self.at + timedelta(minutes=4), utc(self.lock)), 0)
        def interrupted(value=None):
            if value is None:
                raise OSError("interrupted after writing before confirmation")
            return stamp(value)

        with patch("pickem.strategy_store.utc", side_effect=lambda value=None: self.at if value is None else utc(value)):
            with patch("pickem.strategy_store.stamp", side_effect=interrupted):
                with self.assertRaises(OSError):
                    ledger.record_batch(self.store, self.version, 1, self.at, {"retry": True},
                                        [(self.game, "KC", "KC", 3.5, self.lock, None)])
        with self.store.transaction():
            ledger.freeze(self.store, self.version, self.game, self.lock, utc(self.lock))
        pick = frozen_picks(self.store, self.version)[self.game]
        self.assertEqual(pick["team"], "BAL")
        self.assertEqual({row["status"] for row in ledger.pick_history(self.store, self.cohort, 1)},
                         {"frozen", "superseded", "late or invalidated", "unconfirmed"})
        self.assertEqual(self.record("KC", utc(self.lock)), 0)
        self.assertIsNone(eligible_team(pick, {"lock": stamp(self.at + timedelta(seconds=30))}))

    def test_missing_freeze_and_late_import(self):
        with self.store.transaction():
            ledger.freeze(self.store, self.version, self.game, self.lock, utc(self.lock))
        self.assertIsNone(frozen_picks(self.store, self.version)[self.game]["team"])
        self.assertEqual(ledger.pick_history(self.store, self.cohort, 1)[0]["status"], "missing")
        raw = performance()
        self.store.add_yahoo(parse(raw, LEAGUE), raw, "late.html", self.at)
        self.assertIsNotNone(self.store.latest("performance", as_of=self.at))
        self.assertIsNone(self.store.latest("performance", as_of=self.at, available_by=self.at))
        quote = (self.game, "synthetic", "book", "spreads", 3.5, 1.94, 1.94, stamp(self.at),
                 stamp(self.at + timedelta(hours=1)))
        self.store.add_provider("odds", [quote], b"test", "mock", None, self.at)
        self.assertIn(self.game, current_quotes(self.store, self.at))
        self.assertNotIn(self.game, current_quotes(self.store, self.at, available_by=self.at))

    def test_hypothetical_state_replaces_actual_entry(self):
        match = Match(self.game, "KC", "BAL", 3.5, "revealed", "locked", None, None,
                      self.lock, self.lock, None, None, {1: {"team": "KC"}, 2: {"team": "BAL"}})
        from pickem.state import WeekView
        view = WeekView(2, {}, None, None, None, {1: {"points": 8}, 2: {"points": 4}}, {1: 20, 2: 21},
                        {}, [match], [], "active")
        record = {"team": "BAL", "recorded_at": stamp(self.at), "lock_at": self.lock}
        results = {"old": {"week": 1, "winner": "BAL", "status": "confirmed", "lock": self.lock},
                   "current": {"week": 2, "winner": "BAL", "status": "confirmed", "lock": self.lock},
                   self.game: {"week": 2, "status": "provisional", "lock": self.lock}}
        first = hypothetical_view(view, 1, {"opening_points": 10}, results,
                                  {self.game: record, "old": record, "current": record})
        second = hypothetical_view(view, 1, {"opening_points": 10}, results, {})
        self.assertEqual((first.before[1], first.people[1]["points"], first.games[0].cells[1]["team"]), (11, 1, "BAL"))
        self.assertEqual((second.before[1], second.people[1]["points"], second.games[0].cells[1]["team"]), (10, 0, None))
        self.assertEqual(first.people[2], view.people[2])
        self.assertEqual(view.games[0].cells[1]["team"], "KC")

    def test_active_week_cannot_be_activated_and_random_is_stable(self):
        game = SimpleNamespace(key=self.game, favorite="KC", underdog="BAL", status="locked", closes=self.lock,
                               nfl=None)
        view = SimpleNamespace(week=1, group={}, performance={"id": 1}, schedule={"id": 2}, distribution={"id": 3},
                               games=[game], issues=[])
        with self.assertRaisesRegex(DataError, "before its first lock"):
            activate(self.store, self.cohort, view, self.at)
        swapped = SimpleNamespace(key=self.game, favorite="BAL", underdog="KC")
        self.assertEqual(random_team(32, LEAGUE.season, game), random_team(32, LEAGUE.season, swapped))

    def test_settlement_revisions_are_idempotent_and_preserve_frozen_pick(self):
        version = self.version
        cohort = self.start_cohort()
        kickoff = stamp(utc(self.lock) + timedelta(minutes=LEAGUE.lock_minutes))
        game = Match(self.game, "KC", "BAL", 3.5, "revealed", "awaiting_yahoo", None, None, self.lock, self.lock,
                     None, {"kickoff": kickoff}, {1: {"team": "KC", "mark": "correct"}})
        view = SimpleNamespace(group={"id": self.store.latest("group", 1)["id"]}, performance=None,
                               distribution=None, schedule=None, issues=[], games=[game])
        with patch("pickem.strategy.point_in_time", return_value=view), patch(
            "pickem.strategy.rows_by_key", return_value={self.game: {"kickoff": kickoff}}
        ), patch.object(
            self.store, "latest", wraps=self.store.latest
        ) as latest:
            # The synthetic group was imported today. Settle after its local acquisition.
            at = utc()
            settle(self.store, cohort, 1, at)
            self.assertTrue(latest.call_args_list)
            self.assertEqual(ledger.results(self.store, cohort)[self.game]["status"], "provisional")
            game.status, game.resolved_winner = "graded", "KC"
            settle(self.store, cohort, 1, at)
            settle(self.store, cohort, 1, at)
            game.resolved_winner = "BAL"
            game.cells[1]["mark"] = "incorrect"
            settle(self.store, cohort, 1, at)
        self.assertEqual(ledger.results(self.store, cohort)[self.game]["winner"], "BAL")
        self.assertEqual(len(self.store.query("SELECT * FROM strategy_results")), 3)
        self.assertIsNone(frozen_picks(self.store, version)[self.game]["team"])
        self.assertEqual(payout_range(rank_range(6, [8, 6, 2]), (100, 50)), (0, 50))

    def test_conflicting_kickoffs_defer_freeze_and_resolved_lock_filters_revisions(self):
        cohort = self.start_cohort()
        earlier = self.at + timedelta(minutes=2)
        nfl = stamp(earlier + timedelta(minutes=LEAGUE.lock_minutes))
        yahoo = stamp(utc(self.lock) + timedelta(minutes=LEAGUE.lock_minutes))
        view = self.locked_view(yahoo, nfl=nfl)
        distribution = {self.game: {"kickoff": yahoo}}
        self.record("KC", self.at)
        self.record("BAL", earlier)
        with patch("pickem.strategy.point_in_time", return_value=view), patch(
            "pickem.strategy.rows_by_key", return_value=distribution
        ):
            settle(self.store, cohort, 1, utc())
            self.assertEqual(frozen_picks(self.store, self.version), {})
            result = ledger.results(self.store, cohort)[self.game]
            self.assertIsNone(result["lock"])
            self.assertEqual(result["status"], "provisional")
            self.assertEqual({r["status"] for r in ledger.pick_history(self.store, cohort, 1)}, {"lock unresolved"})
            distribution[self.game]["kickoff"] = nfl
            settle(self.store, cohort, 1, utc())
        pick = frozen_picks(self.store, self.version)[self.game]
        self.assertEqual(pick["team"], "KC")
        self.assertEqual(pick["frozen_lock"], stamp(earlier))

    def test_only_reconciled_correction_invalidates_pick_and_optimizer_excludes_it(self):
        cohort = self.start_cohort()
        earlier = self.at + timedelta(minutes=1)
        initial = stamp(utc(self.lock) + timedelta(minutes=LEAGUE.lock_minutes))
        revised = stamp(earlier + timedelta(minutes=LEAGUE.lock_minutes))
        view = self.locked_view(initial)
        distribution = {self.game: {"kickoff": initial}}
        self.record("BAL", self.at + timedelta(minutes=2))
        with patch("pickem.strategy.point_in_time", return_value=view), patch(
            "pickem.strategy.rows_by_key", return_value=distribution
        ), patch(
            "pickem.strategy_report.point_in_time", return_value=view
        ):
            settle(self.store, cohort, 1, utc())
            pick = frozen_picks(self.store, self.version)[self.game]
            self.assertEqual(pick["team"], "BAL")
            distribution[self.game]["kickoff"] = revised
            settle(self.store, cohort, 1, utc())
            disputed = ledger.results(self.store, cohort)[self.game]
            self.assertIsNone(disputed["lock"])
            self.assertEqual(ledger.pick_history(self.store, cohort, 1)[0]["status"], "lock unresolved")
            report = strategy_markdown(self.store, cohort, 1, utc())
            self.assertIn("lock unresolved", report)
            self.assertNotIn("invalidated a frozen selection", report)
            view.games[0].nfl["kickoff"] = revised
            settle(self.store, cohort, 1, utc())
            self.assertIn("invalidated a frozen selection", strategy_markdown(self.store, cohort, 1, utc()))
        result = ledger.results(self.store, cohort)[self.game]
        self.assertEqual(result["lock"], stamp(earlier))
        self.assertEqual(frozen_picks(self.store, self.version)[self.game]["team"], "BAL")
        self.assertEqual(ledger.pick_history(self.store, cohort, 1)[0]["status"], "late or invalidated")
        # Leave Match.closes at the original, later time to expose any fallback to it.
        at = utc()
        kickoff = stamp(at + timedelta(hours=1))
        upcoming = Match("open", "KC", "BAL", 3.5, "masked", "upcoming", None, None, kickoff,
                         stamp(at + timedelta(minutes=55)), None, {"kickoff": kickoff, "home": "KC"},
                         {1: {"team": None}, 2: {"team": None}})
        view.games.append(upcoming)
        distribution["open"] = {"kickoff": kickoff}
        with patch("pickem.strategy.point_in_time", return_value=view), patch(
            "pickem.strategy.rows_by_key", return_value=distribution
        ), patch("pickem.strategy.fit_from_store"), patch(
            "pickem.strategy.current_quotes", return_value={self.game: [object()], "open": [object()]}
        ), patch("pickem.strategy.at_yahoo", return_value={"probabilities": [0.55, 0.45, 0],
                 "market_home_threshold": 3.5, "home": "KC", "odds_snapshot_ids": []}), patch(
            "pickem.strategy.future_periods", return_value=[]
        ), patch("pickem.strategy.simulate") as simulate, patch(
            "pickem.strategy.optimize", return_value=(0, "exhaustive", 2)
        ), patch("pickem.strategy.ledger.record_batch", return_value=0) as record:
            generate(self.store, cohort, 1, at)
            self.assertIsNone(simulate.call_args.args[2][0].cells[1]["team"])
            self.assertIsNone(record.call_args.args[4]["locked"][self.game])
            # Agreement on a later kickoff does not reopen an already reconciled lock.
            distribution[self.game]["kickoff"] = kickoff
            view.games[0].nfl["kickoff"] = kickoff
            settle(self.store, cohort, 1, at)
            self.assertEqual(ledger.results(self.store, cohort)[self.game]["lock"], stamp(earlier))
