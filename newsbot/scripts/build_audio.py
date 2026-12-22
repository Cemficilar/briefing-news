#!/usr/bin/env python3
"""Baut aus data/news.json das gesprochene Update für 8 und 20 Uhr (ein bis zwei Minuten).

Aufruf: build_audio.py <Ausgabeordner>
Im Ausgabeordner liegen audio.json und die MP3-Dateien. Jeder Lauf erneuert das jeweils nächste Update.
So liegt um 8 und 20 Uhr immer eines bereit, auch wenn GitHub einen Lauf verspätet startet.
"""
import json, os, re, sys
from datetime import datetime, timedelta, timezone

from build_news import GERMAN, TZ, data_path, has_text, similar, toks

HOURS = (8, 20)          # deutsche Zeit, Sommerzeit eingeschlossen
MODEL = "german_24l"     # Pocket TTS von Kyutai; "german" ist schneller, spricht aber undeutlicher
VOICE = "juergen"
PAUSE = 0.3              # Sekunden zwischen zwei Absätzen
MAX_WORDS = 145          # mit Begrüßung und Überleitungen rund eineinhalb Minuten
MIN_WORDS = 110          # darunter dürfen Meldungen aus dem vorigen Update noch einmal vorkommen
MAX_ITEMS = 10
MAX_PER_CAT = 2
MAX_AGE_H = 24

# Reihenfolge und Überleitungen im Vortrag
INTROS = {
    "politik-de": "Wir beginnen in Deutschland.",
    "global": "Und das passiert in der Welt.",
    "stoerungen": "Bei den Störungen gibt es Folgendes.",
    "ki": "Weiter geht es mit künstlicher Intelligenz.",
    "krypto": "Jetzt zum Kryptomarkt.",
    "ipos": "Bei den Börsengängen gibt es Neues.",
    "etfs": "Und zum Schluss die ETFs.",
}
DAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]

# Überschriften, die vorgelesen nichts erzählen: Fragen, Kurslisten, Sendungsseiten, Ratgeber
NOT_SPOKEN = re.compile(r"[?|]|(hier|jetzt|live) (anschauen|ansehen)|im stream\b|\b(folge|staffel|episode|teil) \d|\(\d+/\d+\)|\bS\d+E\d+|tagesschau24|im vergleich\b|\d+ (antworten|tipps|fragen)\b|livestream|liveticker|newsticker|:newstime|\bvideos?\b|podcast|\bUCITS\b|\bETF\b.* (gesucht|gibt nach|zieht an|im plus|im minus|in grün|in rot|mit (ab|auf)schlägen)\b|\bETF \d[A-Z]\b|\bSwap\b|"
    r"wissen müssen|jetzt wissen|stecken könnte|dahinter\s?steckt|das (musst|müssen) |\bso (geht|geht's|funktioniert)|& co\b|-aktie\b|\baktie:|am (vormittag|mittag|nachmittag)$|"
    r"(^|[:–-] )(warum|wieso|weshalb|wie|was|wann|wer|wo|wenn|so|welche) |welche \w+ das hat|\bETF\b.* (fällt|steigt)$", re.I)
ENGLISH = re.compile(r"\b(the|of|to|on|for|with|says?|after|from|its?|by|at|and|is|are|has|have)\b", re.I)
ENGLISH_FEEDS = {"cointelegraph", "decrypt", "techcrunch", "the verge", "bbc news", "al jazeera"}
BYLINE = re.compile(r"\s*\bVon( [A-ZÄÖÜ][\w.-]+){2,3}\.?$")
W = {"high": 0, "medium": 1, "low": 2}

def slots(now):
    """(laufendes, nächstes) Update als Zeitpunkte in deutscher Zeit."""
    local = now.astimezone(TZ)
    all_ = [datetime(d.year, d.month, d.day, h, tzinfo=TZ)
            for d in (local.date() + timedelta(days=o) for o in (-1, 0, 1)) for h in HOURS]
    return max(s for s in all_ if s <= now), min(s for s in all_ if s > now)

def is_german(text):
    g = len(GERMAN.findall(text)) + len(re.findall(r"[äöüß]", text, re.I))
    return g > len(ENGLISH.findall(text)) or (g == 0 and not ENGLISH.search(text))

def title_ok(it):
    if any(s["name"].lower() in ENGLISH_FEEDS for s in it["sources"][:1]) and not GERMAN.search(it["title"]): return False
    return not NOT_SPOKEN.search(it["title"]) and is_german(it["title"])

ONES = "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split()
TENS = "_ _ zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig".split()

def words(n):
    """Ganze Zahl als deutsches Zahlwort."""
    if n < 20: return ONES[n]
    if n < 100: return ("" if n % 10 == 0 else ("ein" if n % 10 == 1 else ONES[n % 10]) + "und") + TENS[n // 10]
    for size, name in ((10**9, " Milliarde"), (10**6, " Million"), (1000, "tausend"), (100, "hundert")):
        if n >= size:
            k, rest = divmod(n, size)
            if size > 1000:
                head = ("eine" if k == 1 else words(k)) + name + ("" if k == 1 else "n" if name.endswith("e") else "en")
                return head + (" " + words(rest) if rest else "")
            head = "ein" if k == 1 else words(k)
            return (head[:-1] if head.endswith("eins") else head) + name + (words(rest) if rest else "")

def ordinal(n):
    """22 -> zweiundzwanzigsten (für Datumsangaben)."""
    w = words(n)
    return {"eins": "ersten", "drei": "dritten", "sieben": "siebten", "acht": "achten"}.get(w) or w + ("ten" if n < 20 else "sten")

def spell_numbers(s):
    """Ziffern ausschreiben; die Stimme liest sie sonst falsch vor."""
    s = re.sub(r"\b(\d{1,2})\. (?=(" + "|".join(MONTHS) + r")\b)", lambda m: ordinal(int(m[1])) + " ", s)
    s = re.sub(r"\b(\d{1,2})[:.](\d\d) Uhr", lambda m: words(int(m[1])).replace("eins", "ein") + " Uhr" + (" " + words(int(m[2])) if int(m[2]) else ""), s)
    s = re.sub(r"\b1[1-9]\d\d\b(?![.,]\d)", lambda m: words(int(m[0][:2])) + "hundert" + (words(int(m[0][2:])) if int(m[0][2:]) else ""), s)
    # Versionsnummern wie 5.6
    s = re.sub(r"(?<![\w.,])(\d{1,2})\.(\d{1,2})(?![\w.,]*\d)", lambda m: f"{words(int(m[1]))} Punkt {words(int(m[2]))}", s)
    def number(m):
        whole, _, dec = m[0].partition(",")
        w = words(int(whole.replace(".", ""))) if len(whole) < 14 else whole
        return w + (" Komma " + " ".join(ONES[int(c)] for c in dec) if dec else "")
    s = re.sub(r"(?<![\w.,])(\d{1,3}(\.\d{3})+|\d+)(,\d+)?(?!\w)", number, s)
    s = re.sub(r"\beins (?=(Million|Milliarde|Prozent|Dollar|Euro))", "ein ", s)
    return s.replace("ein Million", "eine Million").replace("ein Milliarde", "eine Milliarde")

# Abkürzungen und Namen, die die Stimme sonst falsch liest
SAID = {"KI": "Ka-I", "MSCI": "M S C I", "OpenAI": "Open Ey-Ei"}

def speakable(s):
    """Zeichen entfernen oder ausschreiben, über die eine Computerstimme stolpert."""
    s = re.sub(r"[„“”\"«»`´*#]", "", s)
    s = re.sub(r"\s*\+\+\+\s*", " ", s)
    s = re.sub(r"\$\s?(\d+(?:[.,]\d+)*)\s?(K|Mio\.?|Mrd\.?)?(?!\w)", lambda m: m[1] + {"K": " Tausend", "Mi": " Millionen", "Mr": " Milliarden"}.get((m[2] or "")[:2], "") + " Dollar", s)
    s = re.sub(r"(?<![\d.,])1 (Mio\b\.?|Millionen)", "eine Million", s)
    s = re.sub(r"(?<![\d.,])1 (Mrd\b\.?|Milliarden)", "eine Milliarde", s)
    s = re.sub(r"(\d)\s?Mio\b\.?", r"\1 Millionen", s)
    s = re.sub(r"(\d)\s?Mrd\b\.?", r"\1 Milliarden", s)
    s = re.sub(r"(\d)\s?%", r"\1 Prozent", s)
    s = re.sub(r"\s?€", " Euro", s)
    s = re.sub(r"\s*&\s*", " und ", s)
    s = re.sub(r"\s+[-–—]+\s+", ", ", s)
    s = re.sub(r"\s*\([^)]*\)", "", s)
    for word, said in SAID.items(): s = re.sub(rf"\b{word}(?=s?\b)", said, s)
    s = spell_numbers(s)
    return re.sub(r"\s+", " ", s).strip()

def sentence(s):
    s = speakable(s).rstrip(" ,;:")
    return s if s[-1:] in ".!" else s + "."

def first_sentences(text, limit=32):
    """Ganze Sätze bis höchstens `limit` Wörter; am Ende abgeschnittene Sätze entfallen."""
    out, n = [], 0
    for s in re.findall(r".+?(?<!\d)(?<!\b[A-Za-z])[.!?](?=\s+[A-ZÄÖÜ]|$)", text):
        n += len(s.split())
        if n > limit or "…" in s: break
        if "?" not in s: out.append(s.strip())
    return " ".join(out)

def flowing(title):
    """Doppelpunkt nach einem Stichwort ergibt beim Vorlesen eine lange Pause: Stichwort weglassen, wenn es
    im Satz ohnehin vorkommt, sonst mit Komma anschließen."""
    head, sep, rest = title.partition(": ")
    if not sep or len(head.split()) > 3: return title
    return rest if toks(head) and toks(head) <= toks(rest) else f"{head}, {rest}"

def spoken(it):
    text = sentence(flowing(speakable(it["title"])))
    if has_text(it) and is_german(it["summary"]):
        more = first_sentences(BYLINE.sub("", it["summary"]))
        if more: text += " " + speakable(more)
    return text

def pick(data, slot, already=()):
    """Die wichtigsten Meldungen, die sich vorlesen lassen: Wichtigkeit, Anzahl Quellen, Aktualität.
    Was schon im vorigen Update vorkam, kommt nur dran, wenn es sonst zu kurz würde."""
    told = [toks(t) for t in already]
    all_ = []
    for c in data["categories"]:
        if c["id"] not in INTROS: continue
        for it in c["items"]:
            age = (slot - datetime.fromisoformat(it["time"])).total_seconds() / 3600
            if age > MAX_AGE_H or not title_ok(it): continue
            old = any(similar(toks(it["title"]), t) for t in told)
            all_.append(((old, W.get(it["importance"], 1), -len(it["sources"]), age), c["id"], it))
    all_.sort(key=lambda x: x[0])
    chosen, per, words = [], {}, 0
    # Erst je Thema die wichtigste Meldung, dann auffüllen, bis die Zeit voll ist
    for repeat, limit in [(r, n) for r in (False, True) for n in range(1, MAX_PER_CAT + 1)]:
        if repeat and words >= MIN_WORDS: break
        for rank, cid, it in all_:
            if rank[0] and not repeat: continue
            if len(chosen) >= MAX_ITEMS: break
            if per.get(cid, 0) >= limit or any(it is x for _, x in chosen): continue
            if any(similar(toks(it["title"]), toks(x["title"])) for _, x in chosen): continue
            n = len(spoken(it).split())
            if words + n > MAX_WORDS: continue
            chosen.append((cid, it)); per[cid] = per.get(cid, 0) + 1; words += n
    order = list(INTROS)
    chosen.sort(key=lambda x: order.index(x[0]))  # stabil: innerhalb eines Themas bleibt die Rangfolge
    return chosen

def script(chosen, slot):
    """Absätze des Vortrags; zwischen Absätzen macht die Stimme eine Pause."""
    morning = slot.hour < 12
    date = f"{DAYS[slot.weekday()]}, dem {ordinal(slot.day)} {MONTHS[slot.month - 1]}"
    out = [f"{'Guten Morgen' if morning else 'Guten Abend'}. Das ist dein Update von {date}."]
    last = None
    for cid, it in chosen:
        intro = "" if cid == last else (INTROS[cid] if last or cid == "politik-de" else INTROS[cid].replace("Und das", "Das")) + " "
        out.append(intro + spoken(it)); last = cid
    out.append("Das war das Wichtigste. " + ("Hab einen guten Tag." if morning else "Hab einen schönen Abend."))
    return out

def plausible(seconds, text):
    """Das Modell bricht selten zu früh ab oder redet weiter; beides fällt an der Dauer auf."""
    n = len(text)
    return n * 0.035 <= seconds <= n * 0.12 + 2

def synthesize(parts, path):
    """Spricht die Absätze, schreibt eine MP3 und gibt die Dauer in Sekunden zurück."""
    import lameenc, numpy as np
    from pocket_tts import TTSModel
    tts = TTSModel.load_model(language=MODEL)
    voice = tts.get_state_for_audio_prompt(VOICE)
    rate, chunks = tts.sample_rate, []
    for part in parts:
        for _ in range(3):
            a = tts.generate_audio(voice, part).numpy().astype(np.float32)
            if plausible(len(a) / rate, part): break
            print(f"Dauer unplausibel ({len(a) / rate:.1f} s), neuer Versuch: {part}")
        else:
            raise RuntimeError(f"Kein brauchbarer Ton für: {part}")
        chunks += [a, np.zeros(int(rate * PAUSE), dtype=np.float32)]
    audio = np.concatenate(chunks)
    audio = audio / max(float(np.abs(audio).max()), 1e-6) * 0.89
    enc = lameenc.Encoder()
    enc.set_bit_rate(64); enc.set_in_sample_rate(rate); enc.set_channels(1); enc.set_quality(2)
    mp3 = enc.encode((audio * 32767).astype("<i2").tobytes()) + enc.flush()
    with open(path, "wb") as f: f.write(mp3)
    return round(len(audio) / rate)

def load_index(out_dir):
    try:
        with open(os.path.join(out_dir, "audio.json"), encoding="utf-8") as f:
            return json.load(f)["updates"]
    except (OSError, ValueError, KeyError):
        return []

def build(data, out_dir, now, speak):
    """Erneuert das nächste Update und holt das laufende nach, falls es fehlt. `speak(parts, path)` liefert die Dauer."""
    before = load_index(out_dir)
    current, following = slots(now)
    updates = {u["slot"]: u for u in before}
    todo = [following] if current.isoformat() in updates else [current, following]
    for slot in todo:
        prev = [t for u in updates.values() if datetime.fromisoformat(u["slot"]) < slot for t in u["titles"]]
        chosen = pick(data, slot, prev)
        if len(chosen) < 3:
            print(f"::warning title=Audio-Update::Nur {len(chosen)} passende Meldungen für {slot:%d.%m. %H Uhr}, kein neues Audio.")
            continue
        parts = script(chosen, slot)
        name = f"{slot:%Y-%m-%d-%H}-{now:%d%H%M}.mp3"
        seconds = speak(parts, os.path.join(out_dir, name))
        updates[slot.isoformat()] = {"slot": slot.isoformat(), "file": name, "seconds": seconds,
            "generatedAt": now.astimezone(TZ).isoformat(timespec="seconds"),
            "titles": [it["title"] for _, it in chosen], "text": "\n\n".join(parts)}
        print(f"{name}: {len(chosen)} Meldungen, {seconds} Sekunden")
    # Behalten: das nächste, das laufende und das davor
    keep = sorted(updates.values(), key=lambda u: datetime.fromisoformat(u["slot"]))[-3:]
    with open(os.path.join(out_dir, "audio.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": 1, "updates": keep}, f, ensure_ascii=False, indent=1)
    # Dateien des vorigen Stands bleiben einen Lauf länger, weil GitHub audio.json einige Minuten zwischenspeichert
    used = {u["file"] for u in keep + before}
    for n in os.listdir(out_dir):
        if n.endswith(".mp3") and n not in used: os.remove(os.path.join(out_dir, n))

def main():
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)
    with open(data_path(), encoding="utf-8") as f: data = json.load(f)
    build(data, out_dir, datetime.now(timezone.utc), synthesize)

if __name__ == "__main__":
    main()
