"""Only fictional probabilities and temporary local files."""
from dataclasses import dataclass, replace
import csv
import io
from math import log
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lxml import html

from benchmarks.monitoring import synthetic
from pickem import publication
from pickem.monitoring import CHALLENGER, MODELS, NEUTRAL, Observation, annotate, export
from pickem.monitor_alerts import alerts
from pickem.monitor_metrics import (
    aggregate,
    band,
    confusion,
    distribution,
    home_bin,
    improvement,
    score,
    segments,
    spread_bin,
    team_rows,
    uncertainty,
)
from pickem.monitor_report import render
from pickem.monitor_views import Book


def pick(p=0.8, actual="F", i=1, home="F"):
    return Observation(
        1,
        "game",
        i,
        "F",
        "D",
        home,
        3,
        actual,
        dict(zip(MODELS, (0.6, 0.55, p))),
        0.8,
        "revealed" if actual else "blank",
    )


class MetricTests(unittest.TestCase):
    def test_conditional_scores_ties_balanced_and_high(self):
        sample = [pick(0.8), pick(0.5), pick(0.3), pick(0.9, "D", "4", "D"), pick(0.9, None)]
        s = score(sample)
        self.assertEqual(s["n"], 4)
        self.assertEqual(s["accuracy"], 0.5)
        self.assertAlmostEqual(s["balanced"], 1 / 3)
        self.assertEqual(s["high_n"], 3)
        self.assertAlmostEqual(s["high"], 1 / 3)
        self.assertEqual(s["Favorite"], (3, 3, 2 / 3, 2 / 3, 2 / 3))
        self.assertEqual(s["Underdog"], (1, 1, 0, 0, 0))
        self.assertEqual(confusion(sample)[0], [[2, 1], [1, 0]])
        self.assertEqual(confusion(sample, home=True)[0], [[2, 0], [2, 0]])
        self.assertIsNone(s["home_balanced"])
        self.assertAlmostEqual(s["brier"], (0.04 + 0.25 + 0.49 + 0.81) / 4)
        self.assertAlmostEqual(s["log_loss"], -log(0.8 * 0.5 * 0.3 * 0.1) / 4)
        self.assertAlmostEqual(improvement(0.18, 0.24, True), 0.25)
        self.assertAlmostEqual(improvement(0.7, 0.5, True), -0.4)
        self.assertIsNone(improvement(0, 0, True))
        self.assertIsNone(score([])["balanced"])
        self.assertEqual(confusion([pick(0.5, home="D"), pick(home=None)], home=True)[0], [[0, 0], [0, 1]])

    def test_count_pmf_and_signed_errors(self):
        a = replace(pick(0.8), submission=1)
        b = replace(pick(0.2, None, 2), submission=0.5)
        games = distribution([a, b])
        s = aggregate(games, CHALLENGER)
        self.assertAlmostEqual(s["signed"], -0.4)
        self.assertAlmostEqual(s["rmse"], 0.4)
        self.assertAlmostEqual(s["equivalent"], 0.4)
        self.assertAlmostEqual(s["count_loss"], -log(0.8 * 0.9 + 0.2 * 0.1))
        self.assertEqual(s["interval"], 1)
        self.assertFalse(distribution([a, replace(b, status="hidden")]))
        self.assertFalse(distribution([replace(a, probabilities={CHALLENGER: 0.8})]))

    def test_export_probabilities_and_provenance(self):
        row = replace(pick(0.75), evidence=dict(revision=88, models={"code": "abc", "version": "example"}))
        records = list(
            csv.DictReader(io.StringIO(export([row], "demo", (2024, 111), {1: {"name": "=fake"}})))
        )
        self.assertEqual(len(records), 3)
        result = records[-1]
        self.assertEqual(result["name"], "'=fake")
        self.assertEqual(result["revision"], "88")
        self.assertEqual(result["code"], "abc")
        self.assertEqual(result["actual"], "F")
        self.assertAlmostEqual(float(result["p_fav"]), 0.6)
        self.assertAlmostEqual(float(result["p_dog"]), 0.2)
        self.assertAlmostEqual(float(result["p_blank"]), 0.2)
        self.assertEqual(float(result["p_dog_given_pick"]), 0.25)

    def test_bands_market_orientation_and_empty_groups(self):
        self.assertEqual([spread_bin(x) for x in (0, 3, 3.5, 6.5, 7, 10, 10.5)], [0, 0, 1, 1, 2, 2, 3])
        self.assertEqual([home_bin(x) for x in (-11, -7, -6.5, -0.5, 0, 0.5, 6.5, 10, 11)], list(range(9)))
        self.assertEqual([band(x) for x in (None, 0, 0.099, 0.1, 0.5, 0.7, 1)], [None, 0, 0, 1, 5, 7, 9])
        r = replace(
            pick(),
            evidence=dict(cover=[0.4, 0.5, 0.1], market_threshold=4),
            features=dict(rank=31, relative=-3),
        )
        seg = dict(segments(r))
        self.assertEqual(seg["Home line discrepancy"], 0)
        self.assertEqual(seg["Market and Yahoo favorite"], 1)
        self.assertEqual(seg["National and ATS side"], 0)
        self.assertEqual(seg["Rank at cutoff"], 3)
        self.assertEqual(seg["Majority strength"], 1)
        book = Book("Sparse")
        book.chart(["test"], [("a", 1, [0.1]), ("b", 0, [None]), ("c", 1, [0.9])], lines=True)
        self.assertNotIn('stroke-width="2"', book.finish()[1])

    def test_team_neutralization_and_raw_history(self):
        history = SimpleNamespace(teams={(1, "F"): (8, 10), (1, "D"): (2, 10)})
        r = pick()
        r.probabilities[NEUTRAL] = 0.7
        dog, fav = team_rows(history, [r], {1})
        self.assertEqual(fav["rate"], 0.8)
        self.assertEqual(fav["matched"], 1)
        self.assertAlmostEqual(fav["residual"], 0.3)
        self.assertAlmostEqual(dog["shrunk"], -0.3 / 25)
        self.assertIsNone(team_rows(history, [pick()], {1})[0]["residual"])

        @dataclass
        class Example:
            people: dict
            game: object
            other: dict

        ex = Example({1: dict(team_history=0.2, home_history=0.1)}, SimpleNamespace(key="game"), {})
        model = SimpleNamespace(
            predict=lambda pairs: [0.5 + e.people[pid]["team_history"] for e, pid in pairs]
        )
        forecast = SimpleNamespace(examples=[ex], models={CHALLENGER: model}, blocks=[{1: {CHALLENGER: 0.7}}])
        annotate(forecast, {"game": {"market_home_threshold": 3}})
        self.assertEqual(ex.other["without_team"], {"1": 0.5})
        self.assertEqual(ex.people[1]["team_history"], 0.2)
        self.assertEqual(forecast.blocks[0][1][CHALLENGER], 0.7)

    def test_report_parity_sparse_and_matching(self):
        rows, people, history, rivals = synthetic()
        people[1]["name"] = "<script> | Example"
        rows[0].probabilities["national"] = None
        tables, graphs = render("Test", rows, people, history, rivals, 0.08, [1])
        self.assertIn("239 matched picks", tables)
        self.assertIn("40 submitted picks", tables)
        self.assertNotIn("<svg", tables)
        self.assertNotIn("<script> | Example", graphs)
        self.assertIn("90–100%", tables)
        self.assertNotIn("C · Sample 02", tables)
        doc = html.fromstring(graphs)
        self.assertEqual(len(doc.xpath('//table[@class="heat"]')), 2)
        self.assertEqual(len(doc.xpath('//section[@id="s1"]//div[@class="meter"]')), 2)
        self.assertTrue(doc.xpath('//svg/rect/title[contains(text(),"Pooled-history")]'))
        self.assertFalse(doc.xpath("//*[@src]"))
        self.assertIsNotNone(uncertainty(rows[1:], "legacy"))
        self.assertIsNone(uncertainty(rows[:2], "legacy"))
        for tr in doc.xpath("//tbody/tr"):
            cells = [
                c.text_content().replace("|", "&#124;").replace("<", "&lt;").replace(">", "&gt;") for c in tr
            ]
            self.assertIn("| " + " | ".join(cells) + " |", tables)
        empty = render("Empty", [], people, history, {}, 0.05, [])[0]
        self.assertIn("Matched comparisons unavailable", empty)
        self.assertNotIn("C1 ·", empty)

    def test_calibration_and_expected_correct(self):
        _, people, history, _ = synthetic(1, 1, 1)
        tables, _ = render("Test", [pick(0.75), pick(0.25, "F")], people, history, {}, 0.05, [1])
        self.assertIn("| 70–80% | 2 | 75.0% | 50.0% |", tables)
        self.assertIn("| Cumulative | 2 | 1 | 50.0% | 1.50 |", tables)

    def test_diagnostics_are_stable_and_require_samples(self):
        rows = [replace(pick(0.9, "D"), week=w, key=str(i)) for w in range(1, 5) for i in range(30)]
        self.assertFalse(list(alerts(rows[:2], [], 0.05)))
        with patch.dict("os.environ", {"PICKEM_DIAGNOSTIC_PICKS": "100"}):
            result = list(alerts(rows, [], 0.05))
            self.assertTrue(any("confidence" in a.title for a in result))
            self.assertEqual(result, list(alerts(rows, [], 0.05)))
        rivals = [dict(id="1", name="Demo", season=dict(relevance=0.1))]
        sample = [replace(r, actual="F") if r.week <= 2 else r for r in rows]
        self.assertTrue(any("Rival" in a.title for a in alerts(sample, rivals, 0.05)))
        self.assertFalse(any("Rival" in a.title for a in alerts(sample, rivals, 0.2)))

    def test_failed_pointer_swap_is_non_destructive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "a", root / "b"
            a.mkdir()
            b.mkdir()
            (a / "index.html").write_text("old")
            (b / "index.html").write_text("new")
            publication.publish(root, a)
            with patch("pickem.publication.os.replace", side_effect=OSError("failed")), self.assertRaises(
                OSError
            ):
                publication.publish(root, b)
            self.assertEqual((root / "latest/index.html").read_text(), "old")
            publication.publish(root, b)
            self.assertEqual((root / "latest/index.html").read_text(), "new")
            self.assertEqual(len(list(root.glob(".presentation-*"))), 1)
