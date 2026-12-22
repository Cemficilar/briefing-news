"""Prüft den von Hand gepflegten Spielplan, damit ein Tippfehler nicht erst in der App auffällt."""
import json, os, re, unittest
from datetime import datetime
from zoneinfo import ZoneInfo

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "gronau.json")
CLUB = {"sg": "SG Gronau", "turo": "Turo d'Izlo II"}

class GronauTest(unittest.TestCase):
    def test_spielplan(self):
        with open(PATH, encoding="utf-8") as f:
            games = json.load(f)["games"]
        seen = set()
        for g in games:
            with self.subTest(g=g):
                self.assertLessEqual(set(g), {"team", "date", "home", "away", "score", "status"})
                self.assertIn(CLUB[g["team"]], (g["home"], g["away"]))
                d = datetime.fromisoformat(g["date"])
                self.assertEqual(d.utcoffset(), d.astimezone(ZoneInfo("Europe/Berlin")).utcoffset(), "falsche Zeitzone")
                self.assertRegex(g.get("score", "0:0"), re.compile(r"^\d+:\d+$"))
                self.assertIn(g.get("status", "verlegt"), ("verlegt", "abgesagt"))
                self.assertNotIn((g["team"], g["date"]), seen, "doppelt eingetragen")
                seen.add((g["team"], g["date"]))

if __name__ == "__main__":
    unittest.main()
