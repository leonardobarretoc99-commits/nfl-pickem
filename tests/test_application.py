"""Only synthetic exports, temporary stores, in-process providers and fake SMTP."""
import copy
from dataclasses import replace
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from lxml import html
import numpy as np

from pickem import analytics, dashboard, notifications, profiles, scheduler
from pickem.demo import demo
from pickem.domain import DataError, stamp, utc
from pickem.journal import journal
from pickem.policy_archive import PAIRED, ORIGINAL, archived_policy
from pickem.simulate import Scenarios, rank_prob
from pickem.target import restore
from pickem.yahoo import BASE
from test_project import LEAGUE, group, performance
import test_update as fixture


class ProfileTests(unittest.TestCase):
    def test_monitoring_publication_and_cleanup(self):
        profile = self.before_first()
        root = profile.reports
        self.assertEqual(self.cli("run","--dry-run")[0],0)
        index = root/"latest/index.html"
        original = index.read_bytes()
        tables = root/"latest/opponents-tables.md"
        self.assertFalse(tables.exists())
        with patch("pickem.update.run_update",side_effect=AssertionError), \
             patch("pickem.notifications.deliver",side_effect=AssertionError), \
             patch("pickem.analytics.build",side_effect=AssertionError):
            code,out = self.cli("opponents","report","--markdown","--csv","--opponent","Entry B",
                                "--opponent","entry c","--through","1","--league-spectrum")
            self.assertEqual(code,0,out)
            self.assertEqual(tables.read_text(),out)
            self.assertIn("C · Entry B",out)
            self.assertIn("C · Entry C",out)
            self.assertIn("D · League",out)
            self.assertIn("hidden",(root/"latest/opponents.csv").read_text())
            self.assertIn("C · Entry B",(root/"latest/opponents-graphs.html").read_text())
            self.assertEqual(index.read_bytes(),original)
            self.assertEqual(self.cli("opponents","report")[0],0)
            self.assertNotIn("C · Entry B",tables.read_text())
            self.assertFalse((root/"latest/opponents.csv").exists())
        saved = tables.read_bytes()
        with patch("pickem.opponent_workflow.rival_markdown",side_effect=ValueError("incomplete")):
            self.assertEqual(self.cli("run","--dry-run")[0],1)
        self.assertEqual(index.read_bytes(),original)
        self.assertEqual(self.cli("run","--dry-run")[0],0)
        self.assertEqual(tables.read_bytes(),saved)
        self.assertEqual(self.cli("report","--revision","1")[0],0)
        archive = root/"1"
        target = archive/"targets/demo/result.json"
        target.parent.mkdir(parents=True)
        target.write_text("evidence")
        (archive/"unknown.md").write_text("keep")
        self.assertIn("Would remove",self.cli("cleanup")[1])
        self.assertTrue((archive/"index.html").exists())
        self.assertEqual(self.cli("cleanup","--apply")[0],0)
        self.assertFalse((archive/"index.html").exists())
        self.assertEqual(target.read_text(),"evidence")
        self.assertTrue((archive/"unknown.md").exists())
        self.assertEqual(self.cli("report","--revision","1")[0],0)
        self.assertTrue((archive/"index.html").exists())
        self.assertEqual(self.cli("target","--revision","1","--opponent","Entry B")[0],0)
        self.assertEqual(len(self.calls),2)

    setUp = fixture.UpdateTests.setUp
    save = fixture.UpdateTests.save
    captures = fixture.UpdateTests.captures
    mock_provider = fixture.UpdateTests.mock_provider
    cli = fixture.UpdateTests.cli

    def configure(self, name="default", answers=None, expect=0):
        self.enterContext(patch.dict(os.environ, {"PICKEM_HOME": str(self.root / "profiles")}))
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return test.clock.astimezone(tz)

        self.enterContext(patch("pickem.domain.datetime", Clock))
        with patch(
            "builtins.input",
            side_effect=answers
            or [BASE + "/pickem/501", "2024", "Test Pool", "1", "yes", "2200,1100", "6500,3000", "", "", ""],
        ):
            code, out = self.cli("setup", "--profile", name, "--inbox", str(self.inbox))
        self.assertEqual(code, expect, out)
        if not expect:
            return profiles.load_profile(name)
        return out

    def before_first(self):
        self.clock = fixture.KC_KICKOFF - timedelta(minutes=34)
        self.feed = fixture.schedule_csv(before_first=True)
        self.market_games.extend(
            [
                (fixture.KC_KICKOFF, "Kansas City Chiefs", "Baltimore Ravens", 3.5),
                (fixture.BUF_KICKOFF, "Buffalo Bills", "New York Jets", 3),
            ]
        )
        self.captures(
            picks=group(False).replace(b">Bal</td><td>Buf</td>", b">--</td><td>--</td>"),
            weekly=performance(0),
        )
        return self.configure()

    def test_name_roster_and_own_entry_discovery(self):
        self.save(
            "g.html",
            b"""<div class="group-header"><h1>Frost <em>Group ID# 501</em></h1></div>
        <div id="ysf-gamenav-mypicksgroups"><a href="/pickem/501/2">Mine</a></div>"""
            + group(),
        )
        lid, name, roster, own = profiles.discover(BASE + "/pickem/501/grouppicks", self.inbox)
        self.assertEqual((lid, name, len(roster), own), (501, "Frost", 3, 2))
        with self.assertRaises(DataError):
            profiles.discover("https://example.invalid/pickem/501", self.inbox)

    def test_unsupported_rules(self):
        self.captures()
        self.assertIn(
            "Unsupported", self.configure(answers=[BASE + "/pickem/501", "2024", "Test", "1", "no"], expect=1)
        )

    def test_expired_login_blocks_stale_fallback(self):
        self.captures()
        p = self.configure()
        self.save("fail.html", b'<form action="https://login.yahoo.com"><input type=password></form>')
        code, out = self.cli("run", "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("sign-in", out)
        self.assertEqual(self.calls, [])
        with journal(p.folder, p.identity) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT count(*) FROM captures WHERE status='rejected'").fetchone()[0], 1
            )

    def test_mismatch_and_roster_change(self):
        self.captures()
        self.configure()
        self.save("replacement.html", group().replace(b"/501/3", b"/501/4"))
        self.assertEqual(self.cli("run")[0], 1)
        self.assertEqual(self.calls, [])
        self.save("replacement.html", group().replace(b"/501/", b"/502/"))
        self.assertEqual(self.cli("run")[0], 1)

    def test_history_has_separate_acquisition_clock(self):
        self.captures()
        p = self.configure()
        with sqlite3.connect(p.database) as db:
            rows = db.execute("SELECT acquired_at,observed_at,url,sha256 FROM snapshots").fetchall()
            self.assertEqual(len(rows), 3)
            for acquired, seen, url, sha in rows:
                self.assertEqual(utc(acquired), self.clock)
                self.assertEqual(utc(seen), self.clock - timedelta(minutes=5))
                self.assertTrue(url.startswith(BASE))
                self.assertTrue((p.database.parent / "raw" / (sha + ".html")).exists())

    def test_two_leagues_and_isolation(self):
        self.captures()
        a = self.configure()
        self.inbox = self.root / "second"
        self.inbox.mkdir()
        for name, raw in (("group", group()), ("performance", performance())):
            doc = html.fromstring(raw.replace(b"/501/", b"/802/"))
            for row in doc.xpath('//tr[.//a[@href="/pickem/802/3"]]'):
                row.drop_tree()
            self.save(
                name + ".htm", html.tostring(doc).replace(b"/802/1", b"/802/6").replace(b"/802/2", b"/802/7")
            )
        b = self.configure("second", [BASE + "/pickem/802", "2024", "Two", "1", "yes", "", "50", "", "", ""])
        self.assertEqual(
            (b.league.participants, b.roster, b.league.final, b.league.weekly), (2, {6, 7}, (50, 0), (0, 0))
        )
        with self.assertRaises(DataError):
            profiles.check_database(b.database, a.league)
        with self.assertRaises(DataError):
            with journal(b.folder, a.identity):
                pass
        self.assertNotEqual(a.reports, b.reports)

    def test_register_existing_keeps_snapshots_and_backs_up(self):
        self.captures()
        self.assertEqual(self.cli("ingest", str(self.inbox), "--file-mtime")[0], 0)
        self.enterContext(patch.dict(os.environ, {"PICKEM_HOME": str(self.root / "profiles")}))
        with patch("builtins.input", side_effect=["", "", ""]):
            code, out = self.cli("setup", "--existing", str(self.database), "--league", str(self.config))
        self.assertEqual(code, 0, out)
        self.assertTrue(list(self.root.glob("*.before-setup-*")))
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots").fetchone()[0], 3)

    def test_tiebreakers_combined_capture_reuse_and_offline(self):
        p = self.before_first()
        path = p.folder / "tiebreakers.json"
        specs = [dict(home="KC", away="BAL", lock=stamp(self.clock+timedelta(minutes=9))),
                 dict(home="BUF", away="NYJ", lock=stamp(fixture.BUF_KICKOFF))]
        path.write_text(json.dumps(dict(season=2024, weeks={"1":specs})))

        def feed(url, provider, query=None):
            if query is None:
                return self.mock_provider(url,provider)
            self.assertEqual(query["markets"], "spreads,totals")
            raw, at, quota = self.mock_provider(url,provider,dict(query,markets="spreads"))
            events = json.loads(raw)
            for event in events:
                event["bookmakers"][0]["markets"].append(dict(
                    key="totals",last_update=stamp(at),outcomes=[
                        dict(name=side,point=43,price=2) for side in ("Over","Under")]))
            return json.dumps(events).encode(),at,quota

        # Allow both over and under within each cover stratum.
        lines = self.feed.decode().splitlines()
        for i in range(1,127):
            fields = lines[i].split(",")
            away = 16 + i//9
            home = away + i%9
            fields[8:12] = map(str, (away,home,home-away,home+away))
            lines[i] = ",".join(fields)
        self.feed = ("\n".join(lines)+"\n").encode()
        with patch("pickem.providers.read_url",side_effect=feed):
            for _ in range(2):
                code,out = self.cli("run","--dry-run")
                self.assertEqual(code,0,out)
        with journal(p.folder,p.identity) as db:
            saved, = db.execute("SELECT data FROM reports").fetchall()
            data = json.loads(saved[0])
        t = data["tiebreakers"]
        self.assertIn("highest", t["teams"])
        self.assertEqual(len(t["teams"]["lowest"]), 6)
        self.assertEqual([g.get("use") for g in t["games"]],["B3","B3"])
        self.assertNotEqual(t["games"][0]["lock"],t["games"][1]["lock"])
        self.assertIn('type="radio"',(p.reports/"latest"/"index.html").read_text())
        with patch("pickem.analytics.simulate",side_effect=AssertionError):
            code,out = self.cli("report","--markdown")
            self.assertEqual(code,0,out)
            self.assertIn("Yahoo tiebreakers",out)
            self.assertIn("B3 Competitive",out)
            self.assertNotIn("mock-key",out)
        path.unlink()
        self.assertEqual(self.cli("run","--dry-run")[0],0)
        with journal(p.folder,p.identity) as db:
            new = json.loads(db.execute("SELECT data FROM reports ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual([g["home"] for g in new["tiebreakers"]["games"]], ["PHI","BUF"])
        self.assertEqual(data["games"],new["games"])
        self.assertEqual(data["metrics"],new["metrics"])
        self.assertEqual(len(self.calls),2)

    def test_prelock_retries_and_offline_render(self):
        p = self.before_first()
        for i in range(2):
            code, out = self.cli("run", "--dry-run")
            self.assertEqual(code, 0, out)
            self.clock += timedelta(seconds=1)
        with journal(p.folder, p.identity) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE status='ok'").fetchone()[0], 2)
            d = json.loads(db.execute("SELECT data FROM reports").fetchone()[0])
            self.assertEqual(len(d["history"]), 1)
            self.assertTrue(all(g["forecast"] for g in d["games"]))
            self.assertEqual(d["position"]["remaining"], 3)
        self.assertTrue((p.reports / "latest" / "email-reminder.html").exists())
        self.assertEqual(self.cli("report", "--preview")[0], 0)
        self.assertEqual(len(self.calls), 2)

    def test_consolidated_preferences_replay_and_offline_exports(self):
        profile = self.before_first()
        settings = profile.folder / "preferences.json"
        original = dict(profile.settings, recipients=["operator@example.org"], alerts=["weekly"])
        settings.write_text(json.dumps(original))
        with patch("builtins.input", side_effect=AssertionError):
            code, out = self.cli("setup", "--preferences", "--optimization-mode", "consolidated",
                                 "--optimization-simulations", "1100", "--validation-simulations", "1200",
                                 "--simulations", "1400")
        self.assertEqual(code, 0, out)
        stored = json.loads(settings.read_text())
        self.assertEqual(stored["recipients"], original["recipients"])
        self.assertEqual(stored["alerts"], original["alerts"])
        for flags in ((), ("--candidates", "3"), ("--validation-simulations", "1500"),
                      ("--optimization-mode", "single")):
            code, out = self.cli("run", "--dry-run", *flags)
            self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(settings.read_text()), stored)
        with journal(profile.folder, profile.identity) as db:
            revisions = [json.loads(row[0]) for row in db.execute("SELECT data FROM reports ORDER BY id")]
        self.assertEqual(len({row["series"] for row in revisions}), 4)
        self.assertEqual(len({row["run_id"] for row in revisions}), 4)
        first = revisions[0]
        self.assertEqual(first["assumptions"]["optimization_mode"], "consolidated")
        self.assertEqual(first["optimization"]["retained"], 8)
        self.assertEqual(first["optimization"]["validation_draws"], 1200)
        self.assertEqual(revisions[1]["optimization"]["retained"], 3)
        self.assertEqual(revisions[2]["optimization"]["validation_draws"], 1500)
        self.assertEqual(revisions[3]["optimization"]["validation_draws"], 0)
        self.assertEqual(self.cli("run", "--dry-run", "--objective", "weekly")[0], 1)
        with patch("pickem.decision.simulate", side_effect=AssertionError), \
                patch("pickem.analytics.simulate", side_effect=AssertionError):
            code, output = self.cli("report", "--revision", "1", "--markdown")
            self.assertEqual(code, 0, output)
            self.assertIn("Validation winner", output)
            self.assertIn("Sampled EV", output)
            self.assertIn("Paired benchmark diagnostics", output)
            self.assertIn("Game decisions", output)
            self.assertEqual(self.cli("report", "--revision", "1")[0], 0)
        root = profile.reports / "1"
        self.assertEqual((root / "analysis.md").read_text(), output)
        self.assertIn("Optimization diagnostics", (root / "decision.md").read_text())
        page = html.fromstring((root / "index.html").read_bytes())
        self.assertIn("Validation EV", page.text_content())
        self.assertIn("Independent final evaluation", page.text_content())
        self.assertEqual(self.cli("target", "--revision", "1", "--opponent-id", "2")[0], 0)
        self.assertEqual(len(self.calls), 2)

    def test_v08_target_uses_archived_search_and_implicit_budget(self):
        from pickem.policy_archive import V08

        profile = self.before_first()
        self.assertEqual(self.cli("run", "--dry-run", "--simulations", "1200")[0], 0)
        with journal(profile.folder, profile.identity) as db, db:
            db.execute("UPDATE reports SET data=json_set(data, '$.assumptions.engine', ?, "
                       "'$.assumptions.optimization_draws', NULL)", (V08,))
        old = archived_policy(V08)
        with patch.object(old, "optimize", wraps=old.optimize) as search:
            code, report = self.cli("target", "--opponent-id", "2", "--markdown")
        self.assertEqual(code, 0, report)
        self.assertIn("6,000 optimization draws", report)
        self.assertEqual(search.call_count, 3)

    def test_target_replay_is_isolated_and_repeatable(self):
        p = self.before_first()
        code, out = self.cli("run", "--dry-run", "--objective", "weekly-prize")
        self.assertEqual(code, 0, out)
        directory = p.reports / "latest"
        ordinary = (directory / "analysis.md").read_text()
        self.assertIn("percentage points", ordinary)
        self.assertNotIn("game importance", ordinary.lower())
        self.assertNotIn("impact.html", (directory / "index.html").read_text())
        self.assertFalse((directory / "impact.html").exists())
        with journal(p.folder, p.identity) as db:
            original = db.execute("SELECT data FROM reports").fetchone()[0]
        with patch("pickem.notifications.deliver", side_effect=AssertionError), \
             patch("pickem.application.Store", side_effect=AssertionError):
            command = ["target", "--opponent", "entry b", "--revision", "1", "--markdown"]
            code, md = self.cli(*command)
            self.assertEqual(code, 0, md)
            self.assertIn("8 possible slates", md)
            self.assertIn("weekly catch", md)
            self.assertNotIn("Root for", md)
            path = next((p.reports / "1").glob("targets/*/target.md"))
            result = json.loads(path.with_name("result.json").read_text())
            data = json.loads(original)
            with self.assertRaisesRegex(DataError, "different rules or league"):
                restore(replace(p.league, id=802), data, "legacy")
            saved = next(row for row in result["rows"] if "source recommendation" in row["names"])
            self.assertAlmostEqual(saved["total"], data["metrics"]["total_ev"])
            self.assertAlmostEqual(saved["prize"], data["metrics"]["weekly_any"])
            self.assertEqual(len(result["rows"]), 8)
            for row in result["rows"]:
                self.assertAlmostEqual(row["catch"], row["tie"] + row["beat"])
            self.assertEqual(path.read_text(), md)
            self.assertIn("Independent evaluation", path.with_suffix(".html").read_text())
            path.unlink()
            with patch("pickem.target.simulate", side_effect=AssertionError):
                self.assertEqual(self.cli(*command), (0, md))
            code, season = self.cli("target", "--opponent-id", "2", "--objective", "beat",
                                    "--scope", "season", "--opponent-model", "pooled-history",
                                    "--simulations", "1500", "--optimization-simulations", "1000",
                                    "--seed", "5", "--search", "coordinate", "--markdown")
            self.assertEqual(code, 0, season)
            self.assertIn("season beat", season)
            self.assertIn("legacy until two", season)
            self.assertIn("multi-start coordinate", season)
            self.assertEqual(self.cli("target", "--opponent-id", "7")[0], 1)
            self.assertEqual(self.cli("target", "--opponent-id", "1")[0], 1)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual((directory / "analysis.md").read_text(), ordinary)
        with journal(p.folder, p.identity) as db:
            self.assertEqual(db.execute("SELECT data FROM reports").fetchone()[0], original)
        self.assertEqual(self.cli("run", "--dry-run")[0], 0)
        self.assertIn("Objective **total**", (p.reports / "latest" / "decision.md").read_text())
        self.assertEqual(self.cli(*command), (0, md))

    def test_markdown_all_cohorts_and_offline_recovery(self):
        p = self.before_first()
        for seed, week in enumerate((1, 1, 2), 1):
            code, out = self.cli(
                "--db", str(p.database), "--config", str(p.folder / "league.toml"),
                "strategy", "enroll", "--confirm-prizes", "--start-week", str(week), "--seed", str(seed),
            )
            self.assertEqual(code, 0, out)
        code, out = self.cli("run", "--dry-run")
        self.assertEqual(code, 0, out)
        directory = p.reports / "latest"
        files = {path.name: path.read_text() for path in directory.glob("*.md")}
        self.assertEqual(set(files), {
            "analysis.md", "decision.md", "prospective-cohort1.md", "prospective-cohort2.md",
            "prospective-cohort3.md", "opponents-aggregate.md", "opponents-individual.md",
            "opponents-rivals.md",
        })
        for title in ("Paired benchmark diagnostics", "Game decisions", "Cover | Loss | Push",
                      "Result if one pick changes", "Update record"):
            self.assertIn(title, files["decision.md"])
        for key in (1, 2):
            self.assertIn("Optimizer objective", files[f"prospective-cohort{key}.md"])
        self.assertIn("Enrollment starts in week 2", files["prospective-cohort3.md"])
        self.assertIn("Forecast cutoff", files["opponents-rivals.md"])
        for target in ("aggregate", "individual"):
            self.assertIn("No scored games", files[f"opponents-{target}.md"])
        for name, body in files.items():
            self.assertIn(body, files["analysis.md"])
            (directory / name).unlink()
        with patch("pickem.update.run_update", side_effect=AssertionError), \
             patch("pickem.analytics.build", side_effect=AssertionError), \
             patch("pickem.notifications.deliver", side_effect=AssertionError):
            self.assertEqual(self.cli("report", "--markdown"), (0, files["analysis.md"]))
            for name, body in files.items():
                self.assertEqual((directory / name).read_text(), body)
            (directory / "analysis.md").unlink()
            self.assertEqual(self.cli("report", "--revision", "1")[0], 0)
            self.assertEqual((p.reports / "1" / "analysis.md").read_text(), files["analysis.md"])
        self.assertEqual(len(self.calls), 2)

    def test_legacy_revision_uses_saved_decision_only(self):
        p = self.before_first()
        self.assertEqual(self.cli("run", "--dry-run")[0], 0)
        decision = (p.reports / "latest" / "decision.md").read_text()
        with journal(p.folder, p.identity) as db, db:
            db.execute("UPDATE reports SET data=json_remove(data, '$.markdown', '$.tracking_incomplete')")
        code, text = self.cli("report", "--markdown")
        self.assertEqual(code, 0, text)
        self.assertIn(decision, text)
        self.assertIn("predates detailed Markdown", text)
        self.assertIn("This older revision did not archive", text)
        self.assertIn("Week relevance", text)
        self.assertNotIn("Forecast cutoff", text)
        with patch("pickem.markdown.Store.readonly", side_effect=sqlite3.OperationalError):
            code, text = self.cli("report", "--markdown")
        self.assertEqual(code, 0, text)
        self.assertIn("Yahoo spread | Recommended", text)
        self.assertNotIn("Paired benchmark diagnostics", text)

    def test_partial_tracking_preserves_available_sections(self):
        p = self.before_first()
        with patch("pickem.opponent_workflow.rival_markdown", side_effect=ValueError("incomplete")):
            self.assertEqual(self.cli("run", "--dry-run")[0], 1)
        code, text = self.cli("report", "--revision", "1", "--markdown")
        self.assertEqual(code, 0, text)
        self.assertIn("Incomplete tracking", text)
        self.assertIn("Detailed report unavailable", (p.reports / "1" / "opponents-rivals.md").read_text())
        self.assertIn("Aggregate opponent evaluation", text)
        self.assertIn("Paired benchmark diagnostics", text)
        self.assertEqual(self.cli("run", "--dry-run")[0], 0)
        self.assertIn("Forecast cutoff", self.cli("report", "--markdown")[1])
        self.assertEqual(self.cli("report", "--revision", "1", "--markdown"), (0, text))

    def enable_report_mail(self, profile):
        prefs = dict(profile.settings, recipients=["test@example.org"], alerts=[])
        (profile.folder / "preferences.json").write_text(json.dumps(prefs))

    def test_routine_reports_reused_revision_and_on_demand(self):
        p = self.before_first()
        self.enable_report_mail(p)
        with patch("pickem.notifications.smtp_send") as send:
            for args in (("run",), ("run",), ("run", "--dry-run")):
                code, out = self.cli(*args)
                self.assertEqual(code, 0, out)
                self.clock += timedelta(seconds=1)
            self.assertEqual(send.call_count, 2)
            calls = list(self.calls)
            with journal(p.folder, p.identity) as db:
                before = [tuple(r) for r in db.execute("SELECT * FROM reports")]
            for _ in range(2):
                code, out = self.cli("report", "--email")
                self.assertEqual(code, 0, out)
            self.assertEqual(send.call_count, 4)
            self.assertEqual(self.calls, calls)
            msg = send.call_args.args[0]
            for part in ("plain", "html"):
                body = msg.get_body((part,)).get_content()
                self.assertNotIn("Game importance", body)
                for heading in (
                    "League outlook",
                    "Recommended selections",
                    "Relevant competitors",
                    "Predicted competitor selections",
                    "Prospective strategy performance",
                    "Data freshness",
                ):
                    self.assertIn(heading, body)
            with journal(p.folder, p.identity) as db:
                self.assertEqual(before, [tuple(r) for r in db.execute("SELECT * FROM reports")])
                self.assertEqual(len(before), 1)

    def test_routine_email_failure_preserves_success(self):
        p = self.before_first()
        self.enable_report_mail(p)
        with patch("pickem.notifications.smtp_send", side_effect=OSError("SMTP")) as send:
            code, out = self.cli("run")
            self.assertEqual(code, 0, out)
            self.assertIn("Email delivery incomplete", out)
            self.assertEqual(send.call_count, p.settings["attempts"])
        with journal(p.folder, p.identity) as db:
            self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT status FROM notices").fetchone()[0], "failed")
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 1)

    def test_scheduled_report_only_for_optimizer_execution(self):
        p = self.before_first()
        self.enable_report_mail(p)
        with patch("pickem.notifications.smtp_send", side_effect=[OSError("temporary"), None]) as send:
            for command in (("start", "--enable-only"), ("tick",), ("tick",), ("tick",)):
                code, out = self.cli(*command)
                self.assertEqual(code, 0, out)
            self.assertEqual(send.call_count, 2)
        with journal(p.folder, p.identity) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM notices WHERE kind='report' AND status='sent'").fetchone()[
                    0
                ],
                1,
            )

    def test_routine_retry_does_not_resend_to_successful_recipient(self):
        p = self.before_first()
        prefs = dict(p.settings, recipients=["first@example.org", "second@example.org"], alerts=[])
        (p.folder / "preferences.json").write_text(json.dumps(prefs))
        with patch("pickem.notifications.smtp_send", side_effect=[None, OSError("temporary"), None]) as send:
            code, out = self.cli("run")
            self.assertEqual(code, 0, out)
            self.assertEqual(
                [str(c.args[0]["To"]) for c in send.call_args_list],
                ["first@example.org", "second@example.org", "second@example.org"],
            )

    def test_on_demand_missing_report(self):
        p = self.before_first()
        with patch("pickem.notifications.smtp_send") as send:
            code, out = self.cli("report", "--email")
            self.assertEqual(code, 1)
            self.assertIn("pickem run --dry-run", out)
            send.assert_not_called()
        self.assertEqual(self.calls, [])

    def test_completed_period_without_editable_picks(self):
        self.clock = fixture.PHI_KICKOFF + timedelta(hours=6)
        self.feed = fixture.schedule_csv(final=True)
        self.captures(picks=fixture.FINAL_GROUP, weekly=performance(2))
        p = self.configure()
        code, out = self.cli("run", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls, ["nflverse"])
        self.assertTrue((p.reports / "latest" / "email-weekly.html").exists())
        text = (p.reports / "latest" / "analysis.md").read_text()
        self.assertEqual(text.count("No editable games remained"), 2)
        self.assertIn("No strategy cohorts enrolled", text)
        self.assertIn("Individual opponent evaluation", text)
        with journal(p.folder, p.identity) as db:
            data = json.loads(db.execute("SELECT data FROM reports").fetchone()[0])
            self.assertIsNone(data["run_id"])
            self.assertEqual(data["metrics"]["weekly_any"], 1)

    def test_interrupt_and_failed_publication_recovers(self):
        p = self.before_first()
        with journal(p.folder, p.identity) as db:
            with db:
                db.execute("INSERT INTO jobs(event,status) VALUES('prior','running')")
        with patch("pickem.dashboard.publish", side_effect=OSError("private error")):
            code, out = self.cli("run", "--dry-run")
            self.assertEqual(code, 1)
            self.assertNotIn("private error", out)
        self.clock += timedelta(seconds=2)
        code, out = self.cli("run", "--dry-run")
        self.assertEqual(code, 0, out)
        with journal(p.folder, p.identity) as db:
            self.assertEqual(
                [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY id")],
                ["interrupted", "failed", "ok"],
            )
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 1)
        self.assertEqual(len(self.calls), 2)

    def test_locked_with_frozen_prices_and_revealed_cells(self):
        p = self.before_first()
        self.assertEqual(self.cli("run", "--dry-run")[0], 0)
        self.clock = fixture.PHI_KICKOFF - timedelta(hours=2)
        self.feed = fixture.schedule_csv()
        self.captures()
        code, out = self.cli("run", "--week", "1", "--dry-run")
        self.assertEqual(code, 0, out)
        self.clock = fixture.PHI_KICKOFF + timedelta(minutes=10)
        self.captures(picks=group().replace(b"<td>--</td>", b"<td>GB</td>"))
        code, out = self.cli("run", "--week", "1", "--dry-run")
        self.assertEqual(code, 0, out)
        with journal(p.folder, p.identity) as db:
            row = db.execute("SELECT data FROM reports ORDER BY id DESC LIMIT 1").fetchone()
            d = json.loads(row[0])
            self.assertEqual(d["games"][-1]["status"], "locked")
            cell = d["games"][-1]["cells"]["2"]
            self.assertEqual(cell["state"], "actual")
            self.assertIsNotNone(cell["legacy"])
            self.assertNotIn("impact", d["games"][-1])
            self.assertEqual(d["games"][-1]["cells"]["3"]["state"], "no entry")
            self.assertIsNone(d["run_id"])
            self.assertEqual(len(d["history"]), 3)
        self.assertEqual(len([p for p in self.calls if p != "nflverse"]), 2)
        code, out = self.cli("target", "--opponent-id", "2", "--markdown")
        self.assertEqual(code, 0, out)
        self.assertIn("Rival revealed", out)
        self.assertIn("No editable picks", out)

    def test_wrong_week_blocks_current_recommendation(self):
        self.before_first()
        self.save("unexpected-week.html", group(cycle=2))
        for _ in range(2):
            self.assertEqual(self.cli("run", "--week", "1")[0], 1)
        self.assertEqual(self.calls, [])

    def test_early_acquisition_failure_resumes_setup(self):
        self.captures()
        broken = self.save("000.html", b"unexpected HTML")
        self.configure(expect=1)
        broken.unlink()
        p = self.configure()
        self.assertEqual(profiles.check_database(p.database, p.league), {1, 2, 3})

    def test_scheduled_tick_once_and_stop(self):
        p = self.before_first()
        for command in (["start", "--enable-only"], ["tick"], ["tick"], ["tick"], ["stop"], ["tick"]):
            code, out = self.cli(*command)
            self.assertEqual(code, 0, out)
        self.assertEqual(len(self.calls), 2)
        with journal(p.folder, p.identity) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)
        self.assertFalse((p.folder / "enabled").exists())


class ContractTests(unittest.TestCase):
    def test_all_policy_versions_executable(self):
        for digest in (ORIGINAL, PAIRED):
            self.assertEqual(archived_policy(digest).implementation_version(), digest)
        self.assertNotEqual(archived_policy(PAIRED).generate, archived_policy(ORIGINAL).generate)

    def test_tie_crosses_prize_boundary_push_excluded(self):
        lo = np.array([[1], [2], [3]])
        hi = np.array([[3], [3], [3]])
        p1, p2 = rank_prob(lo, hi, 1), rank_prob(lo, hi, 2)
        sc = Scenarios(
            np.empty((3, 0)), np.zeros(3), p1, p2, p1, p2, lo, hi, lo, hi, np.zeros(3), (9, 0), (9, 6, 3)
        )
        values = analytics.outlook(sc, 0)
        self.assertAlmostEqual(values["weekly_any"], 1 / 3)
        self.assertAlmostEqual(values["weekly_first"], 1 / 9)
        self.assertAlmostEqual(values["season_any"], 1)
        np.testing.assert_allclose(sc.objective_table("season")[:, 0], [6, 4.5, 3])
        np.testing.assert_allclose(sc.objective_table("total")[:, 0], sc.values(sc.hits(0), "total"))

    def test_prize_validation_and_profile_path(self):
        self.assertEqual(profiles.prizes(""), (0, 0))
        self.assertEqual(profiles.prizes("12"), (12, 0))
        with self.assertRaises(DataError):
            profiles.profile_folder("../other")
        with self.assertRaises(DataError):
            profiles.validate(dict(profiles.DEFAULTS, recipients=["name@example.org\nBcc: outsider"]))

    def test_utc_deadlines_across_dst(self):
        eastern = ZoneInfo("America/New_York")
        for day in (1, 8):
            kickoff = datetime(2024, 11, day, 13, tzinfo=eastern)
            lock = utc(kickoff) - timedelta(minutes=5)
            times = {2: {lock}}
            window = lambda delta: scheduler.windows(
                times, lock + timedelta(minutes=delta), profiles.DEFAULTS, 5, lock - timedelta(days=1)
            )[0].kind
            self.assertEqual(window(-31), "preview")
            self.assertEqual(window(-30), "reminder")
            self.assertEqual(window(0), "missed")

    def test_retry_backoff_and_attempt_budget(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        db = self.enterContext(journal(folder, "test"))
        now = utc()
        settings = dict(profiles.DEFAULTS, attempts=2, retry=3)
        with db:
            db.execute(
                "INSERT INTO jobs(event,status,started) VALUES('window','interrupted',?)", (stamp(now),)
            )
        self.assertFalse(scheduler.due(db, "window", now, settings))
        self.assertTrue(scheduler.due(db, "window", now + timedelta(minutes=3), settings))
        with db:
            db.execute("INSERT INTO jobs(event,status,started) VALUES('window','failed',?)", (stamp(now),))
        self.assertFalse(scheduler.due(db, "window", now + timedelta(days=1), settings))

    def test_later_sessions_refresh_without_a_second_reminder(self):
        first = utc("2026-12-18T01:10:00Z")
        sunday = first + timedelta(days=3)
        events = scheduler.windows(
            {15: {first, sunday}},
            sunday - timedelta(minutes=25),
            profiles.DEFAULTS,
            5,
            first - timedelta(days=1),
        )
        self.assertEqual(events[0].kind, "session")
        self.assertNotIn("reminder", [e.kind for e in events])

    def test_demo_reports_escaped_and_no_transport(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        with patch("pickem.notifications.smtp_send", side_effect=AssertionError), patch(
            "pickem.providers.urlopen", side_effect=AssertionError
        ):
            demo(folder)
        for league in ("summit", "coast"):
            for page in dashboard.PAGES:
                doc = html.parse(folder / league / (page + ".html"))
                self.assertTrue(doc.xpath("//h1"))
                self.assertFalse(doc.xpath("//script|//link[@rel='stylesheet']"))
                self.assertIn("Synthetic demo", doc.getroot().text_content())
            self.assertTrue((folder / league / "email-outlook.txt").exists())
        d = json.loads((folder / "coast" / "synthetic.json").read_text())
        d["league"]["name"] = "<script>bad()</script>"
        self.assertNotIn("<script>", dashboard.render(d, "index"))


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.enterContext(journal(self.folder, "test"))
        self.settings = dict(profiles.DEFAULTS, alerts=list(profiles.KINDS), recipients=["test@example.org"])
        self.now = utc()
        self.d = dict(
            league=vars(LEAGUE),
            revision=1,
            week=1,
            run_id=10,
            status="upcoming",
            cutoff=stamp(),
            metrics=dict(season_any=0.7, weekly_any=0.5),
            position=dict(rank=1, entries=3, points=4, weekly_rank=1, weekly_points=2),
            games=[
                dict(
                    key="k",
                    favorite="SEA",
                    dog="ARI",
                    status="upcoming",
                    lock=stamp(self.now + timedelta(minutes=30)),
                    kickoff=stamp(self.now + timedelta(minutes=35)),
                    chosen="ARI",
                    winner=None,
                    saved=None,
                    saved_state="unsubmitted",
                    delta=dict(difference=5, mc_95=[1, 9]),
                )
            ],
        )
        self.reminder = next(notifications.triggers(self.d, self.settings, self.now))

    def send(self, **kw):
        return notifications.deliver(self.db, self.d, self.reminder, self.settings, self.folder, **kw)

    def test_mock_delivery_and_deduplication(self):
        with patch("pickem.notifications.smtp_send") as send:
            self.assertTrue(self.send())
            self.assertTrue(self.send())
            send.assert_called_once()
            msg = send.call_args.args[0]
            self.assertIn("First deadline", msg.get_body(("plain",)).get_content())
            self.assertIn("1 missing", msg.get_body(("html",)).get_content())
        self.assertEqual(self.db.execute("SELECT attempts FROM notices").fetchone()[0], 1)

    def test_material_outlook_and_weekly_summary(self):
        d = self.d
        d["status"] = "active"
        d["previous"] = copy.deepcopy(d)
        d["position"]["points"] += 1
        self.assertIn("outlook", [a.kind for a in notifications.triggers(d, self.settings, self.now)])
        d.update(status="final", rivals=[], cohorts=[], quality={"models": {}})
        d["games"][0].update(chosen=None, status="graded")
        self.assertEqual(["weekly"], [a.kind for a in notifications.triggers(d, self.settings, self.now)])

    def test_preview_does_not_consume_delivery(self):
        with patch("pickem.notifications.smtp_send") as send:
            self.assertTrue(self.send(dry=True))
            self.assertTrue((self.folder / "email-reminder.html").exists())
            send.assert_not_called()
        self.assertFalse(self.db.execute("SELECT * FROM notices").fetchall())

    def test_uncertain_smtp_is_not_resent(self):
        with patch("pickem.notifications.smtp_send", side_effect=TimeoutError) as send:
            self.assertFalse(self.send())
            self.assertFalse(self.send())
            send.assert_called_once()
            self.assertEqual(self.db.execute("SELECT status FROM notices").fetchone()[0], "uncertain")

    def test_recheck_deadline_after_authentication(self):
        with patch.dict(
            os.environ, {"PICKEM_SMTP_PASSWORD": "test", "PICKEM_SMTP_USER": "test@example.org"}
        ), patch("pickem.notifications.smtplib.SMTP_SSL") as transport:
            with self.assertRaises(DataError):
                notifications.smtp_send({}, stamp(self.now - timedelta(seconds=1)))
            transport.return_value.__enter__.return_value.send_message.assert_not_called()

    def test_expiry_and_retry_redaction(self):
        with patch("pickem.notifications.smtp_send", side_effect=[OSError("sensitive"), None]) as send:
            self.assertFalse(self.send())
            self.assertNotIn("sensitive", str(tuple(self.db.execute("SELECT * FROM notices").fetchone())))
            self.assertTrue(self.send())
            self.reminder.event = "late"
            self.reminder.expires = stamp(self.now)
            self.assertTrue(self.send())
            self.assertEqual(send.call_count, 2)

    def test_switch_requires_significant_paired_gain(self):
        prior = copy.deepcopy(self.d)
        prior["games"][0]["chosen"] = "SEA"
        self.d["previous"] = prior
        kinds = lambda t: [a.kind for a in notifications.triggers(self.d, self.settings, t)]
        self.assertIn("change", kinds(self.now))
        self.d["games"][0]["delta"]["mc_95"][0] = -1
        self.assertNotIn("change", kinds(self.now))
        self.assertEqual(kinds(self.now + timedelta(minutes=30)), [])
