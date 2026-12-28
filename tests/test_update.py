from contextlib import redirect_stderr, redirect_stdout
import csv
from datetime import timedelta
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from pickem.cli import main
from pickem.decision import decide, simulate
from pickem.domain import DataError, utc
from pickem.providers import ODDS_BASE, SCHEDULE_URL, fetch_odds
from pickem.store import Store
from pickem.update import detect_week, evaluate_slate, odds_receipt, update_lock
from pickem.yahoo import BASE
from test_project import LEAGUE, group, performance


PHI_KICKOFF = utc("2024-09-09T00:00Z")
KC_KICKOFF = utc("2024-09-06T00:00Z")
BUF_KICKOFF = utc("2024-09-07T00:00Z")
FINAL_GROUP = (group().replace(b"<td>Phi</td><td></td>", b"<td class='yspNflPickWin'>Phi</td><td></td>")
               .replace(b"<td>Phi</td><td class='sum'>1", b"<td class='correct'>Phi</td><td class='sum'>2")
               .replace(b"<td>--</td>", b"<td class='incorrect'>GB</td>"))


def spread_only(week=1, late=PHI_KICKOFF, phi_line=2.5, *, early=KC_KICKOFF, middle=BUF_KICKOFF):
    boxes = []
    for fav, dog, line, kickoff in (("KC", "BAL", 3.5, early),
                                    ("BUF", "NYJ", 3, middle),
                                    ("PHI", "GB", phi_line, late)):
        at = kickoff.astimezone(ZoneInfo("America/New_York"))
        meridian = at.strftime("%p").lower()
        when = f"{at:%A, %b %d, %I:%M} {meridian} {at:%Z}"
        boxes.append(f"""<div class='ysf-matchup-dist'><div class='hd'><h4>{when}</h4></div>
            <dl class='favorite'><dd class='team'>@ {fav} (-{line} pts)</dd><dd class='percent'>60%</dd></dl>
            <dl class='underdog'><dd class='team'>{dog} ({line} pts)</dd><dd class='percent'>40%</dd></dl>
            <table><thead><tr><th>{fav}</th><th></th><th>{dog}</th></tr></thead></table></div>""")
    return (f"<link rel='canonical' href='{BASE}/pickem/pickdistribution?type=s&amp;week={week}'>"
            + "".join(boxes)).encode()


def schedule_csv(*, final=False, overlap=False, before_first=False, paired_week_two=False):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(("game_id", "season", "game_type", "week", "gameday", "gametime", "away_team",
                     "home_team", "away_score", "home_score", "result", "total", "spread_line",
                     "total_line", "home_spread_odds", "away_spread_odds", "location"))

    def game(season, week, home, away, kickoff=None, scores=None, line=3, kind="REG"):
        eastern = kickoff.astimezone(ZoneInfo("America/New_York")) if kickoff else None
        values = (*scores, scores[1] - scores[0], sum(scores)) if scores else ("",) * 4
        writer.writerow((f"{season}-{week}-{home}", season, kind, week,
                         eastern.date().isoformat() if eastern else "",
                         eastern.strftime("%H:%M") if eastern else "",
                         away, home, *values, line, 45, -110, -110, "Home"))

    for season in range(2010, 2024):
        for week in range(1, 10):
            game(season, week, "NYJ", "MIA", scores=(20, 17 + week))
    game(2024, 1, "KC", "BAL", KC_KICKOFF, None if before_first else (21, 28), 3.5)
    game(2024, 1, "BUF", "NYJ", BUF_KICKOFF, None if before_first else (21, 24))
    game(2024, 1, "PHI", "GB", PHI_KICKOFF, (17, 21) if final else None, 2.5)
    if paired_week_two:
        game(2024, 2, "KC", "BAL", KC_KICKOFF + timedelta(weeks=1), line=3.5)
        game(2024, 2, "BUF", "NYJ", BUF_KICKOFF + timedelta(weeks=1), line=3)
        game(2024, 2, "PHI", "GB", PHI_KICKOFF + timedelta(weeks=1), line=2.5)
    for week in range(3 if paired_week_two else 2, 19):
        game(2024, week, "NYJ", "MIA", PHI_KICKOFF + timedelta(weeks=week - 1))
    if overlap:
        game(2024, 2, "DEN", "SEA", PHI_KICKOFF - timedelta(days=1))
    for week, kind in enumerate(("WC", "DIV", "CON", "SB"), 19):
        game(2024, week, "NYJ", "MIA", PHI_KICKOFF + timedelta(weeks=week - 1), kind=kind)
    return out.getvalue().encode()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.inbox = self.root / "inbox"
        self.inbox.mkdir()
        self.database = self.root / "synthetic.sqlite"
        self.reports = self.root / "reports"
        self.config = self.root / "example.toml"
        self.config.write_text("""[league]
season = 2024
id = 501
name = "Test Pool"
my_pick_set = 1
participants = 3
regular_weeks = 18
playoff_games = [6, 4, 2, 1]
lock_minutes = 5

[payouts]
weekly = [2200, 1100]
season = [6500, 3000]
""", encoding="utf-8")
        self.clock = utc("2024-09-08T22:00Z")
        self.feed = schedule_csv()
        self.market_empty = False
        self.market_games = [(PHI_KICKOFF, "Philadelphia Eagles", "Green Bay Packers", 2.5)]
        self.calls = []
        self.credentials = {"ODDS_API_KEY": "mock-key-for-tests"}
        self.enterContext(patch("pickem.providers.os", SimpleNamespace(environ=self.credentials)))
        self.enterContext(patch("pickem.update.utc", side_effect=lambda value=None: (
            self.clock if value is None else utc(value)
        )))
        self.enterContext(patch("pickem.providers.read_url", side_effect=self.mock_provider))
        self.network = self.enterContext(patch("pickem.providers.urlopen", side_effect=AssertionError("Network access")))
        self.addCleanup(self.network.assert_not_called)

    def mock_provider(self, url, provider, query=None):
        self.calls.append(provider)
        if url == SCHEDULE_URL:
            return self.feed, self.clock - timedelta(seconds=1), {}
        self.assertEqual(url, ODDS_BASE + "/odds")
        self.assertEqual(query["apiKey"], "mock-key-for-tests")
        self.assertEqual(query["markets"], "spreads")
        events = [] if self.market_empty else [{
            "id": f"{i:032x}", "commence_time": kickoff.isoformat(),
            "home_team": home, "away_team": away,
            "bookmakers": [{"key": "test-book", "markets": [{
                "key": "spreads", "last_update": (self.clock - timedelta(minutes=2)).isoformat(), "outcomes": [
                    {"name": home, "point": -line, "price": 1.83},
                    {"name": away, "point": line, "price": 2.06},
                ],
            }]}],
        } for i, (kickoff, home, away, line) in enumerate(self.market_games)]
        return json.dumps(events).encode(), self.clock - timedelta(seconds=1), {"x-requests-remaining": "42"}

    def save(self, name, raw, age=5):
        path = self.inbox / name
        path.write_bytes(raw)
        seconds = (self.clock - timedelta(minutes=age)).timestamp()
        os.utime(path, (seconds, seconds))
        return path

    def captures(self, *, picks=None, weekly=None, distribution=True):
        paths = [
            self.save("copy - (5).HTML", group() if picks is None else picks),
            self.save("unknown (1).html", performance() if weekly is None else weekly),
        ]
        if distribution:
            paths.append(self.save("saved TAB .htm", spread_only()))
        return paths

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--db", str(self.database), "--config", str(self.config), *args])
        result = out.getvalue() + err.getvalue()
        self.assertNotIn("mock-key-for-tests", result)
        return status, result

    def update(self, *args, status=0, contains=None):
        code, output = self.cli("update", "--simulations", "1000", "--report-dir", str(self.reports), *args)
        self.assertEqual(code, status, output)
        if contains:
            self.assertIn(contains, output)
        return output

    def store(self):
        store = Store(self.database, LEAGUE)
        self.addCleanup(store.db.close)
        return store

    def report_paths(self):
        return sorted(self.reports.glob("*.md"))

    def run_rows(self):
        return self.store().query("SELECT * FROM model_runs ORDER BY id")

    def test_complete_automatic_update_with_arbitrary_names_and_historical_files(self):
        self.captures()
        self.save("archived old file.htm", group(cycle=2), age=2000)
        self.save("unrelated.html", b"<html>not a fixture page</html>")
        output = self.update(contains="week 1 (automatic)")
        self.assertIn("4 imported", output)
        self.assertIn("ignored unrelated.html", output)
        self.assertIn("Schedule: refreshed", output)
        self.assertIn("last reported credits remaining: 42", output)
        [report] = self.report_paths()
        self.assertIn("Decision cutoff", report.read_text())
        [run] = self.run_rows()
        self.assertEqual(run["objective"], "total")
        data = json.loads(run["metadata_json"])
        self.assertEqual(data["mode"], "live")
        self.assertEqual(set(data["source_ids"]), {"group", "distribution", "performance", "schedule"})
        self.assertEqual(len(data["update"]["odds_snapshot_ids"]), 1)
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])
        self.assertIsNone(self.store().latest("performance")["week"])

    def test_explicit_week_bypasses_ambiguous_schedule(self):
        self.feed = schedule_csv(overlap=True)
        self.captures()
        self.update(status=1, contains="schedule windows overlap")
        self.assertEqual(self.calls, ["nflverse"])
        self.update("--week", "1", contains="week 1 (explicit)")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_auto_selects_ready_next_week_before_first_lock(self):
        self.clock = KC_KICKOFF - timedelta(hours=4)
        self.feed = schedule_csv(before_first=True)
        self.market_games.extend([
            (KC_KICKOFF, "Kansas City Chiefs", "Baltimore Ravens", 3.5),
            (BUF_KICKOFF, "Buffalo Bills", "New York Jets", 3),
        ])
        masked = (group(marked=False).replace(b">Bal</td><td>Buf</td>", b">--</td><td>--</td>"))
        self.captures(picks=masked, weekly=performance(points=0))
        self.update(contains="week 1 (automatic)")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_opt_in_tracking_records_then_settles_without_provider_calls(self):
        from pickem.domain import stamp
        from pickem.strategy_store import cohorts, results

        def clock(value=None):
            return self.clock if value is None else utc(value)

        for module in ("store", "strategy", "strategy_store"):
            self.enterContext(patch(f"pickem.{module}.utc", side_effect=clock))
            if module != "store":
                self.enterContext(patch(f"pickem.{module}.stamp", side_effect=lambda value=None: stamp(clock(value))))
        self.clock = KC_KICKOFF - timedelta(hours=4)
        self.feed = schedule_csv(before_first=True)
        self.market_games.extend([
            (KC_KICKOFF, "Kansas City Chiefs", "Baltimore Ravens", 3.5),
            (BUF_KICKOFF, "Buffalo Bills", "New York Jets", 3),
        ])
        masked = group(marked=False).replace(b">Bal</td><td>Buf</td>", b">--</td><td>--</td>")
        self.captures(picks=masked, weekly=performance(points=0))
        code, output = self.cli("strategy", "enroll", "--start-week", "1", "--confirm-prizes",
                                "--optimization-simulations", "1000")
        self.assertEqual(code, 0, output)
        with patch("pickem.strategy.generate", side_effect=OSError("synthetic tracker interruption")):
            self.update(contains="Prospective tracking incomplete")
        self.assertTrue(any(report.read_text().startswith("# Week 1 decision report")
                            for report in self.reports.glob("*.md")))
        self.update(contains="recorded 21 new decisions")
        store = self.store()
        [cohort] = cohorts(store)
        self.assertEqual(self.clock.isoformat(timespec="microseconds"), cohort["started_at"])
        self.assertEqual(len(store.query("SELECT * FROM strategy_picks")), 21)
        self.update(contains="recorded 0 new decisions")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])
        self.clock = PHI_KICKOFF + timedelta(hours=5)
        self.feed = schedule_csv(final=True)
        self.captures(picks=FINAL_GROUP, weekly=performance(points=2))
        paths = list(self.inbox.glob("*"))
        self.assertEqual(self.cli("ingest", "--file-mtime", *(str(path) for path in paths))[0], 0)
        self.assertEqual(self.cli("schedule", "fetch")[0], 0)
        previous_calls = list(self.calls)
        args = ("strategy", "settle", "--through", "1", "--report-dir", str(self.reports))
        self.assertEqual(self.cli(*args)[0], 0)
        self.clock += timedelta(seconds=1)
        self.assertEqual(self.cli(*args)[0], 0)
        self.assertEqual(self.calls, previous_calls)
        self.assertEqual(len(store.query("SELECT * FROM strategy_frozen")), 21)
        self.assertEqual(len(store.query("SELECT * FROM strategy_results")), 3)
        self.assertTrue(all(row["status"] == "confirmed" for row in results(store, cohort).values()))
        reports = list(self.reports.glob("prospective-*.md"))
        self.assertTrue(any("| 1 | actual | 2 | 2" in report.read_text() for report in reports))

    def test_pinned_pair_reuses_decisions_after_report_failure(self):
        self.exercise_pinned_pair()

    def test_archived_v050_pair_generates_and_reuses_both_policies(self):
        from pickem.policy_archive import PAIRED
        self.exercise_pinned_pair(PAIRED)

    def test_archived_v060_pair_generates_and_reuses_both_policies(self):
        from pickem.policy_archive import APPLICATION
        self.exercise_pinned_pair(APPLICATION)

    def test_archived_v080_pair_generates_and_reuses_both_policies(self):
        from pickem.policy_archive import V08
        self.exercise_pinned_pair(V08)

    def exercise_pinned_pair(self, archived_version=None):
        from pickem.domain import stamp
        from pickem.policy_archive import ORIGINAL, archived_policy
        from pickem.strategy import POLICIES, implementation_version
        from pickem.strategy_report import markdown
        from pickem.strategy_store import cohorts, pick_history, versions

        old = archived_policy(ORIGINAL)
        native = archived_version or implementation_version()
        generator = archived_policy(archived_version) if archived_version else None

        def clock(value=None):
            return self.clock if value is None else utc(value)

        extra = (generator.__name__, generator.ledger.__name__) if generator else ()
        for module in ("pickem.store", "pickem.strategy", "pickem.strategy_store", old.__name__, old.ledger.__name__, *extra):
            self.enterContext(patch(f"{module}.utc", side_effect=clock))
            if module != "pickem.store":
                self.enterContext(patch(f"{module}.stamp", side_effect=lambda value=None: stamp(clock(value))))
        self.clock = KC_KICKOFF - timedelta(hours=4)
        self.feed = schedule_csv(before_first=True, paired_week_two=True)
        self.market_games.extend([
            (KC_KICKOFF, "Kansas City Chiefs", "Baltimore Ravens", 3.5),
            (BUF_KICKOFF, "Buffalo Bills", "New York Jets", 3),
        ])
        self.captures(picks=group(marked=False).replace(b">Bal</td><td>Buf</td>", b">--</td><td>--</td>"),
                      weekly=performance(points=0))
        with patch("pickem.strategy.implementation_version", return_value=ORIGINAL):
            code, output = self.cli("strategy", "enroll", "--start-week", "1", "--confirm-prizes",
                                    "--optimization-simulations", "1000")
        self.assertEqual(code, 0, output)
        self.update("--week", "1", contains="Prospective cohort 1 recorded 21 new decisions")

        week = timedelta(weeks=1)
        self.clock += week
        self.feed = schedule_csv(final=True, paired_week_two=True)
        self.market_games = [(kickoff + week, home, away, spread) for kickoff, home, away, spread in self.market_games]
        self.save("week-one-final.html", FINAL_GROUP)
        self.captures(picks=group(marked=False, cycle=2).replace(b">Bal</td><td>Buf</td>", b">--</td><td>--</td>"),
                      weekly=performance(points=2), distribution=False)
        self.save("saved TAB .htm", spread_only(2, PHI_KICKOFF + week, early=KC_KICKOFF + week, middle=BUF_KICKOFF + week))
        with patch("pickem.strategy.implementation_version", return_value=native):
            code, output = self.cli("strategy", "enroll", "--start-week", "2", "--compare-from", "1", "--confirm-prizes")
        self.assertEqual(code, 0, output)

        def interrupted_report(store, cohort, through, cutoff):
            if cohort["id"] == 2:
                raise KeyError("highest cover")
            return markdown(store, cohort, through, cutoff)

        with patch("pickem.strategy_report.markdown", side_effect=interrupted_report):
            self.update("--week", "2", contains="Prospective tracking incomplete: 'highest cover'")
        store = self.store()
        original, pair = cohorts(store)
        self.assertEqual([original["code_version"], pair["code_version"]], [ORIGINAL, native])
        self.assertEqual([row["policy"] for row in versions(store, original)], list(POLICIES))
        self.assertEqual([row["policy"] for row in versions(store, pair)], ["optimizer", "opponent challenger"])
        self.assertEqual(pair["opening_points"], 2)
        self.assertFalse(list(self.reports.glob("prospective-*-cohort2-*.md")))
        prior = pick_history(store, pair, 2)
        self.assertEqual(len(prior), 6)
        self.assertTrue(all(row["status"] == "eligible" and row["inputs"]["prior"] == 2 for row in prior))

        self.clock += timedelta(seconds=1)
        previous_calls = list(self.calls)
        output = self.update("--week", "2", contains="Prospective cohort 2 recorded 0 new decisions")
        self.assertIn("Prospective cohort 1 recorded 0 new decisions", output)
        self.assertNotIn("Prospective tracking incomplete", output)
        self.assertEqual(self.calls, previous_calls)
        self.assertEqual(pick_history(store, pair, 2), prior)
        [path] = self.reports.glob("prospective-*-cohort2-*.md")
        report = path.read_text()
        self.assertIn("| opponent challenger | 3 | 3 |", report)
        self.assertIn("| opponent challenger | optimizer | 0 | 0 | 0 | 0 |", report)
        self.assertIn("| optimizer | actual | 0 | 0 | 0 | 0 |", report)
        self.assertNotIn("highest cover", report)
        original_reports = list(self.reports.glob("prospective-*-cohort1-*.md"))
        self.assertTrue(any("| national majority | highest cover |" in p.read_text() for p in original_reports))

    def test_auto_detection_normalizes_playoff_period(self):
        first_playoff_kickoff = PHI_KICKOFF + timedelta(weeks=18)
        self.clock = first_playoff_kickoff + timedelta(minutes=1)
        self.save("playoff-capture.html", group(cycle=19))
        self.update(status=1, contains="week 19 (automatic)")
        schedule = self.store().latest("schedule")
        self.assertEqual(detect_week(self.store(), schedule, self.clock), 19)
        self.assertEqual(self.calls, ["nflverse"])

    def test_missing_and_stale_yahoo_inputs_block_odds(self):
        self.captures(distribution=False)
        self.update("--week", "1", status=1, contains="Spread Only Pick Distribution is missing")
        self.save("stale.htm", spread_only(), age=1450)
        self.update("--week", "1", status=1, contains="Spread Only Pick Distribution is stale")
        self.assertEqual(self.calls, ["nflverse"])
        self.assertEqual(self.report_paths(), [])

    def test_same_time_conflicting_yahoo_captures_block_odds(self):
        self.captures()
        self.save("competing.htm", performance(points=2))
        self.update(status=1, contains="conflicting captures")
        self.assertEqual(self.calls, ["nflverse"])

    def test_reprocessing_and_identical_content_new_capture(self):
        group_file, *_ = self.captures()
        self.update()
        self.update(contains="0 imported, 3 already recorded")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])
        original = self.store().latest("group", 1)
        same = self.save("new - duplicate (7).html", group_file.read_bytes(), age=1)
        self.update(contains="1 imported")
        updated = self.store().latest("group", 1)
        self.assertEqual(original["sha256"], updated["sha256"])
        self.assertNotEqual(original["id"], updated["id"])
        self.assertTrue(same.is_file())
        self.assertEqual(len(self.run_rows()), 2)
        self.assertEqual(len(self.report_paths()), 2)
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_archive_copy_does_not_create_a_new_observation(self):
        self.captures()
        self.update()
        snapshot = self.store().latest("group", 1)
        archive = self.root / snapshot["archive_path"]
        self.save(archive.name, archive.read_bytes(), age=0)
        self.update(contains="ignored archived capture")
        self.assertEqual(self.store().latest("group", 1)["id"], snapshot["id"])
        self.assertEqual(len(self.run_rows()), 1)

    def test_forced_capture_preserves_report_and_run(self):
        self.captures()
        self.update()
        [old_path] = self.report_paths()
        original = old_path.read_bytes()
        self.clock += timedelta(minutes=3)
        self.update("--force-odds-refresh", contains="captured snapshot")
        self.assertEqual(self.calls, ["nflverse", "The Odds API", "The Odds API"])
        self.assertEqual(old_path.read_bytes(), original)
        self.assertEqual(len(self.report_paths()), 2)
        self.assertEqual(len(self.run_rows()), 2)

    def test_configurable_freshness(self):
        self.captures()
        self.update()
        self.clock += timedelta(minutes=15)
        self.update("--odds-max-age-minutes", "10", contains="captured snapshot")
        self.assertEqual(self.calls, ["nflverse", "The Odds API", "The Odds API"])

    def test_opponent_tracking_and_explicit_challenger_preserve_update_workflow(self):
        from pickem.opponent_ledger import installed
        from pickem.domain import stamp

        self.enterContext(patch("pickem.store.utc", side_effect=lambda value=None:
                                self.clock if value is None else utc(value)))
        self.enterContext(patch("pickem.opponent_ledger.stamp", side_effect=lambda value=None:
                                stamp(self.clock if value is None else value)))
        self.captures()
        code, output = self.cli("opponents", "enable")
        self.assertEqual(code, 0, output)
        self.assertTrue(installed(self.store()))
        self.update(contains="Opponent forecasts for 1 editable game: 1 recorded, 0 reused")
        self.assertTrue(list(self.reports.glob("opponents-rivals-*.md")))
        self.clock += timedelta(minutes=2)
        self.update("--opponent-model", "pooled-history")
        output = self.update("--opponent-model", "pooled-history", contains="Optimization: reused run")
        self.assertIn("no new forecasts needed. Reused eligible forecasts for the editable game.", output)
        models = [json.loads(row["metadata_json"])["opponent_model"] for row in self.run_rows()]
        self.assertEqual([model["name"] for model in models], ["legacy", "pooled-history"])
        self.assertIn("legacy until two prior periods", models[1]["fallback"])
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])
        [forecast] = self.store().query("SELECT * FROM opponent_forecasts")
        predictions = json.loads(forecast["payload"])["predictions"]
        self.assertEqual(len(predictions), LEAGUE.participants - 1)
        self.assertTrue(all({"legacy", "pooled-history", "submission"} <= picks.keys()
                            for picks in predictions.values()))
        self.assertLessEqual(forecast["cutoff"], forecast["recorded_at"])
        self.assertLess(forecast["recorded_at"], forecast["lock_at"])

    def test_opponent_tracking_reports_missing_forecast_when_lock_cannot_be_validated(self):
        self.enterContext(patch("pickem.store.utc", side_effect=lambda value=None:
                                self.clock if value is None else utc(value)))
        self.captures()
        self.assertEqual(self.cli("opponents", "enable")[0], 0)
        with patch("pickem.opponent_forecast.deadlines", return_value={}):
            output = self.update(contains="1 without an eligible forecast")
        self.assertNotIn("no new forecasts needed", output)
        self.assertFalse(self.store().query("SELECT * FROM opponent_forecasts"))

    def test_search_settings_separate_runs_and_preserve_independent_evaluation(self):
        self.captures()
        with patch("pickem.decision.simulate", wraps=simulate) as sampler:
            self.update("--optimization-simulations", "1100", "--simulations", "1400", "--seed", "25")
        self.assertEqual([(call.args[-2:], call.kwargs.get("stress", 0)) for call in sampler.call_args_list],
                         [((1100, 25), 0), ((1400, 26), 0), ((1400, 26), -1), ((1400, 26), 1)])
        self.update("--optimization-simulations", "1100", "--simulations", "1400", "--seed", "25",
                    contains="Optimization: reused run")
        self.update("--optimization-simulations", "1100", "--simulations", "1400", "--seed", "25",
                    "--search", "coordinate")
        self.update("--optimization-simulations", "1100", "--simulations", "1600", "--seed", "25")
        records = [json.loads(row["metadata_json"]) for row in self.run_rows()]
        self.assertEqual([r["search"] for r in records], ["exhaustive", "multi-start coordinate search", "exhaustive"])
        self.assertEqual([r["search_configuration"]["method"] for r in records], ["auto", "coordinate", "auto"])
        self.assertEqual([r["search_simulations"] for r in records], [1100] * 3)
        self.assertEqual([r["simulations"] for r in records], [1400, 1400, 1600])
        picks = [json.loads(row[0])["chosen"] for row in self.store().query(
            "SELECT report_json FROM model_games ORDER BY run_id")]
        self.assertEqual(picks[0], picks[2])
        self.assertIn("Paired benchmark diagnostics", self.report_paths()[0].read_text())
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_fixed_seed_recomputes_the_same_decision(self):
        self.captures()
        self.update()
        store = self.store()
        args = (store, 1, "total", 1000, 77)
        kwargs = {"search": "exhaustive", "optimization_simulations": 1000, "as_of": self.clock.isoformat()}
        first, first_games = decide(*args, **kwargs)
        second, second_games = decide(*args, **kwargs)
        for decision in (first, second):
            decision.pop("optimization_seconds")
            for field in ("optimization_seconds", "validation_seconds", "evaluation_seconds"):
                decision["optimization"].pop(field)
        self.assertEqual(first, second)
        self.assertEqual(first_games, second_games)

    def test_consolidated_recovery_and_deterministic_replay(self):
        self.captures()
        args = ("--optimization-mode", "consolidated", "--optimization-simulations", "1100",
                "--validation-simulations", "1200", "--simulations", "1300", "--seed", "55")
        def interrupt(*common, **options):
            if common[-1] == 58:
                raise OSError("Interrupted validation")
            return simulate(*common, **options)
        with patch("pickem.decision.simulate", side_effect=interrupt):
            self.update(*args, status=1, contains="Interrupted validation")
        self.assertEqual(self.run_rows(), [])
        self.assertEqual(self.report_paths(), [])
        self.update(*args)
        with patch("pickem.decision.simulate", side_effect=AssertionError):
            self.update(*args, contains="reused run")
        [run] = self.run_rows()
        saved = json.loads(run["metadata_json"])["optimization"]
        repeated, _ = decide(self.store(), 1, "total", 1300, 55, as_of=self.clock.isoformat(),
                             optimization_mode="consolidated", optimization_simulations=1100,
                             validation_simulations=1200)
        for settings in (saved, repeated["optimization"]):
            for key in ("optimization_seconds", "validation_seconds", "evaluation_seconds"):
                settings.pop(key)
        self.assertEqual(saved, repeated["optimization"])
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_invalid_consolidation_fails_before_metered_request(self):
        self.captures()
        self.update("--optimization-mode", "consolidated", "--objective", "weekly-first",
                    status=1, contains="requires the total objective")
        self.update("--optimization-mode", "consolidated", "--search", "coordinate",
                    status=1, contains="requires exhaustive search")
        self.assertEqual(self.calls, ["nflverse"])
        self.assertEqual(self.run_rows(), [])

    def test_decide_consolidated_json_records_requested_and_effective_settings(self):
        self.captures()
        self.update("--optimization-simulations", "1000")
        code, output = self.cli("decide", "--week", "1", "--as-of", self.clock.isoformat(), "--json",
                                "--search", "exhaustive", "--optimization-mode", "consolidated",
                                "--optimization-simulations", "1000", "--candidates", "2",
                                "--validation-simulations", "1200", "--simulations", "1400")
        self.assertEqual(code, 0, output)
        record = json.loads(self.run_rows()[-1]["metadata_json"])
        self.assertEqual(record["search_configuration"]["candidates"], 2)
        diagnostics = record["optimization"]
        self.assertEqual(diagnostics["effective_search"], "exhaustive")
        self.assertEqual(diagnostics["effective_mode"], "consolidated")
        self.assertEqual(diagnostics["validation_draws"], 1200)
        self.assertEqual(diagnostics["evaluation_draws"], 1400)
        self.assertEqual(diagnostics["retained"], 2)
        self.assertAlmostEqual(diagnostics["candidates"][diagnostics["selected_rank"] - 1]["final"],
                               record["selected_metrics"]["total_ev"])

    def test_forced_identical_capture_keeps_resolved_request_record(self):
        self.captures()
        self.update()
        self.update("--force-odds-refresh", contains="captured snapshot")
        [receipt_path] = self.root.glob("*.update-odds-*.json")
        store = self.store()
        receipt, snapshot = odds_receipt(store, receipt_path)
        self.assertEqual(receipt["snapshot_id"], snapshot["id"])
        self.assertEqual(len(store.query("SELECT id FROM snapshots WHERE kind='odds'")), 1)
        self.assertEqual(len(self.run_rows()), 1)

    def test_missing_credential_only_matters_when_capturing(self):
        self.captures()
        with patch.dict(self.credentials, clear=True):
            self.update(status=1, contains="Set ODDS_API_KEY")
        self.assertEqual(self.calls, ["nflverse"])
        self.assertEqual(list(self.root.glob("*.update-odds-*.json")), [])
        self.update()
        with patch.dict(self.credentials, clear=True):
            self.update(contains="Optimization: reused run")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_schedule_provider_failure_keeps_imports_and_can_retry(self):
        self.captures()
        with patch("pickem.update.fetch_schedule", side_effect=DataError("Synthetic provider failure")):
            self.update(status=1, contains="Synthetic provider failure")
        self.assertEqual(len(self.store().query("SELECT id FROM snapshots")), 3)
        self.assertEqual(self.report_paths(), [])
        self.update(contains="0 imported, 3 already recorded")

    def test_expired_schedule_is_refreshed(self):
        self.captures()
        self.update()
        self.clock += timedelta(hours=25)
        self.captures()
        self.feed = schedule_csv(final=True)
        self.update(status=1, contains="Schedule: refreshed")
        self.assertEqual(self.calls, ["nflverse", "The Odds API", "nflverse"])

    def test_uncertain_odds_attempt_requires_explicit_retry(self):
        self.captures()
        with patch("pickem.update.fetch_odds", side_effect=DataError("Synthetic odds provider failure")) as fetch:
            self.update(status=1, contains="Synthetic odds provider failure")
            self.update(status=1, contains="may have consumed credits")
            fetch.assert_called_once()
        self.assertEqual(self.report_paths(), [])
        self.update("--force-odds-refresh", contains="captured snapshot")

    def test_interruption_after_committed_odds_reuses_snapshot(self):
        self.captures()

        def interrupt(*args, **kwargs):
            fetch_odds(*args, **kwargs)
            raise KeyboardInterrupt

        with patch("pickem.update.fetch_odds", side_effect=interrupt):
            self.update(status=130, contains="Stopped")
        self.assertEqual(len(self.store().query("SELECT id FROM snapshots WHERE kind='odds'")), 1)
        self.assertEqual(self.report_paths(), [])
        self.update(contains="Odds: reused")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_incomplete_capture_does_not_repeat_automatically(self):
        self.captures()
        self.market_empty = True
        self.update(status=1, contains="No eligible paired pregame odds after capture/reuse")
        self.update(status=1, contains="reused recent capture")
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])
        self.assertEqual(self.report_paths(), [])

    def test_fatal_line_conflict_prevents_request(self):
        self.captures(distribution=False)
        self.save("same-page title (3).html", spread_only(phi_line=1.5))
        self.update(status=1, contains="Yahoo distribution lines disagree")
        self.assertEqual(self.calls, ["nflverse"])
        self.assertEqual(self.report_paths(), [])

    def test_group_leads_weekly_performance_with_warning(self):
        self.captures(weekly=performance(points=0))
        self.update(contains="Group Picks and Weekly Performance differ")
        [report] = self.report_paths()
        self.assertIn("Group Picks and Weekly Performance differ", report.read_text())
        [run] = self.run_rows()
        data = json.loads(run["metadata_json"])
        self.assertEqual(data["weekly_points"], 1)
        self.assertEqual(data["prior_points"], 0)
        self.assertEqual(data["cumulative_points"], 1)
        self.assertEqual(data["game_state_counts"], {"graded": 1, "push": 1, "upcoming": 1})

    def test_optimization_and_report_failures_are_recoverable(self):
        self.captures()
        with patch("pickem.update.evaluate_slate", side_effect=DataError("Synthetic optimizer failure")):
            self.update(status=1, contains="Synthetic optimizer failure")
        self.assertEqual(self.run_rows(), [])
        with patch("pickem.update.decision_markdown", side_effect=OSError("Synthetic report failure")):
            self.update(status=1, contains="Synthetic report failure")
        self.assertEqual(len(self.run_rows()), 1)
        self.assertEqual(self.report_paths(), [])
        with patch("pickem.update.evaluate_slate", side_effect=AssertionError("Repeated optimization")):
            self.update(contains="Optimization: reused run")
        self.assertEqual(len(self.run_rows()), 1)
        self.assertEqual(len(self.report_paths()), 1)
        self.assertEqual(self.calls, ["nflverse", "The Odds API"])

    def test_game_lock_during_optimization_prevents_publication(self):
        self.captures()

        def finish_late(*args, **kwargs):
            result = evaluate_slate(*args, **kwargs)
            self.clock = PHI_KICKOFF
            return result

        with patch("pickem.update.evaluate_slate", side_effect=finish_late):
            self.update(status=1, contains="locked during evaluation")
        self.assertEqual(self.run_rows(), [])
        self.assertEqual(self.report_paths(), [])

    def test_no_editable_games_skips_odds_even_when_forced(self):
        self.clock = PHI_KICKOFF + timedelta(hours=5)
        self.feed = schedule_csv(final=True)
        self.captures(picks=FINAL_GROUP, weekly=performance(points=2))
        self.update("--force-odds-refresh", contains="no remaining editable games")
        self.assertEqual(self.calls, ["nflverse"])
        self.assertEqual(self.report_paths(), [])
        self.assertEqual(self.run_rows(), [])

    def test_concurrent_update_is_rejected_before_provider_request(self):
        self.captures()
        with update_lock(self.database):
            self.update(status=1, contains="Another update is running")
        self.assertEqual(self.calls, [])

    def test_individual_cli_commands_still_work(self):
        paths = self.captures()
        code, output = self.cli("ingest", "--file-mtime", *(str(path) for path in paths))
        self.assertEqual(code, 0, output)
        self.assertIn("Imported group", output)
        for arguments, expected in [
            (["schedule", "fetch"], "Imported nflverse schedule"),
            (["odds", "capture"], "42 credits remaining"),
            (["week", "1", "--as-of", self.clock.isoformat()], "Yahoo weekly points 1"),
            (["audit", "--through", "1", "--json"], '"active_week": 1'),
            (["decide", "--week", "1", "--as-of", self.clock.isoformat(), "--objective", "accuracy",
              "--simulations", "1000", "--json"], '"mode": "replay"'),
            (["score-runs"], "[]"),
        ]:
            with self.subTest(arguments=arguments):
                status, output = self.cli(*arguments)
                self.assertEqual(status, 0, output)
                self.assertIn(expected, output)
