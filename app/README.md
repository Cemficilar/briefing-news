# Briefing App
Die App besteht aus `public/index.html` (Oberfläche und Logik), `public/config.js` (Adressen der Nachrichten und des Audio-Updates) und `public/data/news.json` (Ersatzdaten, falls die Nachrichten nicht erreichbar sind).
Sie läuft auf Firebase Hosting im Projekt `briefing-cem`: https://briefing-cem.web.app

Veröffentlichen, im Ordner `app`:

    npx firebase-tools login
    npx firebase-tools deploy --only hosting

Ein Merge auf GitHub ändert die veröffentlichte App nicht von selbst.
