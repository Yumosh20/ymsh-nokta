"""Bereich Diktat: nur die eigenen Schlüssel ändern, Unlesbares nie überschreiben, Verlauf neueste zuerst. Ohne echtes ymshTalk."""
import json, os, subprocess, sys, tempfile, urllib.error, urllib.request
A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
D, T = tempfile.mkdtemp(), tempfile.mkdtemp()
env = dict(os.environ, MITSCHRIFT_DATEN=D, MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1", YUMOSH_TALK_DATEN=T, YUMOSH_TALK_PROGRAMM=T + "/fehlt.exe", YUMOSH_TALK_MODELLE=T + "/modelle", NOKTA_DOWNLOADS=T + "/downloads")
os.makedirs(T + "/modelle")
for m in ("large-v3", "large-v3-turbo", "silero-vad"):
    open(f"{T}/modelle/ggml-{m}.bin", "w").close()
json.dump({"ordner": D + "/aufnahmen", "rechner": "ich"}, open(D + "/einstellungen.json", "w"))
E = T + "/einstellungen-v2.json"
json.dump({"hotkey": "PageDown", "hotLabel": "Bild ↓", "model": "large-v3", "accent": "#a53f09", "mode": "toggle", "words": "Claude"}, open(E, "w", encoding="utf-8"))
open(T + "/verlauf.jsonl", "w", encoding="utf-8").write('{"zeit":1,"text":"eins"}\nkaputt\n[1]\n{"zeit":2,"text":"zwei ä"}\n')
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
f = 0

def pruef(n, ok, z=""):
    global f
    print("OK  " if ok else "FEHL", n, z); f += not ok

p = subprocess.Popen([sys.executable, A + "/main.py"], env=env, stdout=subprocess.PIPE, text=True)
try:
    b, k = p.stdout.readline().strip().split("/?k=")

    def api(pfad, d=None):
        h = {"X-Mitschrift": k, **({} if d is None else {"Content-Type": "application/json"})}
        try:
            return json.loads(op.open(urllib.request.Request(b + pfad, None if d is None else json.dumps(d).encode(), h), timeout=30).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    s = api("/api/diktat")
    pruef("Verlauf neueste zuerst, Kaputtes übergangen", [x["text"] for x in s["verlauf"]] == ["zwei ä", "eins"], s["verlauf"])
    pruef("Tastenkürzel wird angezeigt", s["einstellungen"]["hotLabel"] == "Bild ↓")
    api("/api/diktat", {"setze": {"mode": "hold", "words": "yu mosh = yumosh\nGruß = Viele Grüße\\nyumosh"}})
    d = json.load(open(E, encoding="utf-8"))
    pruef("Geändert", d["mode"] == "hold" and d["words"].startswith("yu mosh"), d["mode"])
    pruef("Fremde Schlüssel bleiben", (d["hotkey"], d["model"], d["accent"]) == ("PageDown", "large-v3", "#a53f09"))
    pruef("Fremde Schlüssel nicht änderbar", "fehler" in api("/api/diktat", {"setze": {"geheim": "x"}}) and "geheim" not in json.load(open(E, encoding="utf-8")))
    api("/api/diktat", {"setze": {"hotkey": "Control+KeyD", "hotLabel": "Strg + D", "theme": "glas", "uiScale": 150, "frost": 20}})
    d = json.load(open(E, encoding="utf-8"))
    pruef("Taste, Theme, Größe und Glas speicherbar", (d["hotkey"], d["theme"], d["uiScale"], d["frost"]) == ("Control+KeyD", "glas", 150, 20))
    pruef("Werte außerhalb abgelehnt", all("fehler" in api("/api/diktat", {"setze": x}) for x in ({"uiScale": 900}, {"accent": "rot"}, {"theme": "bunt"}, {"frost": True})))
    pruef("Modellliste ohne silero, turbo zuerst", api("/api/diktat")["modelle"] == ["large-v3-turbo", "large-v3"], api("/api/diktat")["modelle"])
    open(T + "/stil-mail.md", "w", encoding="utf-8").write("alt")
    api("/api/diktat", {"setze": {"mailStil": "Kurz, per Du."}})
    api("/api/diktat", {"setze": {"mailHotkey": "", "mailHotLabel": ""}})
    pruef("Mail-Stil gespeichert, vorige Fassung bleibt", open(T + "/stil-mail.md", encoding="utf-8").read() == "Kurz, per Du." and open(T + "/stil-mail.md.alt").read() == "alt" and api("/api/diktat")["mailStil"] == "Kurz, per Du.")
    pruef("Mail-Taste abschaltbar", json.load(open(E, encoding="utf-8"))["mailHotkey"] == "" and "mailStil" not in json.load(open(E, encoding="utf-8")))
    api("/api/diktat", {"setze": {"cancelHotkey": "", "cancelHotLabel": "", "holdCancel": False}})
    d = json.load(open(E, encoding="utf-8"))
    pruef("Abbrechen-Taste und Halten speicherbar", (d["cancelHotkey"], d["holdCancel"]) == ("", False))
    api("/api/diktat", {"setze": {"warn": "auswahl", "warnMonitors": ["\\\\.\\DISPLAY2"]}})
    d = json.load(open(E, encoding="utf-8"))
    pruef("Warnung und Bildschirme speicherbar", (d["warn"], d["warnMonitors"]) == ("auswahl", ["\\\\.\\DISPLAY2"]))
    pruef("Unbekannte Warnart abgelehnt", all("fehler" in api("/api/diktat", {"setze": x}) for x in ({"warn": "blau"}, {"warnMonitors": [1]})))
    json.dump([{"name": "A", "label": "Bildschirm 1", "primary": True}], open(T + "/monitore.json", "w"))
    pruef("Bildschirmliste kommt an", api("/api/diktat")["monitore"] == [{"name": "A", "label": "Bildschirm 1", "primary": True}])
    pruef("Falscher Wert abgelehnt", "fehler" in api("/api/diktat", {"setze": {"copy": "ja"}}))
    V = os.path.join(T, "verlauf.jsonl")
    open(V, "w", encoding="utf-8").write('{"zeit":1,"text":"eins"}\n{"zeit":2,"text":"zwei","abgebrochen":true}\n')
    pruef("Abgebrochenes ist im Verlauf markiert", [(x["text"], x["abgebrochen"]) for x in api("/api/diktat")["verlauf"]] == [("zwei", True), ("eins", False)])
    a = api("/api/diktat", {"verlauf_leeren": True})["wert"]["archiv"]
    pruef("Zurücksetzen archiviert", api("/api/diktat")["verlauf"] == [] and os.path.isfile(os.path.join(T, a)), a)
    open(V, "w", encoding="utf-8").write('{"zeit":3,"text":"drei"}\n')
    api("/api/diktat", {"verlauf_zurueck": a})
    pruef("Rückgängig setzt Altes vor Neues", [x["text"] for x in api("/api/diktat")["verlauf"]] == ["drei", "zwei", "eins"])
    pruef("Fremder Archivname abgelehnt", "fehler" in api("/api/diktat", {"verlauf_zurueck": "../einstellungen-v2.json"}))
    v = {"name": "Uni: Test", "words": "meine Mail = a@b.de", "mailStil": "kurz", "inAufnahmen": ["meine Mail"]}
    r = api("/api/wortvorlagen", {"liste": [v]})
    pruef("Vorlage speichern", api("/api/wortvorlagen")["liste"] == [v], r)
    z = api("/api/wortvorlagen", {"verschicken": v})["wert"]
    pruef("Vorlage als Datei", json.load(open(z, encoding="utf-8"))["art"] == "ymshNokta Wortvorlage" and os.path.basename(z) == "Uni Test.ymshwoerter.json", z)
    api("/api/wortvorlagen", {"liste": []})
    pruef("Entfernte Vorlage liegt im Archiv", "Uni: Test" in open(D + "/wortvorlagen-archiv.jsonl", encoding="utf-8").read())
    pruef("Unsinn abgelehnt", "fehler" in api("/api/wortvorlagen", {"liste": [{"name": 3}]}))
    pruef("Ohne ymshTalk kein Start", "fehlt" in api("/api/diktat", {"oeffne": True}).get("fehler", ""))
    open(E, "w").write('{"halb')
    r = api("/api/diktat", {"setze": {"mode": "toggle"}})
    pruef("Unlesbare Datei bleibt unangetastet", "fehler" in r and open(E).read() == '{"halb', r)
    pruef("und die Ansicht sagt es", api("/api/diktat")["fehler"])
finally:
    p.kill()
sys.exit(f)
