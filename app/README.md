# Briefing App
Die App besteht aus `public/index.html` (Oberfläche und Logik), `public/config.js` (Adressen der Nachrichten und des Audio-Updates) und `public/data/news.json` (Ersatzdaten, falls die Nachrichten nicht erreichbar sind).
Sie läuft auf Firebase Hosting im Projekt `briefing-cem`: https://briefing-cem.web.app

Veröffentlichen, im Ordner `app`:

    npx firebase-tools login
    npx firebase-tools deploy --only hosting

Ein Merge auf GitHub ändert die veröffentlichte App nicht von selbst.

## Vereine aus Gronau
Die Spiele von SG Gronau und Turo d'Izlo II kommen über Widgets von FUSSBALL.DE, weil deren Nutzungsbedingungen automatisches Auslesen verbieten.
Widget anlegen: auf fussball.de anmelden, Profil > Menü "…" > Meine Widgets > Neues Widget erstellen, Website `briefing-cem.web.app`. Die `data-id` aus dem Einbettungscode kommt in `public/index.html` in die Liste `FB_CLUBS`.

## Kurse
Der Reiter „Kurse“ unter Märkte zeigt Widgets von TradingView, ohne Schlüssel und ohne eigenen Server. Weitere Werte kommen in `public/index.html` in die Liste `QUOTES`. Welche Börsen in den Widgets frei sind, steht unter https://www.tradingview.com/widget-docs/markets/
