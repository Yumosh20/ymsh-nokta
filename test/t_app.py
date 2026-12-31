"""Ganze App ohne Fenster mit nachgebildeten Geräten."""
import json, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request
import numpy as np, soundfile as sf
A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
D = tempfile.mkdtemp()
O = D + "/aufnahmen"
os.makedirs(D + "/d")
json.dump({"ordner": O, "rechner": "ich", "hinweis_gelesen": True, "auto_transkript": False, "modus": "vorlesung", "systeme": {"vorlesung": {}, "online": {}, "meeting": {"system": {"art": "ausgabe", "id": "Alt"}}, "auto": {}}}, open(D + "/d/einstellungen.json", "w"))
env = dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1")
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

class App:
    def __init__(s):
        s.p = subprocess.Popen([sys.executable, A + "/main.py"], env=env, stdout=subprocess.PIPE, text=True)
        u = s.p.stdout.readline().strip(); s.b, s.k = u.split("/?k=")
    def __call__(s, pfad, d=None, kopf={}, roh=False):
        h = {"X-Mitschrift": s.k, **kopf}
        if d is not None: h["Content-Type"] = "application/json"
        r = op.open(urllib.request.Request(s.b + pfad, None if d is None else json.dumps(d).encode(), h), timeout=30)
        b = r.read()
        return (r.status, b) if roh else json.loads(b)

def pruef(n, ok, z=""):
    print("OK  " if ok else "FEHL", n, z); pruef.f += not ok
pruef.f = 0

def aufnehmen(a, sek, mik={}, sy={}, system=True, mitte=None):
    a("/api/einstellen", {"mikrofon": {"art": "mikrofon", "id": "", **mik}}); da = "system" in a("/api/stand")["spuren"]
    if system: a("/api/einstellen", {"system": {**({"rolle": "system"} if da else {}), "quelle": {"art": "ausgabe", "id": "", **sy}}})
    elif da: a("/api/einstellen", {"spur_weg": "system"})
    for _ in range(4): a("/api/stand?pegel=1"); time.sleep(.3)
    a("/api/start", {"titel": "Test/..\\x", "kurs": "Kurs"})
    t = time.time()
    while time.time() - t < sek:
        a("/api/stand?pegel=1"); time.sleep(.2)
        if mitte and time.time() - t > sek / 2: mitte(); mitte = None
    i = a("/api/stopp", {})["wert"]
    for _ in range(100):
        m = next(x for x in a("/api/liste") if x["id"] == i)
        if m["status"] in ("fertig", "fehler"): return m
        time.sleep(.1)
    return m

def ton(m, r):
    b = f"{O}/{m['id']}/{r}"; return sf.read(b + (".opus" if os.path.exists(b + ".opus") else ".flac"), dtype="float32")[0]
def freq(y):
    y = y[:48000 * 2]; return np.argmax(np.abs(np.fft.rfft(y * np.hanning(len(y))))) * 48000 / len(y)

a = App()
c = json.load(open(D + "/d/einstellungen.json"))["live"]; pruef("Alte Modi werden zu einem", c["systeme"]["system"]["id"] == "Alt" and c["mikrofon"], c)
m = aufnehmen(a, 6, {"freq": 440, "rate": 44100}, {"freq": 1000})
x, y = ton(m, "mikrofon"), ton(m, "system")
pruef("Zwei Spuren gleich lang", m["status"] == "fertig" and abs(len(x) - len(y)) <= 1 and 5.8 < m["dauer"] < 6.8, m["dauer"])
pruef("Spuren sauber getrennt, 44,1 kHz richtig umgerechnet", abs(freq(x) - 440) < 2 and abs(freq(y) - 1000) < 2, (freq(x), freq(y)))
pruef("Keine Zwischenrufe", not m["ereignisse"], m["ereignisse"])
m = aufnehmen(a, 12, {"tod": 5}, {"haenger": 5})
x, y = ton(m, "mikrofon"), ton(m, "system")
pruef("Gerät fällt aus und hängt: läuft weiter", any("wieder" in e["text"] for e in m["ereignisse"]) and np.abs(x[-48000:]).max() > .1 and np.abs(y[-48000 * 2:]).max() > .1 and abs(len(x) - len(y)) <= 1, [e["text"] for e in m["ereignisse"]])
m = aufnehmen(a, 6, system=False, mitte=lambda: (a("/api/pause", {"an": True}), time.sleep(2), a("/api/pause", {"an": False})))
pruef("Pause zählt nicht mit, nur Mikrofon", 3.5 < m["dauer"] < 4.7 and len(m["spuren"]) == 1, m["dauer"])
m = aufnehmen(a, 4)
s, b = a(f"/ton?id={urllib.parse.quote(m['id'])}&rolle=mikrofon", kopf={"Range": "bytes=10-19"}, roh=True)
pruef("Springen im Ton", s == 206 and len(b) == 10)
def verboten(f):
    try: f(); return False
    except urllib.error.HTTPError as e: return e.code in (400, 403)
pruef("Fremdzugriff gesperrt", verboten(lambda: a("/api/liste", kopf={"X-Mitschrift": "x"})) and verboten(lambda: a("/ton?id=../d&rolle=mikrofon")) and verboten(lambda: a("/api/liste", kopf={"Host": "boese.de"})))
a("/api/aendern", {"id": m["id"], "titel": "Neu"})
pruef("Umbenennen", any(x["titel"] == "Neu" for x in a("/api/liste")))
# Mehrere Systemspuren
a("/api/einstellen", {"spur_weg": "system"})
a("/api/einstellen", {"system": {"quelle": {"art": "programm", "id": "Zoom", "freq": 700}}})
a("/api/einstellen", {"system": {"quelle": {"art": "programm", "id": "Chrome", "freq": 1500}}})
def spaeter():
    a("/api/einstellen", {"system": {"quelle": {"art": "programm", "id": "Spotify", "freq": 2500}}})
pruef("Vorlesung mit zwei Systemspuren", list(a("/api/stand")["spuren"]) == ["mikrofon", "system", "system2"])
for _ in range(4): a("/api/stand?pegel=1"); time.sleep(.3)
a("/api/start", {}); time.sleep(4); spaeter()
pruef("Entfernen während der Aufnahme gesperrt", verboten(lambda: a("/api/einstellen", {"spur_weg": "system"})))
time.sleep(5); i = a("/api/stopp", {})["wert"]
for _ in range(150):
    m = next(x for x in a("/api/liste") if x["id"] == i)
    if m["status"] == "fertig": break
    time.sleep(.1)
T = {s["rolle"]: ton(m, s["rolle"]) for s in m["spuren"]}
pruef("Vier Spuren gleich lang", len(T) == 4 and max(map(len, T.values())) - min(map(len, T.values())) <= 1, {k: len(v) for k, v in T.items()})
pruef("Jede Spur hat nur ihren Ton", [round(freq(T[k][-48000 * 3:])) for k in ("mikrofon", "system", "system2", "system3")] == [440, 700, 1500, 2500])
st = np.flatnonzero(np.abs(T["system3"]) > .05)[0] / 48000
pruef("Später ergänzte Spur beginnt mit Stille an der richtigen Stelle", 3.9 < st < 5.5, st)
spaeter(); pruef("Höchstens 4 Systemspuren", verboten(spaeter))
for x in ("system4", "system3", "system2", "system"): a("/api/einstellen", {"spur_weg": x})
pruef("Spuren entfernen", list(a("/api/stand")["spuren"]) == ["mikrofon"])
pruef("Letzte Spur bleibt", verboten(lambda: a("/api/einstellen", {"spur_weg": "mikrofon"})))
a("/api/einstellen", {"system": {"quelle": {"art": "ausgabe", "id": ""}}}); a("/api/einstellen", {"spur_weg": "mikrofon"}); x = list(a("/api/stand")["spuren"]); a("/api/einstellen", {"mikrofon_an": True}); pruef("Mikrofon weg und wieder da", x == ["system"] and list(a("/api/stand")["spuren"]) == ["mikrofon", "system"])
# Zweiter Start
r = subprocess.run([sys.executable, A + "/main.py"], env=env, capture_output=True, text=True, timeout=10)
pruef("Zweiter Start öffnet keine zweite App", r.returncode == 0 and not r.stdout)
# Harter Absturz
a("/api/start", {"titel": "Absturz"}); time.sleep(5)
i = a("/api/stand")["aufnahme"]["id"]
import psutil; kinder = psutil.Process(a.p.pid).children()
a.p.kill(); a.p.wait(); time.sleep(3)
pruef("Keine Geisterprozesse nach Absturz", kinder and not any(k.is_running() and k.status() != "zombie" for k in kinder))
fremd = O + "/fremd"; os.makedirs(fremd)
json.dump({"id": "fremd", "titel": "", "kurs": "", "modus": "meeting", "start": "2026-01-01T10:00:00+01:00", "dauer": 5, "status": "aufnahme", "rechner": "mac", "spuren": [], "ereignisse": []}, open(fremd + "/aufnahme.json", "w"))
a = App(); time.sleep(2)
l = a("/api/liste"); m = next(x for x in l if x["id"] == i)
pruef("Absturz: Aufnahme gerettet", m["status"] == "fertig" and m["dauer"] > 3 and np.abs(ton(m, "mikrofon")).max() > .1, m["dauer"])
pruef("Laufende Aufnahme des anderen Rechners bleibt unberührt", next(x for x in l if x["id"] == "fremd")["status"] == "aufnahme")
time.sleep(5)
pruef("Mikrofon wird freigegeben, wenn keiner hinschaut", not a("/api/stand")["quellen"])
a.p.kill(); shutil.rmtree(D, ignore_errors=True)
print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
