"""Updates gegen einen nachgebauten Server: ohne Schlüssel, still oder auf Klick, Prüfsumme, nie während einer Aufnahme, alte Fassung aufheben."""
import hashlib, io, os, sys, threading, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py"), encoding="utf-8").read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
import atexit
# eine Kopie als „installiertes“ Programm, damit „alt“ nicht in den Quellen entsteht
shutil.copytree(A, D + "/programm/app", ignore=shutil.ignore_patterns("__pycache__")); A = D + "/programm/app"
open(D + "/programm/uv.exe", "w").write("x")
HIER_VERSION = re.search(r'"([0-9.]+)"', open(A + "/version.py", encoding="utf-8").read())[1]
LOG, ST = [], {"v": "9.0.0", "sha": None, "kurz": 0}
WIN = os.name == "nt"
PAKET = "yumosh-Nokta-Windows.zip" if WIN else "yumosh-Nokta-Mac.zip"
def zipf(boese=""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        if WIN:
            z.writestr("p/dateien/installieren.ps1", f"Set-Content -Path '{D}/lief.txt' -Value ($args -join ' ')\n" if False else f"param([switch]$Update,[switch]$Leise)\n\"$Update $Leise\" | Set-Content '{D}/lief.txt'\n")
        else:
            i = zipfile.ZipInfo("p/Installieren.command"); i.external_attr = 0o755 << 16
            z.writestr(i, f"#!/bin/bash\necho \"$1 $2\" > '{D}/lief.txt'\n")
            z.writestr("p/dateien/uv", "x")
        if boese: z.writestr(boese, "x")
    return b.getvalue()
ST["zip"] = zipf(); APK = os.urandom(3_000_000)
class H(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def raus(s, d, c=200, **k):
        b = d if isinstance(d, bytes) else json.dumps(d).encode(); s.send_response(c); [s.send_header(x, y) for x, y in k.items()]; s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        LOG.append((s.path, s.headers.get("Authorization"))); w = "/Yumosh20/ymsh-nokta/releases"
        if s.path.startswith("/fremd/"): b = ST["zip"] if s.path.endswith("zip") else APK; return s.raus(b[:len(b) - ST["kurz"]])
        if s.path == w + "/latest/download/version.json":
            d = lambda b: {"groesse": len(b), "sha256": ST["sha"] or hashlib.sha256(b).hexdigest()}
            return s.raus({"version": ST["v"], "text": "Neu: Updates", "dateien": {PAKET: d(ST["zip"]), "yumosh-Nokta.apk": d(APK)}})
        if s.path.startswith(w + f"/download/v{ST['v']}/"): return s.raus(b"", 302, Location=f"http://localhost:{s.server.server_port}/fremd/{s.path.rsplit('/', 1)[1]}")
        s.raus({}, 404)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
env.update(NOKTA_GITHUB=f"http://127.0.0.1:{srv.server_port}", NOKTA_UPDATE_WARTEN="1", NOKTA_UPDATE_TAKT="1")
def fehler(f):
    try: f(); return ""
    except urllib.error.HTTPError as e: return json.loads(e.read())["fehler"]
def warte(f, s=25):
    t = time.time()
    while time.time() - t < s:
        try: r = f()
        except Exception: r = None
        if r: return r
        time.sleep(.2)
def cfg(**neu):
    c = json.load(open(D + "/d/einstellungen.json", encoding="utf-8")); c.update(neu); json.dump(c, open(D + "/d/einstellungen.json", "w", encoding="utf-8")); return c
def lief(): return open(D + "/lief.txt", encoding="utf-8-sig").read().split()

cfg(auto_update=False)
a = App(); atexit.register(lambda: a.p.kill()); up = lambda **d: a("/api/update", d)["wert"]; meld = lambda t: any(t in h["text"] for h in a("/api/stand")["hinweise"])
s = warte(lambda: (x := a("/api/update"))["neu"] and x); pruef("Sucht beim Start ohne Schlüssel", s and s["neu"]["version"] == "9.0.0" and s["neu"]["text"] == "Neu: Updates" and not s["auto"], s)
pruef("Meldet „Update verfügbar“", meld("Update verfügbar"))
time.sleep(3); pruef("Abgeschaltet: nichts wird geladen", not any(p.startswith("/fremd") for p, _ in LOG) and not os.path.exists(D + "/lief.txt"))
a("/api/stand?pegel=1"); a("/api/start", {}); pruef("Nie während einer Aufnahme (Klick)", "Aufnahme" in fehler(lambda: up(los=True)))
a("/api/einstellen", {"auto_update": True}); time.sleep(3); pruef("Nie während einer Aufnahme (von allein)", not os.path.exists(D + "/lief.txt") and a.p.poll() is None)
a("/api/einstellen", {"auto_update": False}); a("/api/stopp", {}); time.sleep(2)
ST["sha"] = "0" * 64; up(suche=True); up(los=True); pruef("Falsche Prüfsumme wird nicht installiert", warte(lambda: meld("beschädigt")) and not os.path.exists(D + "/lief.txt") and a("/api/update")["lauf"] is None); ST["sha"] = None
ST["kurz"] = 50; up(suche=True); up(los=True); pruef("Abgebrochener Download auch nicht", warte(lambda: sum("nicht installiert" in h["text"] for h in a("/api/stand")["hinweise"]) >= 2) and not os.path.exists(D + "/lief.txt")); ST["kurz"] = 0
ST["zip"] = zipf("../boese.txt"); up(suche=True); up(los=True); pruef("Fremde Pfade im Paket", warte(lambda: meld("ungültige Dateinamen")) and not os.path.exists(D + "/lief.txt")); ST["zip"] = zipf()
up(suche=True); a("/api/einstellen", {"auto_update": True})
pruef("Still von allein, Nokta schließt sich", warte(lambda: a.p.poll() is not None, 40) and warte(lambda: lief() == ["True", "True"] if WIN else lief() == ["update", "leise"]), a.p.poll())
pruef("Alte Fassung liegt unter alt", os.path.exists(f"{D}/programm/alt/{HIER_VERSION}/app/version.py"))
pruef("Nie ein Schlüssel", all(k is None for _, k in LOG))
a = App(); pruef("Kam die neue nicht an: sagen und sperren", warte(lambda: meld("nicht geklappt")) and a("/api/update")["gesperrt"] == ["9.0.0"], a("/api/update"))
os.remove(D + "/lief.txt"); time.sleep(5); pruef("Gesperrte Fassung nicht noch einmal von allein", a.p.poll() is None and not os.path.exists(D + "/lief.txt"))
a.p.kill(); a.p.wait()
os.makedirs(D + "/programm/alt/1.0.0/app", exist_ok=True); os.makedirs(D + "/programm/alt/1.0.0/dateien", exist_ok=True)
open(D + "/programm/alt/1.0.0/app/version.py", "w").write('VERSION = "1.0.0"\n')
with zipfile.ZipFile(io.BytesIO(ST["zip"])) as z:
    n = "p/dateien/installieren.ps1" if WIN else "p/Installieren.command"
    open(D + "/programm/alt/1.0.0/" + n[2:], "wb").write(z.read(n))
env["NOKTA_UPDATE_WARTEN"] = "600"
a = App(); up = lambda **d: a("/api/update", d)["wert"]; s = a("/api/update"); pruef("Rückweg wird angeboten", s["vorher"] == "1.0.0", s["vorher"])
up(zurueck=True); pruef("Zurück auf die frühere Fassung", warte(lambda: a.p.poll() is not None, 40) and warte(lambda: os.path.exists(D + "/lief.txt")))
pruef("Die verlassene Fassung ist gesperrt", cfg()["update_gesperrt"] == sorted(["9.0.0", HIER_VERSION]) and cfg()["update_ziel"] == "1.0.0", cfg().get("update_gesperrt"))
env["NOKTA_UPDATE_WARTEN"] = "600"; os.remove(D + "/d/update.log")
c = cfg(version="1.0.0", update_ziel=HIER_VERSION); open(D + "/d/update.log", "w").write("Update installiert"); a = App()
pruef("Nach dem Update: Version und „zuletzt aktualisiert“", warte(lambda: meld("ist jetzt auf Version")) and (a("/api/update")["zuletzt"] or {}).get("von") == "1.0.0", a("/api/update")["zuletzt"])
pruef("Nur die eigenen GitHub-Seiten", "Unbekannte" in fehler(lambda: a("/api/oeffnen", {"adresse": "https://github.com/fremd"})))
a.p.kill(); a.p.wait(); shutil.rmtree(D, ignore_errors=True); print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
