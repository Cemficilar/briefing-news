# Briefing News-Bot
Holt stündlich Schlagzeilen aus RSS-Feeds und schreibt `data/news.json`.
Die App liest diese Datei über `https://raw.githubusercontent.com/<NAME>/<REPO>/main/newsbot/data/news.json`.
Feeds und Kategorien: `scripts/build_news.py` (Liste `CATS`).
Tests (ohne Netzwerk): `python -m unittest discover -s newsbot/tests -v` im Hauptordner des Repositorys. Sie starten bei jedem Pull Request automatisch.

## Audio-Update um 8 und 20 Uhr
Nach jedem Lauf spricht `scripts/build_audio.py` die wichtigsten deutschsprachigen Meldungen als MP3 von ein bis zwei Minuten. Es erneuert immer das nächste Update, damit um 8 und 20 Uhr (deutsche Zeit) eines bereitliegt, auch wenn GitHub Läufe verspätet startet.
- Ablage: Branch `audio` (`audio.json` und die letzten Aufnahmen). Er wird bei jedem Lauf überschrieben, bitte nicht von Hand ändern.
- Stimme: „Jürgen“ aus [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) von Kyutai (Lizenz CC BY 4.0). Sie läuft kostenlos und ohne Konto direkt auf GitHub. Einstellungen am Anfang des Skripts: `VOICE`, Uhrzeiten `HOURS`, Länge `MAX_WORDS`. Falsch gelesene Abkürzungen: `SAID`.

## Wenn eine Quelle ausfällt
Bleibt eine Kategorie leer, weil ein Abruf fehlgeschlagen ist, behält der Bot ihre letzten Meldungen aus `data/news.json`. Teilausfälle erscheinen als Warnung am Actions-Lauf und in dessen Zusammenfassung.

## Stundentakt
Jeder Lauf startet nach 58 Minuten Wartezeit selbst den nächsten. Ein persönlicher Zugangsschlüssel ist nicht nötig.
- Einmalig einrichten: Settings > Environments > New environment, Name `stundentakt`, Wait timer 58 Minuten, "Save protection rules".
- Reißt die Kette, startet der Zeitplan in `.github/workflows/news.yml` sie wieder.
- Anhalten: Actions > News aktualisieren > Menü "…" > Disable workflow.
- Fehlt die Wartezeit, startet kein Folgelauf und der Lauf zeigt eine Warnung.
