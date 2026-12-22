# Briefing News-Bot
Holt stündlich Schlagzeilen aus RSS-Feeds und schreibt `data/news.json`.
Die App liest diese Datei über `https://raw.githubusercontent.com/<NAME>/<REPO>/main/newsbot/data/news.json`.
Feeds und Kategorien: `scripts/build_news.py` (Liste `CATS`).
Tests (ohne Netzwerk): `python -m unittest discover -s newsbot/tests -v` im Hauptordner des Repositorys. Sie starten bei jedem Pull Request automatisch.

## Wenn eine Quelle ausfällt
Bleibt eine Kategorie leer, weil ein Abruf fehlgeschlagen ist, behält der Bot ihre letzten Meldungen aus `data/news.json`. Teilausfälle erscheinen als Warnung am Actions-Lauf und in dessen Zusammenfassung.

Tests: `python -m unittest discover newsbot/tests`

## Stundentakt
Jeder Lauf startet nach 58 Minuten Wartezeit selbst den nächsten. Ein persönlicher Zugangsschlüssel ist nicht nötig.
- Einmalig einrichten: Settings > Environments > New environment, Name `stundentakt`, Wait timer 58 Minuten, "Save protection rules".
- Reißt die Kette, startet der Zeitplan in `.github/workflows/news.yml` sie wieder.
- Anhalten: Actions > News aktualisieren > Menü "…" > Disable workflow.
- Fehlt die Wartezeit, startet kein Folgelauf und der Lauf zeigt eine Warnung.
