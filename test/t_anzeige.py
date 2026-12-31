"""Pegelanzeige: Schalter wird gespeichert, Seite kommt nur mit Schlüssel, Lage und Größe stimmen."""
import json, os, subprocess, sys, tempfile, urllib.error, urllib.request
A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, A)
from anzeige import masse, noetig, platz
D = tempfile.mkdtemp()
env = dict(os.environ, MITSCHRIFT_DATEN=D, MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1")
json.dump({"ordner": D + "/aufnahmen", "rechner": "ich"}, open(D + "/einstellungen.json", "w"))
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
        return json.loads(op.open(urllib.request.Request(b + pfad, None if d is None else json.dumps(d).encode(), h), timeout=30).read())

    s = api("/api/stand")
    pruef("Ab Werk aus", s["anzeige"] is False)
    pruef("Ohne Pegelabfrage bleibt das Mikrofon zu", s["quellen"] == {}, s["quellen"])
    pruef("Automatik ab Werk an", s["anzeige_auto"] is True)
    api("/api/einstellen", {"anzeige_auto": False})
    pruef("Automatik abschaltbar", api("/api/stand")["anzeige_auto"] is False)
    api("/api/einstellen", {"anzeige": True})
    pruef("Schalter wird gespeichert", api("/api/stand")["anzeige"] is True and json.load(open(D + "/einstellungen.json"))["anzeige"] is True)
    pruef("Seite mit Schlüssel", b"Bereit" in op.open(f"{b}/anzeige?k={k}").read())
    try:
        op.open(b + "/anzeige?k=falsch"); pruef("Seite ohne Schlüssel gesperrt", False)
    except urllib.error.HTTPError as e:
        pruef("Seite ohne Schlüssel gesperrt", e.code == 403, e.code)
finally:
    p.kill()
pruef("Größe folgt Spuren und Skalierung", masse(2, 100) == (280, 126) and masse(2, 200) == (560, 252), (masse(2, 100), masse(2, 200)))
pruef("Ohne Automatik immer sichtbar", noetig(False, None, False))
pruef("Automatik: nur Aufnahme bei verdecktem Fenster", [noetig(True, l, v) for l, v in ((None, False), (None, True), (1, False), (1, True))] == [False, False, False, True])
ja, nein, arbeit = lambda x, y: True, lambda x, y: False, (0, 0, 2560, 1400)
pruef("Gemerkte Stelle", platz([-1800, 40], 260, ja, arbeit) == (-1800, 40))
pruef("Bildschirm weg: oben rechts auf dem Hauptbildschirm", platz([4000, 40], 260, nein, arbeit) == (2276, 24), platz([4000, 40], 260, nein, arbeit))
import threading
from rekorder import lies_json, schreibe_json
fehler, ziel = [], D + "/gleichzeitig.json"

def schreiber():
    try:
        for i in range(60):
            schreibe_json(ziel, {"i": i})
    except Exception as e:
        fehler.append(e)

t = [threading.Thread(target=schreiber) for _ in range(4)]
[x.start() for x in t]; [x.join() for x in t]
pruef("Gleichzeitig speichern", not fehler and lies_json(ziel) == {"i": 59}, fehler[:1])
sys.exit(f)
