"""Tests für scripts/build_news.py. Laufen ohne Netzwerk und nur mit der Standardbibliothek.

Start: python -m unittest discover -s newsbot/tests -v
"""
import contextlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_news.py"
spec = importlib.util.spec_from_file_location("build_news", SCRIPT)
bn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bn)

T0 = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


def rss(*items):
    """Baut einen RSS-Feed. Jede Meldung ist ein dict aus Feldname und Text."""
    body = "".join(
        "<item>" + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in it.items()) + "</item>" for it in items
    )
    return f'<rss version="2.0"><channel><title>Feed</title>{body}</channel></rss>'.encode()


def entry(title, when=T0, **extra):
    return {"title": title, "link": "https://example.com/a", "pubDate": format_datetime(when), **extra}


def member(title, source="A", minutes=0, summary=""):
    return {"title": title, "url": f"https://example.com/{source}", "time": T0 + timedelta(minutes=minutes),
            "summary": summary, "source": source}


class OfflineTestCase(unittest.TestCase):
    """Jeder Versuch, wirklich ins Netz zu gehen, lässt den Test scheitern."""

    def setUp(self):
        patcher = mock.patch.object(bn.urllib.request, "urlopen", side_effect=AssertionError("Netzwerkzugriff im Test"))
        self.urlopen = patcher.start()
        self.addCleanup(patcher.stop)


class HelperTests(OfflineTestCase):
    def test_gn_builds_encoded_url(self):
        url = bn.gn("KI OR Börse", 7)
        self.assertTrue(url.startswith("https://news.google.com/rss/search?q=KI%20OR%20B%C3%B6rse%20when%3A7d&"))

    def test_fetch_sends_user_agent_and_returns_body(self):
        self.urlopen.side_effect = None
        self.urlopen.return_value.__enter__.return_value.read.return_value = b"<rss/>"
        self.assertEqual(bn.fetch("https://example.com/feed"), b"<rss/>")
        request = self.urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://example.com/feed")
        self.assertEqual(request.get_header("User-agent"), bn.UA)

    def test_strip_removes_tags_entities_and_extra_spaces(self):
        self.assertEqual(bn.strip("<p>Kurse  &amp;\n<b>Märkte</b></p>"), "Kurse & Märkte")
        self.assertEqual(bn.strip(None), "")

    def test_ptime_reads_rss_and_iso_dates(self):
        for text in ("Thu, 15 Jan 2026 13:00:00 +0100", "2026-01-15T12:00:00Z", "2026-01-15T12:00:00"):
            with self.subTest(text):
                self.assertEqual(bn.ptime(text), T0)

    def test_ptime_returns_none_for_unusable_dates(self):
        for text in ("", None, "gestern"):
            with self.subTest(text):
                self.assertIsNone(bn.ptime(text))


class ParseTests(OfflineTestCase):
    def test_rss_item(self):
        got = bn.parse(rss(entry("Neues Gesetz", description="<p>Kurzer Text</p>")), "Quelle", None)
        self.assertEqual(got, [{"title": "Neues Gesetz", "url": "https://example.com/a", "time": T0,
                                "summary": "Kurzer Text", "source": "Quelle"}])

    def test_atom_entry(self):
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom-Meldung</title>
        <link href="https://example.com/atom"/><updated>2026-01-15T12:00:00Z</updated>
        <summary>Text</summary></entry></feed>"""
        got = bn.parse(xml, "Quelle", None)
        self.assertEqual([(x["title"], x["url"], x["time"]) for x in got],
                         [("Atom-Meldung", "https://example.com/atom", T0)])

    def test_google_news_uses_source_and_drops_description(self):
        got = bn.parse(rss(entry("Kurs steigt - Blatt", source="Das Blatt", description="egal")), "Google News", "gn")
        self.assertEqual((got[0]["title"], got[0]["source"], got[0]["summary"]), ("Kurs steigt", "Das Blatt", ""))

    def test_google_news_falls_back_to_source_in_title(self):
        got = bn.parse(rss(entry("Kurs - steigt - Blatt")), "Google News", "gn")
        self.assertEqual((got[0]["title"], got[0]["source"]), ("Kurs - steigt", "Blatt"))

    def test_incomplete_and_noise_items_are_skipped(self):
        no_date = entry("Ohne Datum")
        del no_date["pubDate"]
        no_link = entry("Ohne Link")
        del no_link["link"]
        xml = rss(no_date, no_link, entry(""), entry("Horoskop für heute"), entry("Bleibt"))
        self.assertEqual([x["title"] for x in bn.parse(xml, "Quelle", None)], ["Bleibt"])

    def test_ai_filters(self):
        xml = rss(entry("Neues Sprachmodell"), entry("Neues Fahrrad", description="Mit KI"), entry("Neuer Zug"))
        self.assertEqual([x["title"] for x in bn.parse(xml, "heise", "kiflt")], ["Neues Sprachmodell", "Neues Fahrrad"])
        # Bei Google News zählt nur der Titel.
        self.assertEqual([x["title"] for x in bn.parse(xml, "Google News", "gn", bn.KI_WORDS.search)], ["Neues Sprachmodell"])

    def test_title_filter_for_media_feeds(self):
        xml = rss(entry("Neuer ETF startet"), entry("Neuer Zug", description="ETF"))
        self.assertEqual([x["title"] for x in bn.parse(xml, "BTC-ECHO", "titel", bn.TITLE_OK["etfs"])], ["Neuer ETF startet"])

    def test_summary_that_only_repeats_title_is_dropped(self):
        got = bn.parse(rss(entry("Neues Gesetz", description="Neues Gesetz.")), "Quelle", None)
        self.assertEqual(got[0]["summary"], "")

    def test_outage_filter(self):
        for title in ("Telekom-Störung: Probleme mit Internet und Mobilfunk", "Azure-Störung in mehreren Regionen behoben",
                      "Stellwerkstörung: Zugausfälle in Wien"):
            with self.subTest(title):
                self.assertTrue(bn.is_outage(title))
        for title in ("Microsoft Aktie: Netzwerkstörung bremst Wachstum", "Windows 11 Preise und Lizenzen, was Microsoft sagt",
                      "Fußball-Bundesliga: Nächster Ausfall bei den Bayern", "Starlink-Anlage bei Angriff zerstört"):
            with self.subTest(title):
                self.assertFalse(bn.is_outage(title))

    def test_broken_xml_raises(self):
        with self.assertRaises(bn.ET.ParseError):
            bn.parse(b"<rss>", "Quelle", None)


class GroupingTests(OfflineTestCase):
    def test_toks_uses_word_stems_and_ignores_stop_words(self):
        self.assertEqual(bn.toks("Bitcoins nach dem Ausfall"), {"bitcoi", "ausfal"})

    def test_similar(self):
        self.assertTrue(bn.similar({"a", "b"}, {"a", "b", "c"}))
        self.assertFalse(bn.similar({"a", "b"}, {"c", "d"}))
        self.assertFalse(bn.similar({"a", "b", "c"}, {"a", "d", "e"}))
        self.assertFalse(bn.similar(set(), set()))

    def test_cluster_groups_same_story_newest_first(self):
        groups = bn.cluster([member("Bundestag beschließt Haushalt", "A", 0),
                             member("Vulkan auf Island ausgebrochen", "B", 5),
                             member("Haushalt: Bundestag beschließt Entwurf", "C", 10)])
        self.assertEqual([[m["source"] for m in g["members"]] for g in groups], [["C", "A"], ["B"]])

    def test_missing_summary_is_taken_from_similar_story_only(self):
        pool = [(bn.toks(t), member(t, "B", summary=text)) for t, text in
                (("Bundestag beschließt neuen Haushalt", "Passt"), ("Vulkan auf Island ausgebrochen", "Passt nicht"))]
        groups = bn.cluster([member("Bundestag beschließt Haushalt endgültig", "A"), member("Zugverkehr in Wien läuft wieder", "C")])
        bn.fill_summaries(groups, pool)
        self.assertEqual({bn.build_item(g)["summary"] for g in groups}, {"Passt", "Meldung von C."})

    def test_merge_sources_ignores_case(self):
        a, b, c = {"name": "BBC"}, {"name": "bbc"}, {"name": "ZEIT"}
        self.assertEqual(bn.merge_sources([a], [b, c]), [a, c])

    def test_dedupe_across_keeps_first_category_and_merges_sources(self):
        def item(title, *names):
            d = {"title": title, "importance": "low", "verified": len(names) > 1, "sources": [{"name": n} for n in names]}
            if len(names) == 1:
                d["singleSource"] = True
            return d
        cats = bn.dedupe_across([{"items": [item("Bundestag beschließt Haushalt", "A")]},
                                 {"items": [item("Bundestag beschließt Haushalt", "B", "C"),
                                            item("Vulkan auf Island ausgebrochen", "D")]}])
        first = cats[0]["items"][0]
        self.assertEqual([s["name"] for s in first["sources"]], ["A", "B", "C"])
        self.assertEqual((first["verified"], first["importance"]), (True, "high"))
        self.assertNotIn("singleSource", first)
        self.assertEqual([d["title"] for d in cats[1]["items"]], ["Vulkan auf Island ausgebrochen"])


class BuildItemTests(OfflineTestCase):
    def test_single_source(self):
        d = bn.build_item({"members": [member("Kleine Meldung", "A")]})
        self.assertEqual(d, {"title": "Kleine Meldung", "summary": "Meldung von A.",
                             "time": "2026-01-15T13:00:00+01:00", "importance": "low",
                             "sources": [{"name": "A", "url": "https://example.com/A"}],
                             "verified": False, "singleSource": True})

    def test_importance_grows_with_number_of_distinct_sources(self):
        for names, expected in ((["A", "a"], "low"), (["A", "B"], "medium"), (["A", "B", "C"], "high")):
            with self.subTest(names):
                d = bn.build_item({"members": [member("Kleine Meldung", n) for n in names]})
                self.assertEqual((d["importance"], d["verified"]), (expected, expected != "low"))

    def test_signal_word_makes_single_source_important(self):
        self.assertEqual(bn.build_item({"members": [member("Minister: Rücktritt")]})["importance"], "high")

    def test_newest_time_and_oldest_source_first(self):
        d = bn.build_item({"members": [member("Meldung", "Neu", 30), member("Meldung", "Alt", 0)]})
        self.assertEqual(d["time"], "2026-01-15T13:30:00+01:00")
        self.assertEqual([s["name"] for s in d["sources"]], ["Alt", "Neu"])
        self.assertEqual(d["summary"], "Berichtet von Alt, Neu.")

    def test_long_summary_is_cut_at_word_boundary(self):
        text = "Wort " * 100
        summary = bn.build_item({"members": [member("Meldung", summary=text.strip())]})["summary"]
        self.assertLessEqual(len(summary), 240)
        self.assertRegex(summary, r"^(Wort )*Wort…$")


class MainTests(OfflineTestCase):
    WORDS = ["Apfelernte", "Brückenbau", "Computerkurs", "Dampflok", "Eisbärbaby", "Fahrradweg", "Gartenschau",
             "Hafenfest", "Inselfähre", "Jugendchor", "Kirchturm", "Leuchtturm", "Museumsnacht", "Nordlicht"]

    def run_main(self, feeds, **cat):
        """Führt main() mit erfundenen Feeds aus. feeds: Adresse -> Bytes oder Exception."""
        def fake_fetch(url):
            if isinstance(feeds[url], Exception):
                raise feeds[url]
            return feeds[url]

        category = {"id": "test", "title": "Test", "icon": "bell", "tint": "red", "more": [],
                    "feeds": [(url, url, None) for url in feeds], **cat}
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("scripts", "data"):
                (Path(tmp) / name).mkdir()
            target = Path(tmp) / "data" / "news.json"
            target.write_text('"alt"', encoding="utf-8")
            self.stderr, self.exit_code = io.StringIO(), None
            with mock.patch.object(bn, "__file__", str(Path(tmp) / "scripts" / "build_news.py")), \
                    mock.patch.object(bn, "CATS", [category]), mock.patch.object(bn, "fetch", fake_fetch), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.stderr):
                try:
                    bn.main()
                except SystemExit as e:
                    self.exit_code = e.code
            return json.loads(target.read_text(encoding="utf-8"))

    def feed(self, words, age_hours=1.0, prefix=""):
        now = datetime.now(timezone.utc)
        return rss(*(entry(prefix + w, now - timedelta(hours=age_hours, minutes=i)) for i, w in enumerate(words)))

    def test_writes_file_and_survives_failing_feed(self):
        out = self.run_main({"gut": self.feed(self.WORDS[:6]), "kaputt": OSError("429")})
        self.assertIsNone(self.exit_code)
        self.assertIn("kaputt fehlgeschlagen: 429", self.stderr.getvalue())
        self.assertEqual((out["schema"], out["windowHours"]), (1, 48))
        self.assertIsNotNone(datetime.fromisoformat(out["generatedAt"]).tzinfo)
        cat = out["categories"][0]
        self.assertEqual(set(cat), {"id", "title", "icon", "tint", "items", "more"})
        self.assertEqual([d["title"] for d in cat["items"]], self.WORDS[:6])

    def test_keeps_old_file_when_all_feeds_fail(self):
        self.assertEqual(self.run_main({"kaputt": OSError("429")}), "alt")
        self.assertEqual(self.exit_code, 0)

    def test_keeps_old_file_when_fewer_than_five_items(self):
        self.assertEqual(self.run_main({"gut": self.feed(self.WORDS[:4])}), "alt")
        self.assertEqual(self.exit_code, 0)

    def test_time_window(self):
        feeds = {"neu": self.feed(self.WORDS[:5]), "alt": self.feed(["Zeppelin"], 72), "zukunft": self.feed(["Yacht"], -5)}
        titles = [d["title"] for d in self.run_main(feeds)["categories"][0]["items"]]
        self.assertEqual(titles, self.WORDS[:5])
        titles = [d["title"] for d in self.run_main(feeds, days=7)["categories"][0]["items"]]
        self.assertEqual(titles, self.WORDS[:5] + ["Zeppelin"])

    def test_limits_items_and_high_importance(self):
        items = self.run_main({"gut": self.feed(self.WORDS, prefix="Crash: ")})["categories"][0]["items"]
        self.assertEqual(len(items), bn.MAX_ITEMS)
        self.assertEqual([d["importance"] for d in items], ["high"] * 3 + ["medium"] * (bn.MAX_ITEMS - 3))


class ConfigTests(OfflineTestCase):
    def test_categories_are_complete_and_ids_unique(self):
        ids = [c["id"] for c in bn.CATS]
        self.assertEqual(len(ids), len(set(ids)))
        for c in bn.CATS:
            with self.subTest(c["id"]):
                self.assertTrue(all(c[k] for k in ("title", "icon", "tint", "more", "feeds")))
                for _, url, kind in c["feeds"]:
                    self.assertTrue(re.match(r"https://", url))
                    self.assertIn(kind, (None, "gn", "kiflt", "titel", "bing"))


if __name__ == "__main__":
    unittest.main()
