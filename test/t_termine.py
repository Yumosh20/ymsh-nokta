"""Vorhandene Videos: Tonspuren herausholen, nach Terminen ordnen, Stimmen vergleichen, einlesen, zusammenfügen, teilen, verkleinern."""
import os, sys, shutil, uuid
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py"), encoding="utf-8").read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
sys.path[:0] = [A, os.path.dirname(os.path.abspath(__file__))]
import atexit, av, datetime as dt, soxr
from fractions import Fraction
TM = "/home/test/tm"; STIMME = os.path.isdir(TM)      # ohne die Stimmen (GitHub) nur Töne, dann entfällt der Vergleich
V = D + "/Videos/Winter"; os.makedirs(V); M = D + "/d/modelle"; os.makedirs(M)
if STIMME:
    import sprachtest as P
    for f in ("sherpa-onnx-pyannote-segmentation-3-0.tar.bz2", "wespeaker_en_voxceleb_resnet34_LM.onnx"): shutil.copy(f"{TM}/{f}", M)
    env["MITSCHRIFT_TESTWHISPER"] = TM + "/sherpa-onnx-whisper-base"
env["MITSCHRIFT_SPARTAKT"] = "1"; (os.environ.update(TZ="Europe/Berlin"), env.update(TZ="Europe/Berlin"), time.tzset()) if hasattr(time, "tzset") else 0
def rede(n, sek, seed, f):
    if STIMME: x, _ = P.gespraech([n], sek, seed); x = soxr.resample(x, 16000, 48000)[:int(sek * 48000)]
    else: x = .3 * np.sin(2 * np.pi * f * np.arange(int(sek * 48000)) / 48000)
    return np.pad(x, (0, int(sek * 48000) - len(x))).astype("f4")
def video(name, spuren, codec="aac", bild=True, spaet={}, zeit=None, meta=None):
    p = V + "/" + name
    with av.open(p, "w") as c:
        if meta: c.metadata["creation_time"] = meta
        if bild: v = c.add_stream("mpeg4", rate=5); v.width, v.height, v.pix_fmt = 160, 90, "yuv420p"
        S = []
        for t, x in spuren:
            s = c.add_stream(codec, rate=48000); s.codec_context.layout = "stereo"; s.codec_context.bit_rate = 160000
            if t: s.metadata["title"] = t
            S.append((s, x))
        lang = max((len(x) / 48000 for _, x in spuren), default=3)
        if bild:
            for i in range(int(lang * 5)):
                b = av.VideoFrame.from_ndarray(np.full((90, 160, 3), i % 255, np.uint8), format="rgb24"); b.pts = i
                for k in v.encode(b): c.mux(k)
        for i in range(0, int(lang * 48000), 1024):
            for n, (s, x) in enumerate(S):
                y = x[i:i + 1024]
                if len(y) < 1024: continue
                b = av.AudioFrame.from_ndarray(np.stack([y, y]), format="fltp", layout="stereo"); b.sample_rate = 48000; b.pts = i + int(spaet.get(n, 0) * 48000); b.time_base = Fraction(1, 48000)
                for k in s.encode(b): c.mux(k)
        for s, _ in S:
            for k in s.encode(None): c.mux(k)
        if bild:
            for k in v.encode(None): c.mux(k)
    if zeit: os.utime(p, (zeit.timestamp(),) * 2)
    return p
Z = lambda t: dt.datetime.fromisoformat(t).astimezone()
A1, A2, B1, ich = (rede(*x) for x in (("de_DE-thorsten-medium", 100, 1, 300), ("de_DE-thorsten-medium", 90, 2, 300), ("de_DE-kerstin-low", 90, 3, 700), ("de_DE-karlsson-low", 40, 4, 1100)))
mik = np.roll(np.pad(ich, (0, len(A1) - len(ich))), 48000 * 30) * .5; mik2 = np.pad(ich * .5, (0, len(A2) - len(ich)))
video("2026-12-12 10-27-03.mkv", [("", (A1 + mik) * .9), ("Mikrofon", mik), ("Desktop", A1), ("", A1 * 0)])
video("2026-12-12 10-36-00.mkv", [("", (A2 + mik2) * .9), ("Mikrofon", mik2), ("Desktop", A2), ("", A2 * 0)])
video("2026-12-12 10-50-00.mp4", [("", B1)])
video("Klausurvorbereitung.mp4", [("", B1[:48000 * 20])], zeit=Z("2026-12-13T09:00:20"), meta="2026-12-13T09:00:00.000000Z")      # Ortszeit als Weltzeit ausgegeben
video("versetzt.mkv", [("Mic/Aux", rede("de_DE-karlsson-low", 20, 9, 500)), ("Spiel", rede("de_DE-kerstin-low", 20, 9, 900))], spaet={1: 5}, zeit=Z("2026-12-14T10:00:40"))
video("ohne ton.mp4", []); open(V + "/kaputt.mkv", "wb").write(os.urandom(9000)); open(V + "/notiz.txt", "w").write("x")
summen = {f: (os.path.getsize(V + "/" + f), os.path.getmtime(V + "/" + f)) for f in os.listdir(V)}
json.dump({**json.load(open(D + "/d/einstellungen.json")), "auto_transkript": STIMME}, open(D + "/d/einstellungen.json", "w"))
os.makedirs(O + "/alt"); json.dump({"id": "alt", "titel": "", "kurs": "Kurs C", "modus": "live", "start": dt.datetime(2026, 12, 6, 9, 10).astimezone().isoformat(), "dauer": 5, "status": "fertig", "rechner": "x", "spuren": [], "ereignisse": []}, open(O + "/alt/aufnahme.json", "w"))
a = App(); atexit.register(lambda: a.p.kill())
def warte(f, s=60):
    t = time.time()
    while time.time() - t < s:
        r = f()
        if r: return r
        time.sleep(.2)
T = lambda **d: a("/api/termine", d)["wert"]
T(pfade=[D + "/Videos"]); s = warte(lambda: (x := a("/api/termine"))["termine"] and not x["arbeitet"] and x, 200)
g = [[t["name"][:19] for t in x["teile"]] for x in s["termine"]]
pruef("Fünf Dateien erkannt, Rest übersprungen", sum(map(len, g)) == 5 and any("2 Dateien ohne" in h["text"] for h in a("/api/stand")["hinweise"]), g)
for x in s["termine"]: print("    ", x["start"][:16], x["vor"], [(t["name"], t["spuren"], t["grenze"]) for t in x["teile"]])
if STIMME: pruef("Gleiche Stimme verbindet, andere trennt", [len(x) for x in g] == [2, 1, 1, 1], g)
pruef("Falsche Zeitzone erkannt", s["termine"][-2]["start"].startswith("2026-12-13T09:00"), s["termine"][-2]["start"])
pruef("Kurs aus Wochentag und Uhrzeit, Titel aus Dateiname", s["termine"][-2]["kurs"] == "Kurs C" and s["termine"][-2]["titel"] == "Klausurvorbereitung", s["termine"][-2])
if not STIMME and len(s["termine"][0]["teile"]) == 3: s = T(trennen=s["termine"][0]["teile"][2]["id"])
e = s["termine"][0]["teile"]
if len(e) == 1: s = T(verbinden=s["termine"][1]["id"]); pruef("Von Hand verbinden", len(s["termine"][0]["teile"]) == 2)
z2 = s["termine"][0]["teile"][1]["id"]; s = T(trennen=z2); pruef("Von Hand trennen", len(s["termine"][0]["teile"]) == 1); s = T(verbinden=z2); pruef("Und wieder verbinden", len(s["termine"][0]["teile"]) == 2)
s = T(angabe={"id": s["termine"][0]["id"], "kurs": "Kurs B (Beispiel)", "titel": "Film"}); n = T(los=True); pruef("Vier Termine eingelesen", n == 4 and a("/api/termine")["termine"] == [])
liste = lambda: {m["start"][:16]: m for m in a("/api/liste") if m["id"] != "alt"}
l = warte(lambda: len(x := liste()) == 4 and not a("/api/stand")["import"] and x, 120) or liste(); print("    ", {k: [(q["rolle"], q["titel"], q["name"]) for q in m["spuren"]] for k, m in l.items()})
m = l["2026-12-12T10:27"]; pruef("Mischung und stumme Spur weg, Mikrofon zugeordnet", [(q["rolle"], q["name"]) for q in m["spuren"]] == [("mikrofon", "Mikrofon"), ("system", "Desktop")], m["spuren"])
pruef("Zwei Teile hintereinander, richtige Zeiten", len(m["teile"]) == 2 and abs(m["dauer"] - 190) < .3 and abs(m["teile"][1]["t"] - 100) < .1 and m["teile"][1]["start"].startswith("2026-12-12T10:36") and m["kurs"].startswith("Kritische") and m["titel"] == "Film", m)
y, x = ton(m, "system"), ton(m, "mikrofon"); soll = np.concatenate([A1, A2]); k = lambda p, q: np.corrcoef(*(np.abs(v[:min(len(p), len(q)) // 4800 * 4800]).reshape(-1, 4800).mean(1) for v in (p, q)))[0, 1]
pruef("Ton stimmt über beide Teile", (k(y, soll) > .97 or not STIMME) and abs(len(x) - len(y)) < 10, k(y, soll))
pruef("Pegelkurve passt zur Länge", all(abs(len(v) - 1200) < 5 for v in a("/api/pegel?id=" + urllib.parse.quote(m["id"])).values()))
v = l["2026-12-14T10:00"]; q = ton(v, "system"); pruef("Später beginnende Spur bleibt synchron", np.abs(q[:int(4.7 * 48000)]).max() < .02 and np.abs(q[int(5.2 * 48000):8 * 48000]).max() > .1 and v["spuren"][0]["name"] == "Mic/Aux", v["spuren"])
pruef("Originale unberührt", summen == {f: (os.path.getsize(V + "/" + f), os.path.getmtime(V + "/" + f)) for f in os.listdir(V)})
gr = sum(os.path.getsize(f"{O}/{m['id']}/{f}") for f in os.listdir(f"{O}/{m['id']}") if f.endswith("opus")); pruef("Klein gespeichert", gr / 190 / 2 * 3600 / 1e6 < 25, f"{gr / 190 / 2 * 3600 / 1e6:.1f} MB je Stunde und Spur")
T(pfade=[V]); s = warte(lambda: (x := a("/api/termine"))["termine"] and not x["arbeitet"] and x, 200); pruef("Schon Eingelesenes ist abgewählt", all(x["da"] and not x["an"] for x in s["termine"])); T(leeren=True)
if STIMME:
    l = warte(lambda: all((x["transkript"] or {}).get("zustand") == "fertig" for x in liste().values()) and liste(), 400) or liste()
    m = l["2026-12-12T10:27"]; t = a("/api/transkript?id=" + urllib.parse.quote(m["id"])); pruef("Transkript: Ich und Dozent, über beide Teile dieselben", sorted(t["sprecher"].values()) == ["Ich", "Person 1"] and set(t["stimmen"]) == set(t["sprecher"]), t["sprecher"])
    # Trennen und wieder zusammenfügen
    n = a("/api/trennen", {"id": m["id"], "teil": 1})["wert"]; l = liste(); x, y = l["2026-12-12T10:27"], l["2026-12-12T10:36"]; u = a("/api/transkript?id=" + urllib.parse.quote(y["id"]))
    pruef("Trennen", abs(x["dauer"] - 100) < .1 and abs(y["dauer"] - 90) < .3 and u["abschnitte"][0]["von"] >= -.3 and u["abschnitte"][-1]["bis"] < 91 and y["kurs"] == m["kurs"], (x["dauer"], y["dauer"]))
    pruef("Ton nach dem Trennen", k(ton(y, "system"), A2) > .97, k(ton(y, "system"), A2))
    i = a("/api/zusammen", {"id": y["id"], "mit": x["id"]})["wert"]; l = liste(); m2 = l["2026-12-12T10:27"]; t2 = a("/api/transkript?id=" + urllib.parse.quote(i))
    pruef("Zusammenfügen ergibt dasselbe", m2["id"] == i and abs(m2["dauer"] - m["dauer"]) < .1 and len(l) == 4 and sorted(t2["sprecher"].values()) == ["Ich", "Person 1"] and [z["text"] for z in t2["abschnitte"]] == [z["text"] for z in t["abschnitte"]] and all(abs(p["von"] - q["von"]) < .1 for p, q in zip(t["abschnitte"], t2["abschnitte"])), (m2["dauer"], t2["sprecher"]))
    pruef("Ton nach dem Zusammenfügen", k(ton(m2, "system"), soll) > .97)
# Live-Aufnahme wird nach dem Transkript klein
m = aufnehmen(a, 8); 
if not STIMME: json.dump({"sprecher": {}, "abschnitte": []}, open(f"{O}/{m['id']}/transkript.json", "w"))
vor = freq(ton(m, "system")); r = warte(lambda: sorted(f for f in os.listdir(f"{O}/{m['id']}") if f.endswith(("flac", "opus"))) == ["mikrofon.opus", "system.opus"], 90); m = next(x for x in a("/api/liste") if x["id"] == m["id"])
pruef("Live-Aufnahme verkleinert", r and all(q["datei"].endswith(".opus") for q in m["spuren"]) and abs(freq(ton(m, "system")) - vor) < 2 and abs(len(ton(m, "system")) / 48000 - m["dauer"]) < .05, os.listdir(f"{O}/{m['id']}"))
c, b = a(f"/ton?id={urllib.parse.quote(m['id'])}&rolle=system", kopf={"Range": "bytes=0-3"}, roh=True); pruef("Abspielen liefert Opus" if sys.platform != "darwin" else "Abspielen liefert WAV", c == 206 and b == (b"RIFF" if sys.platform == "darwin" else b"OggS"))
import io; u = f"/ton?id={urllib.parse.quote(m['id'])}&rolle=system&wav=1"; g_, d_ = a(u, roh=True); y, _ = sf.read(io.BytesIO(d_), dtype="int16"); s_, t_ = a(u, kopf={"Range": "bytes=300001-500002"}, roh=True); z, _ = sf.read(f"{O}/{m['id']}/system.opus", dtype="int16")
pruef("Entpackter Ton ist bytegenau, auch mittendrin", len(y) == len(z) and np.array_equal(y, z) and s_ == 206 and len(t_) == 200002 and np.abs(np.frombuffer(t_[1:-1], "<i2").astype(int) - z[(300002 - 44) // 2:][:100000]).max() <= 40, (len(y), len(z), len(t_)))
pruef("Keine Fehlermeldungen", not [h for h in a("/api/stand")["hinweise"] if "Dateien ohne" not in h["text"]], a("/api/stand")["hinweise"])
import termine
w = termine.begriffe("Die Belichtung steuert man über die Blende. Bei der Belichtung hilft das Filmkorn. Filmkorn und Belichtung, ein Beispiel, noch ein Beispiel."); pruef("Begriffe", set(w.values()) == {"Belichtung", "Filmkorn"}, w)
def reihe(*x):
    l = [{"id": str(i), "start": Z("2026-12-12T00:00") + dt.timedelta(minutes=s), "dauer": d * 60} for i, (s, d) in enumerate(x)]; termine.ordne(l); return "".join("-" if y["grenze"] is None else "+" if y["grenze"]["zusammen"] else "|" for y in l)
pruef("Zeitregeln", (reihe((600, 50), (651, 40)), reihe((600, 50), (665, 40)), reihe((600, 90), (720, 90)), reihe((600, 100), (820, 60)), reihe((600, 30), (620, 60))) == ("-+", "-+", "-|", "-|", "-|"), (reihe((600, 50), (651, 40)), reihe((600, 50), (665, 40)), reihe((600, 90), (720, 90)), reihe((600, 100), (820, 60)), reihe((600, 30), (620, 60))))
a.p.kill(); a.p.wait(); print(open(D + "/d/import.log").read()[-1500:]); shutil.rmtree(D, ignore_errors=True); print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
