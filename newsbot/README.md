# Briefing News-Bot
Holt stündlich Schlagzeilen aus RSS-Feeds und schreibt `data/news.json`.
Die App liest diese Datei über `https://raw.githubusercontent.com/<NAME>/<REPO>/main/newsbot/data/news.json`.
Feeds und Kategorien: `scripts/build_news.py` (Liste `CATS`).
Kurztexte kommen aus den RSS-Feeds der Medien und aus Bing News (kostenlos, ohne Schlüssel). Google News liefert keine Kurztexte.
