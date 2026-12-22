# Briefing News-Bot
Holt stündlich Schlagzeilen aus RSS-Feeds und schreibt `data/news.json`.
Die App liest diese Datei über `https://raw.githubusercontent.com/<NAME>/<REPO>/main/newsbot/data/news.json`.
Feeds und Kategorien: `scripts/build_news.py` (Liste `CATS`).
Tests (ohne Netzwerk): `python -m unittest discover -s newsbot/tests -v` im Hauptordner des Repositorys. Sie starten bei jedem Pull Request automatisch.
