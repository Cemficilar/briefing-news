# Briefing News-Bot
Holt stündlich Schlagzeilen aus RSS-Feeds und schreibt `data/news.json`.
Die App liest diese Datei über `https://raw.githubusercontent.com/<NAME>/<REPO>/main/data/news.json`.
Feeds und Kategorien: `scripts/build_news.py` (Liste `CATS`).

## Wenn eine Quelle ausfällt
Bleibt eine Kategorie leer, weil ein Abruf fehlgeschlagen ist, behält der Bot ihre letzten Meldungen aus `data/news.json`. Teilausfälle erscheinen als Warnung am Actions-Lauf und in dessen Zusammenfassung.

Tests: `python -m unittest discover newsbot/tests`
