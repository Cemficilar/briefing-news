# Briefing App
Die App besteht aus `public/index.html` (Oberfläche und Logik), `public/config.js` (Adressen der Nachrichten und des Audio-Updates) und `public/data/news.json` (Ersatzdaten, falls die Nachrichten nicht erreichbar sind).
Sie läuft auf Firebase Hosting im Projekt `briefing-cem`: https://briefing-cem.web.app

Veröffentlichen, im Ordner `app`:

    npx firebase-tools login
    npx firebase-tools deploy --only hosting

Ein Merge auf GitHub ändert die veröffentlichte App nicht von selbst.

## Vereine aus Gronau
Spielplan und Ergebnisse von SG Gronau (`sg`) und Turo d'Izlo II (`turo`) stehen in `newsbot/data/gronau.json` und werden von Hand gepflegt, weil FUSSBALL.DE automatisches Auslesen verbietet. Die App liest die Datei direkt von GitHub. Nach einer Änderung auf `main` muss nichts neu veröffentlicht werden.

    {"team": "sg", "date": "2027-03-07T15:00:00+01:00", "home": "SG Gronau", "away": "Gegner", "score": "3:1"}

`score` entfällt vor dem Spiel. Optional: `"status": "verlegt"` oder `"abgesagt"`. In der Sommerzeit endet `date` auf `+02:00`.

## Kurse
Der Reiter „Kurse“ unter Märkte zeigt Widgets von TradingView, ohne Schlüssel und ohne eigenen Server. Weitere Werte kommen in `public/index.html` in die Liste `QUOTES`. Welche Börsen in den Widgets frei sind, steht unter https://www.tradingview.com/widget-docs/markets/
