"""Simuliert Ausfälle der Quellen, ohne das Netz oder die echte news.json zu berühren."""
import contextlib, io, json, os, sys, tempfile, unittest, urllib.error, zlib
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import build_news as bot

IPO = next(c for c in bot.CATS if c["id"] == "ipos")
IPO_URL = next(url for _, url, kind in IPO["feeds"] if kind == "gn")

def feed(url):
    """Je Quelle drei Meldungen mit Titeln, die sich zwischen den Quellen nicht ähneln."""
    when = format_datetime(datetime.now(timezone.utc) - timedelta(hours=1))
    n = zlib.crc32(url.encode())
    items = "".join(f"<item><title>OpenAI w{n}a{i} x{n}b{i} y{n}c{i}</title><link>https://example.com/{n}/{i}</link>"
                    f"<pubDate>{when}</pubDate></item>" for i in range(3))
    return f"<rss><channel>{items}</channel></rss>".encode()

def old_item(title):
    return {"title": title, "summary": "Alt.", "time": "2026-12-21T20:00:00+01:00", "importance": "low",
            "sources": [{"name": "Alt", "url": "https://example.com/alt"}], "verified": False, "singleSource": True}

class AusfallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = os.path.join(tmp.name, "news.json")
        self.summary = os.path.join(tmp.name, "summary.md")
        self.old = {"schema": 1, "categories": [
            {"id": c["id"], "items": [old_item(f"Altmeldung {c['id']} Archiv")]} for c in bot.CATS]}
        self.write_old(json.dumps(self.old))

    def write_old(self, text):
        with open(self.data, "w", encoding="utf-8") as f: f.write(text)

    def run_bot(self, broken):
        def fetch(url):
            if broken(url): raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return feed(url)
        out = io.StringIO()
        with mock.patch.object(bot, "fetch", fetch), mock.patch.object(bot, "data_path", lambda: self.data), \
             mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": self.summary}), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try: bot.main()
            except SystemExit: pass
        with open(self.data, encoding="utf-8") as f: data = json.load(f)
        return data, out.getvalue()

    def items(self, data, cid):
        return next(c["items"] for c in data["categories"] if c["id"] == cid)

    def old_items(self, cid):
        return self.items(self.old, cid)

    def test_boersengaenge_behalten_alte_meldungen(self):
        data, out = self.run_bot(lambda u: u == IPO_URL)
        self.assertEqual(self.items(data, "ipos"), self.old_items("ipos"))
        self.assertIn(f"::warning title=Teilausfall Große Börsengänge::1 von {len(bot.active_feeds(IPO))}", out)
        with open(self.summary, encoding="utf-8") as f: self.assertIn("alte Meldungen behalten", f.read())

    def test_fast_leere_kategorie_wird_mit_aktuellen_alten_ergaenzt(self):
        now = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
        neu, aktuell = old_item("Stripe Börsengang Milliarden"), old_item("Celonis Aktie Handelsstart")
        veraltet = {**old_item("Klarna Notierung Neuyork"), "time": "2026-12-01T20:00:00+01:00"}
        for failed, expected in (({"ipos": ["429"]}, [neu, aktuell]), ({}, [neu])):
            c = [{"id": "ipos", "items": [neu]}]
            with mock.patch.object(bot, "load_old_items", lambda: {"ipos": [neu, veraltet, aktuell]}):
                bot.top_up_old_items(c, failed, now)
            self.assertEqual(c[0]["items"], expected)

    def test_google_news_ganz_weg_keine_kategorie_leer(self):
        data, _ = self.run_bot(lambda u: "news.google.com" in u)
        for c in data["categories"]: self.assertTrue(c["items"], c["id"])
        for cid in ("etfs", "ipos", "stoerungen"): self.assertEqual(self.items(data, cid), self.old_items(cid))
        self.assertNotEqual(self.items(data, "krypto"), self.old_items("krypto"))

    def test_format_bleibt_gleich(self):
        good, out = self.run_bot(lambda u: False)
        self.assertNotIn("::warning", out)
        self.assertFalse(os.path.exists(self.summary))
        bad, _ = self.run_bot(lambda u: u == IPO_URL)
        self.assertEqual(list(good), list(bad))
        self.assertEqual([list(c) for c in good["categories"]], [list(c) for c in bad["categories"]])

    def test_alte_datei_unlesbar(self):
        self.write_old("kaputt")
        data, out = self.run_bot(lambda u: u == IPO_URL)
        self.assertEqual(self.items(data, "ipos"), [])
        self.assertIn("LEER", out)

    def test_totalausfall_laesst_datei_unveraendert(self):
        data, out = self.run_bot(lambda u: True)
        self.assertEqual(data, self.old)
        self.assertIn("::warning title=News nicht aktualisiert::", out)

    def test_doppelte_altmeldung_nur_wenn_sonst_leer(self):
        a, b = old_item("Bitcoin Rekord Kursanstieg"), old_item("Stripe Börsengang Milliarden")
        def cats(): return [{"id": "krypto", "items": [a]}, {"id": "ipos", "items": []}]
        for old, expected in (([a, b], [b]), ([a], [a])):
            c = cats()
            with mock.patch.object(bot, "load_old_items", lambda: {"ipos": old}):
                self.assertEqual(bot.keep_old_items(c, {"ipos": ["429"]}), ["ipos"])
            self.assertEqual(c[1]["items"], expected)

if __name__ == "__main__":
    unittest.main()
