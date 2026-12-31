"""Vorlagen aus Textbausteinen, Schreibweisen und Mail-Stil: speichern, als Datei verschicken, wieder einlesen."""
import json, os, re, subprocess, sys, time

from rekorder import lies_json, schreibe_json


def _pruefe(v):
    if not (isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].strip() and isinstance(v.get("words", ""), str)
            and isinstance(v.get("mailStil", ""), str) and isinstance(v.get("inAufnahmen", []), list)
            and len(v.get("words", "")) <= 20000 and len(v.get("mailStil", "")) <= 20000):
        raise ValueError("Das ist keine gültige Vorlage")
    return {"name": v["name"].strip()[:60], "words": v.get("words", ""), "mailStil": v.get("mailStil", ""),
            "inAufnahmen": [str(x)[:80] for x in v.get("inAufnahmen", [])[:200]]}


def liste(daten):
    return lies_json(os.path.join(daten, "wortvorlagen.json"), [])


def setze(daten, neu):
    if not isinstance(neu, list) or len(neu) > 100:
        raise ValueError("Zu viele Vorlagen")
    neu = [_pruefe(v) for v in neu]
    # nichts geht verloren: was wegfällt oder sich ändert, wandert ins Archiv
    weg = [v for v in liste(daten) if v not in neu]
    if weg:
        with open(os.path.join(daten, "wortvorlagen-archiv.jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps({"zeit": int(time.time()), **v}, ensure_ascii=False) + "\n" for v in weg)
    schreibe_json(os.path.join(daten, "wortvorlagen.json"), neu)
    return neu


def verschicke(v):
    """Als Datei in „Downloads“ legen und dort zeigen. Nichts wird überschrieben."""
    v = _pruefe(v)
    o = os.environ.get("NOKTA_DOWNLOADS") or os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(o, exist_ok=True)
    stamm = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", v["name"]).strip(" .") or "Vorlage"
    p, i = os.path.join(o, f"{stamm}.ymshwoerter.json"), 1
    while os.path.exists(p):
        i += 1
        p = os.path.join(o, f"{stamm} ({i}).ymshwoerter.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"art": "ymshNokta Wortvorlage", **v}, f, ensure_ascii=False, indent=2)
    if not os.environ.get("MITSCHRIFT_OHNE_FENSTER"):
        subprocess.Popen(f'explorer /select,"{p}"' if sys.platform == "win32" else ["open", "-R", p])
    return p
