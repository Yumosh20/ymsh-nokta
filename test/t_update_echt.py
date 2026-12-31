"""Auf einem echten Windows oder Mac: das installierte Nokta holt sich die nächste Fassung von einem nachgebauten GitHub und startet neu.
Mit einem Python außerhalb der Installation starten. Aufruf: t_update_echt.py <Paket.zip>"""
import hashlib, io, json, os, re, subprocess, sys, threading, time, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
WIN = os.name == "nt"; K = "github_pat_" + "x" * 60
if WIN: D = os.environ["APPDATA"] + "\\yumosh Nokta"; Z = os.environ["LOCALAPPDATA"] + "\\yumosh Nokta"; PY = Z + "\\umgebung\\Scripts\\pythonw.exe"; M = Z + "\\app\\main.py"
else: D = os.path.expanduser("~/Library/Application Support/yumosh Nokta"); Z = D + "/programm"; PY = Z + "/umgebung/bin/python"; M = Z + "/app/main.py"
def paket(kaputt=False):
    b = io.BytesIO()
    with zipfile.ZipFile(sys.argv[1]) as a, zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as n:
        for i in a.infolist():
            d = a.read(i)
            if i.filename.endswith("/app/version.py"): d = re.sub(rb'"[\d.]+"', b'"99.0.0"', d)
            if kaputt and "/pakete-" in i.filename: d = b"gibt-es-nicht==1.0 --hash=sha256:" + b"0" * 64 + b"\n"
            n.writestr(i, d)
    return b.getvalue()
P = {"d": paket(True)}
class H(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_GET(s):
        u = f"http://127.0.0.1:{s.server.server_port}"; c = 200
        if s.path == "/a": b = P["d"]
        elif "/releases" in s.path: b = json.dumps([{"tag_name": "v99.0.0", "body": "", "assets": [{"name": os.path.basename(sys.argv[1]), "url": u + "/a", "size": len(P["d"]), "digest": "sha256:" + hashlib.sha256(P["d"]).hexdigest()}]}]).encode()
        else: b = b"{}"
        s.send_response(c); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def ruf(pfad, d=None):
    o = json.load(open(D + "/offen.json")); u, k = f"http://127.0.0.1:{o['port']}", o["k"]
    return json.loads(op.open(urllib.request.Request(u + pfad, None if d is None else json.dumps(d).encode(), {"X-Mitschrift": k, "Content-Type": "application/json"}), timeout=20).read())
def warte(f, s):
    t = time.time()
    while time.time() - t < s:
        try:
            if r := f(): return r
        except Exception: pass
        time.sleep(1)
F = 0
def pruef(n, ok, z=""):
    global F; print("OK  " if ok else "FEHL", n, z, flush=True); F += not ok
def hinweis(t): return [h["text"] for h in ruf("/api/stand")["hinweise"] if t in h["text"]]
def los():      # am Mac wie der Benutzer über die App, die Umgebung kommt dann von launchctl
    if WIN: return subprocess.Popen([PY, M], env=dict(os.environ, NOKTA_GITHUB=f"http://127.0.0.1:{srv.server_port}"), cwd=os.path.dirname(M))
    subprocess.run(["launchctl", "setenv", "NOKTA_GITHUB", f"http://127.0.0.1:{srv.server_port}"]); print("open", subprocess.run(["open", os.path.expanduser("~/Applications/ymshNokta.app")], capture_output=True, text=True))
def lage(wo):
    print("-----", wo)
    for n in ("update.log", "update.log.alt", "fehler.log", "offen.json"):
        if os.path.exists(D + "/" + n): print(n, time.strftime("%X", time.localtime(os.path.getmtime(D + "/" + n))), open(D + "/" + n, encoding="utf-8", errors="replace").read()[-1500:])
    print(time.strftime("%X")); WIN or print("\n".join(x for x in subprocess.run(["ps", "-axo", "pid,ppid,stat,lstart,command"], capture_output=True, text=True).stdout.splitlines() if "okta" in x or "Installieren" in x), flush=True)
if os.path.exists(D + "/offen.json"): os.remove(D + "/offen.json")
los()
alt = warte(lambda: ruf("/api/update"), 60); pruef("Nokta läuft", alt, alt)
s = ruf("/api/update", {"schluessel": K})["wert"]; pruef("Update gefunden", s["neu"] and s["neu"]["version"] == "99.0.0", s)
# Erst ein kaputtes Paket: die alte Fassung muss zurückkommen
o = open(D + "/offen.json").read(); ruf("/api/update", {"los": True}); pruef("Kaputtes Update: alte Fassung läuft wieder", warte(lambda: open(D + "/offen.json").read() != o and hinweis("nicht geklappt"), 240)); pruef("und ist unverändert", '"99' not in open(Z + "/app/version.py").read() and not os.path.exists(Z + "/app.alt"))
lage("nach dem kaputten Update")
# Das neu gestartete Programm kennt den nachgebauten Server auf dem Mac nicht, darum noch einmal selbst starten
if WIN: subprocess.run(["taskkill", "/F", "/IM", "pythonw.exe"], capture_output=True)
else: subprocess.run(["pkill", "-9", "-f", "programm/app/main.py"])
time.sleep(3); os.path.exists(D + "/offen.json") and os.remove(D + "/offen.json"); P["d"] = paket()
los(); warte(lambda: ruf("/api/update"), 60)
s = ruf("/api/update", {"suche": True})["wert"]; pruef("Schlüssel ist nach dem Neustart noch da", s["zugang"] and s["neu"], s); ruf("/api/update", {"los": True})
pruef("Neue Fassung läuft", warte(lambda: ruf("/api/update")["version"] == "99.0.0" and hinweis("99.0.0"), 240)); pruef("Aufgeräumt", not os.path.exists(Z + "/app.alt"))
lage("am Ende"); print("Fehler:", F); sys.exit(F > 0)
