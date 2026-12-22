"""Tests für scripts/build_audio.py. Laufen ohne Netzwerk und ohne Sprachmodell."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_audio as ba

WORDS = ["Brücke", "Flughafen", "Rentenpaket", "Schwimmbad", "Tierpark", "Weinernte", "Opernhaus", "Gletscher", "Kraftwerk", "Fahrrad", "Hafenstadt", "Museum", "Zeitung", "Bäckerei"]


def item(title, when, summary="Meldung von Test.", importance="medium", source="Test"):
    return {"title": title, "summary": summary, "time": when.isoformat(), "importance": importance,
            "sources": [{"name": source, "url": "https://example.org"}]}


def news(when, words=WORDS):
    ids = list(ba.INTROS)
    cats = {i: [] for i in ids}
    for n, w in enumerate(words):
        cats[ids[n % len(ids)]].append(item(f"{w} neu eröffnet", when))
    return {"categories": [{"id": i, "items": v} for i, v in cats.items()]}


class Zeiten(unittest.TestCase):
    def test_winter_und_sommerzeit(self):
        cur, nxt = ba.slots(datetime(2026, 1, 15, 7, 0, tzinfo=timezone.utc))  # 8:00 MEZ
        self.assertEqual((cur.hour, cur.day, nxt.hour, nxt.day), (8, 15, 20, 15))
        cur, nxt = ba.slots(datetime(2026, 7, 15, 5, 59, tzinfo=timezone.utc))  # 7:59 MESZ
        self.assertEqual((cur.hour, cur.day, nxt.hour, nxt.day), (20, 14, 8, 15))
        self.assertEqual(nxt.utcoffset(), timedelta(hours=2))

    def test_umstellung_auf_sommerzeit(self):
        cur, nxt = ba.slots(datetime(2026, 3, 29, 6, 0, tzinfo=timezone.utc))  # 8:00 MESZ
        self.assertEqual(cur.isoformat(), "2026-03-29T08:00:00+02:00")


class Sprache(unittest.TestCase):
    def test_zeichen_ausschreiben(self):
        self.assertEqual(ba.speakable("Kurs bei $45K – plus 3 % & „mehr“"), "Kurs bei fünfundvierzig Tausend Dollar, plus drei Prozent und mehr")
        self.assertEqual(ba.speakable("12 Mrd. € für Bahn"), "zwölf Milliarden Euro für Bahn")

    def test_zahlen_ausschreiben(self):
        for text, want in {
            "Am 22. Dezember 2026 um 20:15 Uhr": "Am zweiundzwanzigsten Dezember zweitausendsechsundzwanzig um zwanzig Uhr fünfzehn",
            "unter 45.000 Dollar": "unter fünfundvierzigtausend Dollar",
            "1 Mio. Euro und 3,5 %": "eine Million Euro und drei Komma fünf Prozent",
            "KI seit 1998": "Ka-I seit neunzehnhundertachtundneunzig",
            "G20 und A7": "G20 und A7",
            "Claude Opus 5.6 ist da": "Claude Opus fünf Punkt sechs ist da",
        }.items():
            self.assertEqual(ba.speakable(text), want)

    def test_dauer_faellt_auf(self):
        text = "Der Bundesrat hatte eine Bund-Länder-Gruppe beschlossen."
        self.assertTrue(ba.plausible(4, text))
        self.assertFalse(ba.plausible(1, text))
        self.assertFalse(ba.plausible(15, text))

    def test_stichwort_vor_doppelpunkt(self):
        self.assertEqual(ba.flowing("AfD-Verbot: Merz ist gegen Prüfung eines AfD-Verbots"), "Merz ist gegen Prüfung eines AfD-Verbots")
        self.assertEqual(ba.flowing("Spanien: Rekord für Tourismus"), "Spanien, Rekord für Tourismus")

    def test_abgeschnittener_satz_entfaellt(self):
        self.assertEqual(ba.first_sentences("Am 22. Dezember kam es dazu. Danach wurde es …"), "Am 22. Dezember kam es dazu.")

    def test_auswahl_nach_sprache_und_form(self):
        now = datetime(2026, 1, 15, tzinfo=timezone.utc)
        ok = lambda t, s="Test": ba.title_ok(item(t, now, source=s))
        self.assertTrue(ok("Telekom will erste KI-Gigafactory in Bayern bauen"))
        self.assertFalse(ok("SpaceX catches Starship booster, part one of double catch", "BBC News"))
        self.assertFalse(ok("Iran fires missiles", "Al Jazeera"))
        self.assertFalse(ok("OpenAI-Börsengang: Wann der Konzern an die Börse geht"))
        self.assertFalse(ok("tagesschau24: Überblick über die Pläne der Regierung - hier anschauen"))
        self.assertFalse(ok("Folge 2: Der Stromausfall"))
        self.assertFalse(ok("Was sagt Merz dazu?"))


class Auswahl(unittest.TestCase):
    slot = datetime(2026, 1, 15, 8, tzinfo=ba.TZ)

    def test_hoechstens_zwei_je_thema_und_begrenzte_laenge(self):
        chosen = ba.pick(news(self.slot - timedelta(hours=2)), self.slot)
        self.assertEqual(len(chosen), ba.MAX_ITEMS)
        self.assertLessEqual(max(sum(c == k for c, _ in chosen) for k in ba.INTROS), 2)

    def test_alte_meldungen_entfallen(self):
        self.assertEqual(ba.pick(news(self.slot - timedelta(hours=30)), self.slot), [])

    def test_schon_erzaehltes_nur_wenn_sonst_zu_kurz(self):
        when = self.slot - timedelta(hours=2)
        long = "Der neue Plan wurde am Abend nach einer langen Sitzung von allen Beteiligten einstimmig beschlossen und beginnt schon im Frühjahr."
        data = news(when, WORDS[:8])
        for c in data["categories"]:
            for it in c["items"]: it["summary"] = long
        told = data["categories"][0]["items"][0]["title"]
        self.assertNotIn(told, [i["title"] for _, i in ba.pick(data, self.slot, [told])])
        few = {"categories": data["categories"][:3]}
        self.assertIn(told, [i["title"] for _, i in ba.pick(few, self.slot, [told])])


class Ablage(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.dir = Path(t.name); self.spoken = []

    def speak(self, parts, path):
        self.spoken.append(parts); Path(path).write_bytes(b"x"); return 90

    def run_at(self, now):
        ba.build(news(now - timedelta(hours=1)), str(self.dir), now, self.speak)
        return json.loads((self.dir / "audio.json").read_text(encoding="utf-8"))["updates"]

    def test_erster_lauf_holt_nach_dann_nur_das_naechste(self):
        now = datetime(2026, 1, 15, 9, 0, tzinfo=timezone.utc)
        self.assertEqual([u["slot"][:13] for u in self.run_at(now)], ["2026-01-15T08", "2026-01-15T20"])
        self.assertTrue(self.spoken[0][0].startswith("Guten Morgen"))
        self.assertTrue(self.spoken[1][0].startswith("Guten Abend"))
        first = self.run_at(now)[0]
        self.assertEqual(len(self.spoken), 3)
        self.assertEqual(self.run_at(now + timedelta(hours=1))[0], first)

    def test_alte_dateien_werden_geloescht(self):
        for h in range(0, 72, 5): ups = self.run_at(datetime(2026, 1, 15, 9, tzinfo=timezone.utc) + timedelta(hours=h))
        files = {p.name for p in self.dir.glob("*.mp3")}
        self.assertEqual(len(ups), 3)
        self.assertLessEqual({u["file"] for u in ups}, files)
        self.assertLessEqual(len(files), 6)

    def test_zu_wenige_meldungen_lassen_bisheriges_stehen(self):
        now = datetime(2026, 1, 15, 9, 0, tzinfo=timezone.utc)
        before = self.run_at(now)
        ba.build({"categories": []}, str(self.dir), now + timedelta(hours=1), self.speak)
        self.assertEqual(json.loads((self.dir / "audio.json").read_text(encoding="utf-8"))["updates"], before)


if __name__ == "__main__":
    unittest.main()
