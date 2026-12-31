"""Ende zu Ende: Gespräch aus Computerstimmen, echte Erkennung (kleines Whisper), Sprecher, Bearbeiten, Oberfläche."""
import json, os, shutil, subprocess, sys, tempfile, time, difflib, re
import numpy as np, soundfile as sf, soxr
from playwright.sync_api import sync_playwright
H = os.path.dirname(os.path.abspath(__file__)); A = H + "/../app"; sys.path[:0] = [H, A]
import sprachtest as P
from spur import umwandeln
TM = "/home/test/tm"; D = tempfile.mkdtemp(); O = D + "/yumosh Mitschrift"; M = D + "/d/modelle"; os.makedirs(M)
for f in ("sherpa-onnx-pyannote-segmentation-3-0.tar.bz2", "wespeaker_en_voxceleb_resnet34_LM.onnx"): shutil.copy(f"{TM}/{f}", M)
json.dump({"ordner": O, "rechner": "ich", "hinweis_gelesen": True, "auto_transkript": False}, open(D + "/d/einstellungen.json", "w"))
S = ["de_DE-thorsten-medium", "de_DE-kerstin-low", "de_DE-karlsson-low"]
sek = float(sys.argv[1]) if len(sys.argv) > 1 else 75
sx, sl = P.gespraech(S[1:], sek, 5); mx, ml = P.gespraech(S[:1], sek * .5, 6)
n = min(len(sx), int(sek * 16000)); sx = sx[:n]; mx = np.pad(mx, (0, max(0, n - len(mx))))[:n]
mx = mx * .6 + np.roll(sx, 900) * .15         # Lautsprecher im Mikrofon
def anlegen(i, modus, spuren):
    o = f"{O}/{i}"; os.makedirs(o); sp = []
    for r, x in spuren.items():
        with open(f"{o}/{r}.wav", "wb") as f: f.write(bytes(44) + (np.clip(soxr.resample(x, 16000, 48000), -1, 1) * 32767).astype("<i2").tobytes())
        sp.append({"rolle": r, "art": "mikrofon" if r == "mikrofon" else "ausgabe", "name": r, "datei": r + ".flac", "dauer": umwandeln(f"{o}/{r}.wav", f"{o}/{r}.flac")})
    json.dump({"id": i, "titel": i, "kurs": "", "modus": "live", "start": "2026-12-23T10:00:00+01:00", "dauer": sp[0]["dauer"], "status": "fertig", "rechner": "ich", "spuren": sp, "ereignisse": []}, open(o + "/aufnahme.json", "w"))
anlegen("Meeting", "meeting", {"mikrofon": mx, "system": sx})
tx, tl = P.gespraech(["tr_TR-dfki-medium"], 25, 7, "tr"); anlegen("Türkisch leise", "vorlesung", {"mikrofon": tx * .02}); anlegen("Stille", "vorlesung", {"mikrofon": np.zeros(16000 * 20, np.float32)})
p = subprocess.Popen([sys.executable, A + "/main.py"], env=dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1", MITSCHRIFT_TESTWHISPER=TM + "/sherpa-onnx-whisper-base"), stdout=subprocess.PIPE, text=True)
url = p.stdout.readline().strip(); fehler = []; f = 0
def pruef(n, ok, z=""):
    global f; f += not ok; print("OK  " if ok else "FEHL", n, z, flush=True)
lade = lambda i: json.load(open(f"{O}/{i}/transkript.json"))
with sync_playwright() as w:
    b = w.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"]); s = b.new_page(viewport={"width": 1180, "height": 900}); s.on("pageerror", lambda e: fehler.append(str(e))); s.on("console", lambda m: m.type == "error" and fehler.append(m.text))
    s.goto(url)
    for i in ("Meeting", "Türkisch leise", "Stille"):
        s.click(f".eintrag:has-text('{i}')"); s.click("#skript .knopf")
        if i == "Meeting": s.wait_for_selector(".fortschritt"); s.wait_for_timeout(6000); s.screenshot(path="/tmp/s0.png")
    t0 = time.time()
    while not os.path.exists(O + "/Stille/transkript.json") and time.time() - t0 < 500: s.wait_for_timeout(1000)
    t = lade("Meeting"); namen = t["sprecher"]; pruef("Meeting: Ich plus zwei Personen", sorted(namen.values()) == ["Ich", "Person 1", "Person 2"], (namen, f"{time.time() - t0:.0f} s"))
    r = [(a["von"], a["bis"], a["sprecher"]) for a in t["abschnitte"] if a["rolle"] == "system"]; fr, _ = P.fehlerrate([x for x in sl if x[1] < n / 16000], r, n / 16000 + 1); pruef("Sprecher richtig", fr < .15, f"{fr:.3f}")
    nw = lambda x: re.sub(r"[^\w ]", "", x.lower()).split(); q = lambda r, l: difflib.SequenceMatcher(None, nw(" ".join(x[3] for x in l if x[1] < n / 16000)), nw(" ".join(a["text"] for a in t["abschnitte"] if a["rolle"] == r)), autojunk=False).ratio()
    pruef("Text stimmt (kleines Modell)", q("system", sl) > .6, f"{q('system', sl):.2f}"); print("     Mikrofon:", f"{q('mikrofon', ml):.2f}", sum(a["rolle"] == "mikrofon" for a in t["abschnitte"]), "Abschnitte")
    tt = lade("Türkisch leise"); pruef("Türkisch erkannt trotz leisem Mikrofon", tt["sprache"] == "tr" and len(tt["abschnitte"]) > 0, tt["abschnitte"][0]["text"][:70] if tt["abschnitte"] else ""); pruef("Stille bleibt leer", lade("Stille")["abschnitte"] == [])
    s.click(".eintrag:has-text('Meeting')"); s.wait_for_selector(".zeile"); s.wait_for_timeout(500); s.screenshot(path="/tmp/s1.png")
    s.fill(".personen input >> nth=1", "Frau Beispiel"); s.press(".personen input >> nth=1", "Enter"); s.wait_for_timeout(600); pruef("Umbenennen", "Frau Beispiel" in lade("Meeting")["sprecher"].values())
    vor = lade("Meeting")["abschnitte"][0]["sprecher"]; s.click(".zeile >> nth=0 >> .wer"); s.wait_for_timeout(100); s.screenshot(path="/tmp/s2.png"); s.click(".menue button >> nth=0"); s.wait_for_timeout(600); pruef("Aussage anderer Person zuordnen", lade("Meeting")["abschnitte"][0]["sprecher"] != vor)
    s.dblclick(".zeile >> nth=1 >> p"); s.keyboard.press("Control+A"); s.keyboard.type("Das ist mein korrigierter Text."); s.keyboard.press("Enter"); s.wait_for_timeout(600); z = lade("Meeting")["abschnitte"][1]; pruef("Text bearbeiten", z["text"] == "Das ist mein korrigierter Text." and len(z["w"]) == 5 and z["w"][0][0] <= z["w"][-1][1])
    z = lade("Meeting")["abschnitte"][3]; s.locator(".zeile p").nth(3).click(position={"x": 150, "y": 12}); s.wait_for_timeout(500); c = s.evaluate("haupt().currentTime"); pruef("Klick auf Wort springt", z["von"] < c <= z["bis"], (z["von"], round(c, 1), z["bis"]))
    s.click("#play"); s.wait_for_timeout(1500); pruef("Zeile und Wort laufen mit", s.locator(".zeile.jetzt").count() == 1 and s.evaluate("!!document.querySelector('.zeile.jetzt span.wort')")); s.screenshot(path="/tmp/s3.png")
    s.click(".solo >> nth=0"); x = s.evaluate("Object.values(ton).map(a=>a.muted)"); s.click(".mute >> nth=0"); y = s.evaluate("Object.values(ton).map(a=>a.muted)"); s.click(".solo >> nth=0"); v = s.evaluate("Object.values(ton).map(a=>a.muted)"); pruef("Solo und Mute", (x, y, v) == ([False, True], [False, True], [True, False]), (x, y, v)); s.click("#play")
    s.fill(".kopf input", "korrigierter"); s.wait_for_timeout(100); pruef("Suche", s.locator(".zeile:visible").count() == 1); s.fill(".kopf input", "")
    s.click("text=Als Textdatei"); s.wait_for_timeout(500); x = open(O + "/Meeting/transkript.txt").read(); vorher = len(lade("Meeting")["sprecher"]); pruef("Textdatei", "Frau Beispiel: " in x and "korrigierter" in x)
    s.fill(".personen label:has(input:not([value=x])) >> nth=-1 >> input", "Frau Beispiel" if s.input_value(".personen input >> nth=-1") != "Frau Beispiel" else "Ich"); s.press(".personen input >> nth=-1", "Enter"); s.wait_for_timeout(600); pruef("Personen zusammenfassen", len(lade("Meeting")["sprecher"]) == vorher - 1)
    s.click("text=Neu transkribieren >> nth=0"); s.click(".startleiste .knopf"); s.wait_for_selector(".fortschritt"); s.wait_for_timeout(1500); s.click(".fortschritt .knopf"); s.wait_for_selector(".zeile"); pruef("Abbrechen behält altes Transkript", lade("Meeting").get("bearbeitet") and os.path.exists(O + "/Meeting/transkript_alt.json"))
    s.click("#neu"); s.wait_for_timeout(600); q1 = s.evaluate("new Promise(f=>{let n=0,t=performance.now();const w=spurUI.mikrofon.balken,s=new Set;(function g(){s.add(w.style.transform);n++;performance.now()-t<1000?requestAnimationFrame(g):f([n,s.size])})()})"); pruef("Pegel bewegt sich in jedem Bild", q1[1] > q1[0] * .85, q1)
    b.close()
p.kill(); print(open(D + "/d/transkript.log").read()[-1500:]); print("Fehler:", f, fehler); shutil.rmtree(D, ignore_errors=True); sys.exit(bool(f or fehler))
