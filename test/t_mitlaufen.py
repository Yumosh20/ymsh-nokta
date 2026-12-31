"""Seitenleiste, Einstellungen-Menü, Mitlaufen, Wort für Wort, Geräuschzeilen, Downloadfortschritt und Spracherkennung."""
import glob, http.server, json, os, subprocess, sys, tempfile, threading, time
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, "..", "app"); sys.path.insert(0, A)
from playwright.sync_api import sync_playwright
import transkript as T
F = 0
def pruef(n, ok, x=""):
    global F; F += not ok; print("OK    " if ok else "FEHLER", n, "" if ok else x, flush=True)

# Spracherkennung: ein kurzes englisches Stück darf Deutsch nicht überstimmen
class E:
    def __init__(s, w): s.w, s.n = w, 0
    def sprache(s, x): s.n += 1; return s.w[len(x) // 16000]
st = [(0, 20 * 16000), (20 * 16000, 29 * 16000), (30 * 16000, 32 * 16000)]
import numpy as np
x = np.zeros(32 * 16000, np.float32)
pruef("Deutsch trotz Englisch-Ausreißer", T.erkenne(E({20: {"de": .9}, 9: {"de": .8}, 2: {"en": .99}}), x, st) == "de")
pruef("Im Zweifel Deutsch", T.erkenne(E({20: {"en": .5, "de": .4}, 9: {"en": .5, "de": .4}, 2: {"en": .9}}), x, st) == "de")
pruef("Spanisch bleibt Spanisch", T.erkenne(E({20: {"es": .9}, 9: {"es": .9}, 2: {"de": .3}}), x, st) == "es")

# Download: Abbruch mitten drin, danach Fortsetzen; viele Fortschrittsmeldungen
daten, meld = os.urandom(3_000_000), []
class S(http.server.BaseHTTPRequestHandler):
    abbruch = True
    def log_message(s, *a): pass
    def do_GET(s):
        ab = int(s.headers.get("Range", "bytes=0-")[6:-1]); s.send_response(206 if ab else 200); s.send_header("Content-Length", str(len(daten) - ab)); s.end_headers()
        ende = 1_200_000 if S.abbruch else len(daten); S.abbruch = False
        for i in range(ab, ende, 100_000):
            s.wfile.write(daten[i:min(i + 100_000, ende)]); s.wfile.flush(); time.sleep(.06)
        s.close_connection = True
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), S); threading.Thread(target=srv.serve_forever, daemon=True).start()
T.melde = lambda p=None, text=None, **k: meld.append((p, text)); D = tempfile.mkdtemp()
T.lade_datei(f"http://127.0.0.1:{srv.server_port}/m", D + "/m.bin", len(daten), 0, len(daten), T.fortschritt("Lade Sprachmodell"))
pruef("Datei nach Abbruch vollständig", open(D + "/m.bin", "rb").read() == daten)
pruef("Fortschritt oft gemeldet", len(meld) >= 6 and all(b[0] >= a[0] for a, b in zip(meld, meld[1:])), meld); print("     ", meld[-1][1])

# Oberfläche
D = tempfile.mkdtemp(); os.makedirs(D + "/d")
json.dump({"ordner": D + "/a", "hinweis_gelesen": True, "auto_transkript": False, "sparen": False}, open(D + "/d/einstellungen.json", "w"))
env = dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1")
p = subprocess.Popen([sys.executable, A + "/main.py"], env=env, stdout=subprocess.PIPE, text=True); url = p.stdout.readline().strip(); fehler = []
with sync_playwright() as w:
    b = w.chromium.launch(executable_path="/opt/pw-browsers/chromium" if os.path.isfile("/opt/pw-browsers/chromium") else None, args=["--autoplay-policy=no-user-gesture-required"])
    s = b.new_page(viewport={"width": 1180, "height": 760}); s.on("pageerror", lambda e: fehler.append(str(e))); s.on("console", lambda m: m.type == "error" and fehler.append(m.text))
    s.goto(url); s.wait_for_timeout(1500)
    pruef("Handy verbinden immer sichtbar", s.is_visible("#hauf")); pruef("Einstellungen zugeklappt", not s.is_visible("#sparen") and not s.is_visible("#gwert"))
    pruef("Schrift geladen", s.evaluate("document.fonts.check('14px Figtree')"))
    s.screenshot(path="/tmp/m1.png")
    s.click("#einst"); s.click("#einstellungen summary >> text=Speicher"); pruef("Speicher klappt auf", s.is_visible("#sparen") and s.is_visible("#ordner")); s.screenshot(path="/tmp/m2.png")
    s.click("#einstellungen summary >> text=Darstellung"); s.click("#groesser"); pruef("Größe aus dem Menü", s.inner_text("#gwert") == "110 %" and not s.is_visible("#sparen")); s.click("#gwert"); s.keyboard.press("Escape")
    s.click("#rec"); s.wait_for_timeout(9000); s.click("#rec"); s.wait_for_selector("#play", state="visible"); s.wait_for_timeout(1500)
    o = glob.glob(D + "/a/*/aufnahme.json")[0].rsplit(os.sep, 1)[0]
    satz = "Die Blende bestimmt wie viel Licht auf den Sensor fällt und das sieht man später im Bild".split()
    ab = []
    for n in range(16):
        a0 = n * .5; wo = [[round(a0 + k * .5 / len(satz), 3), round(a0 + (k + 1) * .5 / len(satz), 3), " " + v] for k, v in enumerate(satz)]
        ab.append({"von": a0, "bis": a0 + .5, "rolle": "mikrofon", "sprecher": "mikrofon-0", "text": " ".join(satz), "w": wo})
    ab[0]["von"] = 0; ab[0]["bis"] = 4; ab[0]["w"] = [[k * .22, (k + 1) * .22, " " + v] for k, v in enumerate(satz)]
    for k, a in enumerate(ab[1:]):
        a["von"] = 4 + k * .3; a["bis"] = a["von"] + .3; a["w"] = [[a["von"] + i * .3 / len(satz), a["von"] + (i + 1) * .3 / len(satz), " " + v] for i, v in enumerate(satz)]
    json.dump({"version": 1, "sprache": "de", "sprecher": {"mikrofon-0": "Person 1"}, "abschnitte": ab, "geraeusche": [{"von": 4.05, "bis": 5, "rolle": "mikrofon", "text": "*miau*"}]}, open(o + "/transkript.json", "w"))
    s.wait_for_timeout(2500); s.click(".eintrag >> nth=0"); s.wait_for_selector(".zeile")
    pruef("Geräuschzeile", s.inner_text(".geraeusch p") == "*miau*")
    haupt = "document.querySelector('main')"
    pruef("Ohne Mitlaufen oben", not s.evaluate("$('deck').classList.contains('gedockt')"))
    s.click("#play"); s.wait_for_timeout(1200); s.screenshot(path="/tmp/m3.png")
    wort = lambda: s.evaluate("document.querySelector('.zeile span.wort')?.textContent")
    w1 = wort(); s.wait_for_timeout(500); w2 = wort(); pruef("Wort für Wort", w1 in satz and w2 in satz and w1 != w2, (w1, w2))
    s.wait_for_timeout(4000); pruef("Ohne Mitlaufen bleibt die Ansicht stehen", s.evaluate(haupt + ".scrollTop") == 0, s.evaluate(haupt + ".scrollTop"))
    s.click("#mit"); s.wait_for_timeout(250); s.screenshot(path="/tmp/m4.png"); s.wait_for_timeout(1500)
    r = s.evaluate("[$('deck').getBoundingClientRect().bottom, document.querySelector('main').getBoundingClientRect().bottom, $('deck').getBoundingClientRect().top]")
    pruef("Wellenform liegt unten", abs(r[0] - r[1]) < 14, r); pruef("Transkript läuft mit", s.evaluate(haupt + ".scrollTop") > 0)
    y = s.evaluate("(() => { const z = document.querySelector('.zeile.jetzt').getBoundingClientRect(); return [z.top, z.bottom, $('deck').getBoundingClientRect().top] })()")
    pruef("Aktuelle Zeile über der Wellenform", y[0] > 0 and y[1] < y[2], y); s.screenshot(path="/tmp/m5.png")
    s.click("#play"); s.reload(); s.wait_for_timeout(1500); s.click(".eintrag >> nth=0"); s.wait_for_selector(".zeile"); s.wait_for_timeout(500)
    pruef("Mitlaufen gemerkt", s.evaluate("$('deck').classList.contains('gedockt') && $('mit').ariaPressed === 'true'"))
    s.click("#mit"); s.wait_for_timeout(700); pruef("Wieder oben", s.evaluate("$('deck').nextElementSibling === $('skript')"))
    s.click(".zeile:not(.geraeusch) p >> nth=5", position={"x": 60, "y": 10}); s.wait_for_timeout(500); pruef("Klick aufs Wort springt", s.evaluate("haupt().currentTime") > 4.9)
    s.dblclick(".zeile.jetzt p"); s.keyboard.press("Control+End"); s.keyboard.type(" neu"); s.keyboard.press("Enter"); s.wait_for_timeout(800)
    pruef("Text bearbeiten geht weiter", any(a["text"].endswith(" neu") for a in json.load(open(o + "/transkript.json"))["abschnitte"]))
    s.click("text=Neu transkribieren"); pruef("Mehr Sprachen zur Wahl", all(x in s.inner_text(".startleiste select >> nth=1") for x in ("Spanisch", "Italienisch", "Türkisch", "Portugiesisch", "Französisch")))
    s.set_viewport_size({"width": 820, "height": 600}); s.click("#neu"); s.wait_for_timeout(800); s.screenshot(path="/tmp/m6.png")
    b.close()
p.kill(); pruef("Keine Fehler in der Oberfläche", not fehler, fehler); sys.exit(bool(F))
