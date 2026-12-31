"""Import per Knopf und Ordner, mit echten Formaten."""
import datetime as dt, json, os, shutil, sys, time
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py"), encoding="utf-8").read().split("a = App()")[0]
os.environ["MITSCHRIFT_EINGANG_TAKT"] = "0.5"
env_home = D = None
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
sys.path.insert(0, A)
import av, eingang
try: from playwright.sync_api import sync_playwright
except ImportError: sync_playwright = None      # auf den Testrechnern bei GitHub ohne Browser
def datei(p, codec, rate=44100, sek=8, f=600, kan=2, meta=None):
    with av.open(p, "w") as c:
        s = c.add_stream(codec, rate=rate); s.layout = "stereo" if kan == 2 else "mono"
        if meta: c.metadata["creation_time"] = meta
        x = (.4 * np.sin(2 * np.pi * f * np.arange(rate * sek) / rate)).astype("f4"); r = av.AudioResampler(format=s.format.name, layout=s.layout.name, rate=rate, frame_size=s.codec_context.frame_size or 1024) ; fr = av.AudioFrame.from_ndarray(np.stack([x] * kan) if kan > 1 else x[None], format="fltp", layout=s.layout.name); fr.sample_rate = rate
        for q in r.resample(fr) + r.resample(None):
            for k in s.encode(q): c.mux(k)
        for k in s.encode(None): c.mux(k)
env["HOME"] = env["USERPROFILE"] = D; os.makedirs(D + "/Downloads/Blip"); U = D + "/quelle"; os.makedirs(U); cfg = json.load(open(D + "/d/einstellungen.json")); cfg["auto_transkript"] = False; json.dump(cfg, open(D + "/d/einstellungen.json", "w"))
datei(U + "/Sprache 251223_101500.m4a", "aac"); datei(U + "/Vorlesung Filmkorn.mp3", "libmp3lame", 48000, f=700); datei(U + "/ton.ogg", "libopus", 48000, f=800, kan=1); datei(U + "/acht.wav", "pcm_s16le", 8000, f=500, kan=1)
open(U + "/kaputt.m4a", "wb").write(os.urandom(5000)); b = open(U + "/Sprache 251223_101500.m4a", "rb").read()
import atexit
a = App(); atexit.register(lambda: a.p.kill()); a("/api/eingang", {"an": True}); liste = lambda: {m.get("importiert"): m for m in a("/api/liste")}
def warte(n, s=30):
    t = time.time()
    while time.time() - t < s and (len(liste()) < n or a("/api/stand")["import"]): time.sleep(.2)
    return liste()
a("/api/importieren", {"pfade": [U + "/" + x for x in ("Vorlesung Filmkorn.mp3", "ton.ogg", "acht.wav", "kaputt.m4a")]}); l = warte(3)
pruef("MP3, Opus und 8-kHz-WAV", len(l) == 3 and all(abs(m["dauer"] - 8) < .15 for m in l.values()), {k: m["dauer"] for k, m in l.items()})
pruef("Tonhöhe stimmt", all(abs(freq(ton(l[n], "mikrofon")) - f) < 3 for n, f in (("Vorlesung Filmkorn.mp3", 700), ("ton.ogg", 800), ("acht.wav", 500))))
pruef("Titel aus Dateiname", l["Vorlesung Filmkorn.mp3"]["titel"] == "Vorlesung Filmkorn")
ende = time.time() + 30
while time.time() < ende and not any("kaputt.m4a" in h["text"] for h in a("/api/stand")["hinweise"]): time.sleep(.2)   # kommt als Letztes dran
pruef("Kaputte Datei wird gemeldet", any("kaputt.m4a" in h["text"] for h in a("/api/stand")["hinweise"]))
E_ = O + "/Import"; time.sleep(1); pruef("Import-Ordner angelegt", os.path.isdir(E_))
with open(E_ + "/Sprache 251223_101500.m4a", "wb") as f:      # kommt langsam an, wie über Syncthing
    for i in range(0, len(b), len(b) // 5 + 1): f.write(b[i:i + len(b) // 5 + 1]); f.flush(); time.sleep(.4)
open(E_ + "/.syncthing.x.m4a.tmp", "wb").write(b); open(E_ + "/~syncthing~y.m4a", "wb").write(b)
l = warte(4); m = l.get("Sprache 251223_101500.m4a"); pruef("Ordner: Datei erst nach vollständiger Ankunft", m and abs(m["dauer"] - 8) < .15 and len(l) == 4, m and m["dauer"])
pruef("Datum aus Dateiname, allgemeiner Titel weg", m["start"].startswith("2025-12-23T10:15:00") and m["titel"] == "", (m["start"], m["titel"]))
pruef("Original bleibt unangetastet", open(E_ + "/Sprache 251223_101500.m4a", "rb").read() == b)
shutil.rmtree(O + "/" + m["id"]); time.sleep(2.5); pruef("Gelöschtes kommt nicht zurück", len(liste()) == 3)
a.p.kill(); a.p.wait(); a = App(); time.sleep(2.5); pruef("Auch nach Neustart nicht", len(liste()) == 3)
os.makedirs(D + "/alt"); shutil.copy(U + "/ton.ogg", D + "/alt/uralt.ogg"); a("/api/eingang", {"ordner": D + "/alt"}); time.sleep(2); shutil.copy(U + "/acht.wav", D + "/alt/musik.wav"); shutil.copy(U + "/Sprache 251223_101500.m4a", D + "/alt/video.mp4"); shutil.copy(U + "/ton.ogg", D + "/alt/frisch.ogg"); l = warte(4); time.sleep(2); l = liste(); pruef("Fremder Ordner: nur neue Sprachaufnahmen, keine Videos und Musik", "frisch.ogg" in l and not {"uralt.ogg", "musik.wav", "video.mp4"} & set(l))
def verboten(f):
    try: f(); return False
    except urllib.error.HTTPError: return True
pruef("Aufnahmeordner als Import gesperrt", verboten(lambda: a("/api/eingang", {"ordner": O})))
a("/api/eingang", {"an": False}); shutil.copy(U + "/ton.ogg", D + "/alt/aus.ogg"); time.sleep(2); pruef("Ausgeschaltet", "aus.ogg" not in liste())
a("/api/stand?pegel=1"); a("/api/start", {}); a("/api/importieren", {"pfade": [D + "/alt/aus.ogg"]}); time.sleep(2); vor = "aus.ogg" in liste(); a("/api/stopp", {}); l = warte(6); pruef("Aufnahme hat Vorrang", not vor and "aus.ogg" in l)
p = U + "/x.m4a"; open(p, "w").close(); z = dt.datetime(2026, 11, 5, 14, 0).astimezone(); os.utime(p, (z.timestamp(),) * 2); h = dt.timedelta(hours=1); iso = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
B = eingang.beginn; pruef("Beginn richtig hergeleitet", B(p, 3600, None) == z - h and B(p, 3600, iso(z)) == z - h and B(p, 3600, iso(z - h)) == z - h and B(p, 3600, iso(z - 48 * h)) == z - 48 * h and B(p, 3600, "1904-01-01T00:00:00Z") == z - h and B("/x/2026-11-05 09.30.m4a", 60, None).hour == 9)
pruef("Titelregeln", [eingang.titel(x) for x in ("Stimme 001.m4a", "Recording (3).m4a", "Seminar 3. Sitzung.m4a", "20261105_140000.m4a", "Kurs A 261105_140000.m4a")] == ["", "", "Seminar 3. Sitzung", "", "Kurs A"])
if sync_playwright:
  with sync_playwright() as w:
    br = w.chromium.launch(); s = br.new_page(viewport={"width": 1180, "height": 780}); er = []; s.on("pageerror", lambda e: er.append(str(e))); s.goto(f"{a.b}/?k={a.k}"); s.wait_for_timeout(1500); pruef("Schalter zeigt aus", not s.is_checked("#ean")); s.eval_on_selector("#ean", "e => e.click()"); s.wait_for_timeout(800); pruef("Schalter wirkt", a("/api/geraete")["eingang"]["an"] and not er, er); s.screenshot(path="/tmp/i1.png"); s.eval_on_selector("#blip", "e => e.click()"); s.wait_for_timeout(800); pruef("Blip mit einem Klick", a("/api/geraete")["eingang"]["ordner"] == D + "/Downloads/Blip" and not s.is_visible("#blip")); s.screenshot(path="/tmp/i2.png"); br.close()
a.p.kill(); shutil.rmtree(D, ignore_errors=True); print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
