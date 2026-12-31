"""Spielt das Fenster (WebView2 bzw. WebKit) unsere Opus-Dateien ab und springt darin? Nur auf Windows und Mac."""
import json, os, re, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
if sys.platform not in ("win32", "darwin"): print("übersprungen"); sys.exit(0)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import numpy as np, opus, webview
D = tempfile.mkdtemp(); w = opus.Schreiber(D + "/a.opus"); w.rein((.3 * np.sin(np.arange(48000 * 60) / 15) * 32767).astype(np.int16)); w.schluss(); M = sys.platform == "darwin"; B = b"".join(opus.wav_stuecke(D + "/a.opus", 0, opus.wav_laenge(D + "/a.opus") - 1)) if M else open(D + "/a.opus", "rb").read(); TYP = "audio/wav" if M else "audio/ogg"
SEITE = b"""<!doctype html><body>x<script>const f=e=>fetch('/fertig',{method:'POST',body:JSON.stringify(e)});const a=new Audio('/a.opus');a.muted=true;a.onerror=()=>f({fehler:a.error&&a.error.code,kann:a.canPlayType('audio/ogg; codecs=opus')});
a.onloadedmetadata=()=>{const d=a.duration;a.currentTime=40;a.onseeked=async()=>{a.onseeked=null;const t=a.currentTime;try{await a.play()}catch(e){return f({fehler:String(e),d,t})}setTimeout(()=>f({d,t,nach:a.currentTime}),1500)}}</script>"""
E = {}
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass
    def raus(s, b, typ, code=200, **k): s.send_response(code); s.send_header("Content-Type", typ); s.send_header("Content-Length", str(len(b))); [s.send_header(x.replace("_", "-"), y) for x, y in k.items()]; s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        if s.path != "/a.opus": return s.raus(SEITE, "text/html")
        m = re.match(r"bytes=(\d+)-(\d*)", s.headers.get("Range") or "")
        if not m: return s.raus(B, TYP, Accept_Ranges="bytes")
        a, b = int(m[1]), min(int(m[2] or len(B) - 1), len(B) - 1); s.raus(B[a:b + 1], TYP, 206, Accept_Ranges="bytes", Content_Range=f"bytes {a}-{b}/{len(B)}")
    def do_POST(s): E.update(json.loads(s.rfile.read(int(s.headers["Content-Length"])))); s.raus(b"", "text/plain")
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
webview.settings["ALLOW_DOWNLOADS"] = False
f = webview.create_window("Test", f"http://127.0.0.1:{srv.server_port}/")
def warte():
    t = time.time()
    while not E and time.time() - t < 40: time.sleep(.2)
    ok = abs(E.get("d", 0) - 60) < .5 and (abs(E.get("t", 0) - 40) < .5 or 40.5 < E.get("nach", 0) < 43) and (E.get("nach", 0) > 40.5 or "NotAllowed" in str(E.get("fehler")))      # ohne Klick darf WebView2 nicht losspielen
    print("OK  " if ok else "FEHL", "Opus im Fenster", E, flush=True); os._exit(not ok)
threading.Thread(target=warte, daemon=True).start(); webview.start()
