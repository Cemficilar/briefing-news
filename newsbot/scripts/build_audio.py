#!/usr/bin/env python3
"""Baut aus data/news.json das gesprochene Update für 8 und 20 Uhr (ein bis zwei Minuten).

Aufruf: build_audio.py <Ausgabeordner> <Modellordner>
Im Ausgabeordner liegen audio.json und die MP3-Dateien. Jeder Lauf erneuert das jeweils nächste Update.
So liegt um 8 und 20 Uhr immer eines bereit, auch wenn GitHub einen Lauf verspätet startet.
"""
import json, os, re, sys
from datetime import datetime, timedelta, timezone

from build_news import GERMAN, TZ, data_path, has_text, similar, toks

HOURS = (8, 20)          # deutsche Zeit, Sommerzeit eingeschlossen
VOICE = 5                # Stimme 0 bis 9 des Modells Supertonic 3 (5 = Männerstimme)
SPEED = 1.0              # schneller verschluckt die Stimme Wortenden
STEPS = 16               # Rechenschritte je Satz: mehr klingt sauberer, dauert länger
PAUSE = 0.42             # Sekunden zwischen zwei Absätzen
MAX_WORDS = 145          # mit Begrüßung und Überleitungen knapp zwei Minuten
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
NOT_SPOKEN = re.compile(r"[?|]|livestream|liveticker|newsticker|:newstime|\bvideos?\b|podcast|\bUCITS\b|\bETF\b.* (gesucht|gibt nach|zieht an|im plus|im minus|in grün|in rot|mit (ab|auf)schlägen)\b|\bETF \d[A-Z]\b|\bSwap\b|"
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

def speakable(s):
    """Zeichen entfernen oder ausschreiben, über die eine Computerstimme stolpert."""
    s = re.sub(r"[„“”\"«»`´*#]", "", s)
    s = re.sub(r"\s*\+\+\+\s*", " ", s)
    s = re.sub(r"\$\s?(\d+(?:[.,]\d+)*)\s?(K|Mio\.?|Mrd\.?)?(?!\w)", lambda m: m[1] + {"K": " Tausend", "Mi": " Millionen", "Mr": " Milliarden"}.get((m[2] or "")[:2], "") + " Dollar", s)
    s = re.sub(r"(\d)\s?Mio\b\.?", r"\1 Millionen", s)
    s = re.sub(r"(\d)\s?Mrd\b\.?", r"\1 Milliarden", s)
    s = re.sub(r"(\d)\s?%", r"\1 Prozent", s)
    s = re.sub(r"\s?€", " Euro", s)
    s = s.replace("MSCI", "M S C I").replace("iShares", "Ei-Schärs")
    s = re.sub(r"\s*&\s*", " und ", s)
    s = re.sub(r"\s+[-–—]+\s+", ", ", s)
    s = re.sub(r"\s*\([^)]*\)", "", s)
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
    date = f"{DAYS[slot.weekday()]}, dem {slot.day}. {MONTHS[slot.month - 1]}"
    out = [f"{'Guten Morgen' if morning else 'Guten Abend'}. Das ist dein Update von {date}."]
    last = None
    for cid, it in chosen:
        intro = "" if cid == last else (INTROS[cid] if last or cid == "politik-de" else INTROS[cid].replace("Und das", "Das")) + " "
        out.append(intro + spoken(it)); last = cid
    out.append("Das war das Wichtigste. " + ("Hab einen guten Tag." if morning else "Hab einen schönen Abend."))
    return out

def smooth(a, rate, np):
    """Stille am Rand abschneiden und Pausen kürzen. Das Modell setzt vor jeden Absatz rund eine halbe Sekunde
    Stille und macht auch mitten im Satz kleine Aussetzer; beides klingt abgehackt."""
    n = rate // 100  # Abschnitte von 10 Millisekunden
    level = np.sqrt((a[:len(a) // n * n].reshape(-1, n) ** 2).mean(axis=1))
    loud = np.flatnonzero(level >= level.max() * 0.015)
    if not len(loud): return a[:0]
    out, pos = [], max(loud[0] - 5, 0)
    for x, y in zip(loud, loud[1:]):
        gap = y - x - 1
        keep = 10 if 14 <= gap < 22 else min(gap, 32)
        if keep < gap:
            left, right = keep // 2, keep - keep // 2
            out.append(a[pos * n:(x + 1 + left) * n]); pos = y - right
    out.append(a[pos * n:(loud[-1] + 12) * n])
    # Schnittstellen 5 Millisekunden überblenden, damit nichts knackt
    f = rate // 200; ramp = np.linspace(0, 1, f, dtype=np.float32)
    for i, c in enumerate(out):
        c = out[i] = c.copy()
        c[:f] *= ramp; c[-f:] *= ramp[::-1]
    return np.concatenate(out)

def synthesize(parts, model_dir, path):
    """Spricht die Absätze, schreibt eine MP3 und gibt die Dauer in Sekunden zurück."""
    import lameenc, numpy as np, sherpa_onnx as so
    p = lambda n: os.path.join(model_dir, n)
    tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(num_threads=os.cpu_count() or 2,
        supertonic=so.OfflineTtsSupertonicModelConfig(
            duration_predictor=p("duration_predictor.int8.onnx"), text_encoder=p("text_encoder.int8.onnx"),
            vector_estimator=p("vector_estimator.int8.onnx"), vocoder=p("vocoder.int8.onnx"),
            tts_json=p("tts.json"), unicode_indexer=p("unicode_indexer.bin"), voice_style=p("voice.bin")))))
    cfg = so.GenerationConfig()
    cfg.sid, cfg.speed, cfg.num_steps, cfg.extra = VOICE, SPEED, STEPS, {"lang": "de"}
    chunks = []
    for part in parts:
        a = np.asarray(tts.generate(part, cfg).samples, dtype=np.float32)
        if not len(a): raise RuntimeError(f"Kein Ton für: {part}")
        a = smooth(a, tts.sample_rate, np)
        chunks += [a, np.zeros(int(tts.sample_rate * PAUSE), dtype=np.float32)]
    audio = np.concatenate(chunks)
    audio = audio / max(float(np.abs(audio).max()), 1e-6) * 0.89
    enc = lameenc.Encoder()
    enc.set_bit_rate(64); enc.set_in_sample_rate(tts.sample_rate); enc.set_channels(1); enc.set_quality(2)
    mp3 = enc.encode((audio * 32767).astype("<i2").tobytes()) + enc.flush()
    with open(path, "wb") as f: f.write(mp3)
    return round(len(audio) / tts.sample_rate)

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
    out_dir, model_dir = sys.argv[1:3]
    os.makedirs(out_dir, exist_ok=True)
    with open(data_path(), encoding="utf-8") as f: data = json.load(f)
    build(data, out_dir, datetime.now(timezone.utc), lambda parts, path: synthesize(parts, model_dir, path))

if __name__ == "__main__":
    main()
