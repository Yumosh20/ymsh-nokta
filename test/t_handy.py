"""Empfang vom Handy: koppeln, übertragen, abbrechen, fortsetzen, falsche Daten, Absturz."""
import base64, hashlib, os, shutil, socket, ssl, sys, time, http.client, uuid, threading
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py"), encoding="utf-8").read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
import atexit, av
P = 47900 + os.getpid() % 80; env.update(MITSCHRIFT_HANDY_PORT=str(P), MITSCHRIFT_HANDY_IP="127.0.0.1", MITSCHRIFT_RUF_IP="127.0.0.1", MITSCHRIFT_RUF_PORT=str(P + 200))
cfg = json.load(open(D + "/d/einstellungen.json")); cfg.update(auto_transkript=False, hinweis_gelesen=True); json.dump(cfg, open(D + "/d/einstellungen.json", "w"))
def ogg(p, sek, f):
    with av.open(p, "w", format="ogg") as c:
        s = c.add_stream("libopus", rate=48000); s.codec_context.layout = "mono"; s.codec_context.bit_rate = 32000
        x = (.4 * np.sin(2 * np.pi * f * np.arange(48000 * sek) / 48000) * 32767).astype("<i2")
        for i in range(0, len(x), 960):
            b = x[i:i + 960]
            if len(b) < 960: break
            fr = av.AudioFrame.from_ndarray(b[None], format="s16", layout="mono"); fr.sample_rate = 48000; fr.pts = i
            for k in s.encode(fr): c.mux(k)
        for k in s.encode(None): c.mux(k)
    return open(p, "rb").read()
class Tel:
    def __init__(s, link):
        t = link.split("#")[1].split("~"); s.finger, s.code, s.port, s.ips, s.pc = t[0], t[1], int(t[2]), t[3].split(","), t[4]; s.k = None
    def verb(s):
        c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE; v = http.client.HTTPSConnection("127.0.0.1", s.port, context=c, timeout=20); v.connect()
        import base64; assert base64.urlsafe_b64encode(hashlib.sha256(v.sock.getpeercert(True)).digest()).decode().rstrip("=") == s.finger; return v
    def __call__(s, art, pfad, b=None, k=None):
        v = s.verb(); h = {"Authorization": "Nokta " + (k or s.k)} if (k or s.k) else {}
        if isinstance(b, dict): b = json.dumps(b).encode()
        v.request(art, pfad, b, h); r = v.getresponse(); d = json.loads(r.read()); v.close(); return r.status, d
    def koppeln(s, code=None):
        st, d = s("POST", "/koppeln", {"code": code or s.code, "name": "Galaxy <b>S25</b>", "geraet": "g1"}); 
        if st == 200: s.k = d["id"] + "." + d["schluessel"]
        return st
    def schicke(s, b, u, ab=0, stueck=20000, bis=None):
        while ab < (bis or len(b)):
            t = b[ab:min(ab + stueck, bis or len(b))]; st, d = s("POST", f"/aufnahme/{u}?ab={ab}&von={len(b)}", t); assert st == 200, d; ab = d["da"]
    def fertig(s, b, u, **x): return s("POST", f"/aufnahme/{u}/fertig", {"groesse": len(b), "sha256": hashlib.sha256(b).hexdigest(), "endung": "ogg", "start": "2026-12-01T14:15:00+01:00", "name": "Nokta 01.12.", **x})
def warte(f, s=20):
    t = time.time()
    while time.time() - t < s:
        r = f()
        if r: return r
        time.sleep(.2)
def zu(p):
    with socket.socket() as s: s.settimeout(1); return s.connect_ex(("127.0.0.1", p)) != 0
a = App(); atexit.register(lambda: a.p.kill())
pruef("Ab Werk lauscht nichts im Netz", zu(P) and zu(P + 1) and not a("/api/handy")["an"])
h = a("/api/handy", {"koppeln": True})["wert"]; link = h["koppeln"]["adresse"]; pruef("QR-Code", h["koppeln"]["qr"].startswith("<svg") and f":{P + 1}/#" in link, len(link))
s = op.open(link.split("#")[0]).read().decode(); pruef("Kopplungsseite ohne Geheimnis", "intent://" in s and link.split("~")[1] not in s)
t = Tel(link); pruef("Falscher Code abgelehnt", t.koppeln("x" * 16) == 400); pruef("Ohne Kopplung gesperrt", t("GET", "/hallo")[0] == 401)
pruef("Koppeln", t.koppeln() == 200 and t("GET", "/hallo")[0] == 200); pruef("Code nur einmal gültig", Tel(link).koppeln() == 400); time.sleep(1); pruef("Kopplungsseite danach zu", zu(P + 1))
g = a("/api/handy")["geraete"]; pruef("Gerät in der Liste, Name gesäubert", len(g) == 1 and g[0]["name"] == "Galaxy bS25b", g); c = open(D + "/d/einstellungen.json").read(); pruef("Schlüssel nicht im Klartext gespeichert", t.k.split(".")[1] not in c)
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(1); u.sendto(b"NOKTA1 " + t.finger.encode(), ("127.0.0.1", P)); pruef("Rundruf wird beantwortet", u.recv(99) == b"NOKTA1 %d" % P)
u.sendto(b"NOKTA1 falsch", ("127.0.0.1", P))
try: u.recv(99); ok = False
except TimeoutError: ok = True
pruef("Fremder Rundruf nicht", ok)
b = ogg(D + "/x.ogg", 20, 620); i = uuid.uuid4().hex
t.schicke(b, i, bis=len(b) // 2); pruef("Stand nach Abbruch", t("GET", "/aufnahme/" + i)[1] == {"fertig": False, "da": len(b) // 2})
pruef("Zu früh fertig abgelehnt", t.fertig(b, i)[0] == 400); pruef("Falsche Stelle abgelehnt", t("POST", f"/aufnahme/{i}?ab=0", b"abc")[0] == 400)
a.p.kill(); a.p.wait(); a = App(); t.schicke(b, i, ab=t("GET", "/aufnahme/" + i)[1]["da"]); st, d = t.fertig(b, i, titel="Filmkorn", kurs="Kurs A (Beispiel)", ereignisse=[{"t": 3, "text": "Mikrofon wieder frei"}]); pruef("Fortsetzen nach Neustart", st == 200 and d["fertig"], d)
liste = lambda: [m for m in a("/api/liste") if m.get("handy")]
m = warte(liste)[0]; y = ton(m, "mikrofon"); pruef("Aufnahme da, Ton und Angaben stimmen", abs(m["dauer"] - 20) < .1 and abs(freq(y) - 620) < 2 and m["titel"] == "Filmkorn" and m["kurs"].startswith("Foto") and __import__("datetime").datetime.fromisoformat(m["start"]).timestamp() == 1796130900 and m["status"] == "fertig" and m["ereignisse"] == [{"t": 3.0, "text": "Mikrofon wieder frei"}], m)
pruef("Empfangskopie weggeräumt", warte(lambda: os.listdir(D + "/d/handy") == ["erhalten.json"]), os.listdir(D + "/d/handy"))
pruef("Zweites Senden doppelt nichts", t("GET", "/aufnahme/" + i)[1] == {"fertig": True} and t.fertig(b, i)[1] == {"fertig": True} and time.sleep(1) is None and len(liste()) == 1)
j = uuid.uuid4().hex; f = bytearray(b); f[5000] ^= 1; t.schicke(bytes(f), j); pruef("Übertragungsfehler fällt auf", t.fertig(b, j)[0] == 400 and t("GET", "/aufnahme/" + j)[1]["da"] == 0)
t.schicke(b, j); pruef("Danach klappt es", t.fertig(b, j)[1].get("fertig") and warte(lambda: len(liste()) == 2))
# Während einer Aufnahme annehmen, erst danach einlesen
a("/api/stand?pegel=1"); a("/api/start", {}); k = uuid.uuid4().hex; t.schicke(b, k); ok = t.fertig(b, k)[1].get("fertig"); time.sleep(2); vor = len(liste()); a.p.kill(); a.p.wait(); a = App()
pruef("Absturz vor dem Einlesen: nichts verloren", ok and vor == 2 and warte(lambda: len(liste()) == 3))
# Nachträglich umbenennen, Kurse holen, ausdrücklich noch einmal senden
pruef("Am Handy umbenannt ändert den Rechner", t("POST", f"/aufnahme/{i}/aendern", {"titel": "Neuer Titel", "kurs": "Mein Kurs"}) == (200, {"da": True}) and next(m for m in liste() if m["handy"] == i)["titel"] == "Neuer Titel" and t("POST", f"/aufnahme/{uuid.uuid4().hex}/aendern", {"titel": "x"}) == (200, {"da": False}))
st, d = t("GET", "/kurse"); pruef("Kurse fürs Handy", st == 200 and d["kurse"][0] == "Mein Kurs" and d["gruppen"] == [] and t("GET", "/kurse", k="0" * 16 + "." + "x" * 32)[0] == 401, d)
pruef("Noch einmal senden, solange sie da ist: nicht doppelt", t("GET", f"/aufnahme/{i}?neu=1")[1] == {"fertig": True})
e = next(m for m in liste() if m["handy"] == j); __import__("shutil").rmtree(next(r for r, _, f_ in os.walk(O) if "aufnahme.json" in f_ and json.load(open(r + "/aufnahme.json"))["id"] == e["id"])); warte(lambda: len(liste()) == 2)
pruef("Von selbst kommt Gelöschtes nicht wieder", t("GET", f"/aufnahme/{j}")[1] == {"fertig": True}); pruef("Ausdrücklich gesendet kommt sie wieder", t("GET", f"/aufnahme/{j}?neu=1")[1] == {"fertig": False, "da": 0} and t.schicke(b, j) is None and t.fertig(b, j)[1].get("fertig") and warte(lambda: len(liste()) == 3))
z = uuid.uuid4().hex; t.schicke(b"kein ton" * 9000, z); t.fertig(b"kein ton" * 9000, z); pruef("Unlesbares wird gemeldet und bleibt liegen", warte(lambda: any("Nokta 01.12." in h["text"] for h in a("/api/stand")["hinweise"])) and any(x.startswith(z) for x in os.listdir(D + "/d/handy")))
pruef("Pfadtricks", t("GET", "/aufnahme/..%2f..%2fx")[0] == 404 and t("POST", "/aufnahme/" + "a" * 32 + "/fertig", {"endung": "../x"})[0] == 400)
roh = [socket.create_connection(("127.0.0.1", P)) for _ in range(30)]; pruef("Hängende Verbindungen blockieren nicht", t("GET", "/hallo")[0] == 200); [r.close() for r in roh]
def viele(n, aus): q = uuid.uuid4().hex; t.schicke(b, q); aus.append(t.fertig(b, q)[1].get("fertig"))
aus = []; F = [threading.Thread(target=viele, args=(n, aus)) for n in range(4)]; [x.start() for x in F]; [x.join() for x in F]; pruef("Vier gleichzeitig", aus == [True] * 4 and warte(lambda: len(liste()) == 7, 40), len(liste()))
a("/api/handy", {"trennen": a("/api/handy")["geraete"][0]["id"]}); pruef("Getrenntes Handy ausgesperrt", t("GET", "/hallo")[0] == 401)
a("/api/handy", {"an": False}); pruef("Ausschalten schließt den Zugang", zu(P)); a("/api/handy", {"an": True}); a("/api/handy", {"an": False}); time.sleep(.7); a("/api/handy", {"an": True}); pruef("Wieder einschalten", not zu(P))
# Der Rechner sucht Handys und lädt sie ein
tel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); tel.bind(("127.0.0.1", P + 200)); tel.settimeout(8); EIN = []
def handy_antwortet():
    try:
        while True:
            d, wo = tel.recvfrom(300)
            if d == b"NOKTA-HANDY?": tel.sendto(b"NOKTA-HANDY! " + base64.urlsafe_b64encode("S24 Ultra".encode()).rstrip(b"="), wo)
            else: EIN.append(d.decode().split())
    except OSError: pass
threading.Thread(target=handy_antwortet, daemon=True).start()
a("/api/handy", {"suchen": True}); g = warte(lambda: a("/api/handy")["handys"]); pruef("Rechner findet Handy mit offener App", g == [{"ip": "127.0.0.1", "name": "S24 Ultra"}], g)
try: a("/api/handy", {"einladen": "10.9.9.9"}); ok = False
except urllib.error.HTTPError: ok = True
pruef("Nur gefundene Handys einladen", ok)
h = a("/api/handy", {"einladen": "127.0.0.1"})["wert"]; e = warte(lambda: EIN); pruef("Einladung kommt an und öffnet das Koppeln", e and e[0][0] == "NOKTA-KOMM" and e[0][1] == str(P) and h["koppeln"], e); a("/api/handy", {"koppeln": False}); tel.close()
# Ohne QR-Code: suchen, Zahl vergleichen, am Rechner bestätigen
def suche():
    u.sendto(b"NOKTA?", ("127.0.0.1", P))
    try: return u.recv(300).decode().split()
    except TimeoutError: return None
def unb(x): return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
def b6(x): return base64.urlsafe_b64encode(x).decode().rstrip("=")
pruef("Außerhalb des Koppelns unsichtbar", suche() is None)
a("/api/handy", {"name": "Studio <PC>"})
pruef("Ohne offenes Fenster keine Anfrage", Tel(link)("POST", "/anfrage", {"bund": "x", "name": "n"})[0] == 400)
h = a("/api/handy", {"koppeln": True})["wert"]; t2 = Tel(h["koppeln"]["adresse"]); s_ = suche(); pruef("Suche findet den Rechner mit Namen", s_ and s_[0] == "NOKTA!" and int(s_[1]) == P and unb(s_[2]).decode() == "Studio PC", s_)
def anfrage(tel, name, geraet):
    z = os.urandom(32); st, d = tel("POST", "/anfrage", {"bund": b6(hashlib.sha256(z).digest()), "name": name, "geraet": geraet}); return z, st, d
z, st, d = anfrage(t2, "Zweites Handy", "g2"); ich = {"nr": d["nr"], "zufall": b6(z)}
pruef("Vor dem Aufdecken keine Zahl am Rechner", st == 200 and a("/api/handy")["anfrage"] is None)
pruef("Zweites Gerät muss warten", anfrage(t2, "Fremd", "g3")[1] == 400)
pruef("Falsche Zufallszahl abgelehnt", t2("POST", "/anfrage/zeigen", {"nr": d["nr"], "zufall": b6(os.urandom(32))})[0] == 400)
t2("POST", "/anfrage/zeigen", ich); soll = "%06d" % (int.from_bytes(hashlib.sha256(b"NOKTA-ZAHL" + unb(t2.finger) + unb(d["zufall"]) + z).digest()[:8], "big") % 1000000)
f_ = a("/api/handy")["anfrage"]; pruef("Beide rechnen dieselbe Zahl", f_ and f_["zahl"] == soll and f_["name"] == "Zweites Handy", (f_, soll))
pruef("Ohne Ja kein Schlüssel", t2("POST", "/anfrage/stand", ich)[1] == {"wartet": True})
a("/api/handy", {"zusagen": f_["nr"]}); st, e = t2("POST", "/anfrage/stand", ich); t2.k = e["id"] + "." + e["schluessel"]; pruef("Nach dem Ja gekoppelt", st == 200 and t2("GET", "/hallo")[0] == 200)
t2("GET", "/hallo?name=Neuer%20Name"); pruef("Namen auf beiden Seiten änderbar", a("/api/handy")["geraete"][-1]["name"] == "Neuer Name" and t2("GET", "/hallo")[1]["name"] == "Studio PC", a("/api/handy")["geraete"])
t2("POST", "/anfrage/weg", ich); pruef("Abbruch am Handy nimmt das Ja zurück", t2("GET", "/hallo")[0] == 401)
a("/api/handy", {"koppeln": True}); z, st, d = anfrage(t2, "Nein", "g4"); ich = {"nr": d["nr"], "zufall": b6(z)}; t2("POST", "/anfrage/zeigen", ich); a("/api/handy", {"ablehnen": d["nr"]}); pruef("Ablehnen", t2("POST", "/anfrage/stand", ich)[0] == 400)
st_ = [anfrage(t2, "Viele", "g5")[1] for _ in range(9)]; pruef("Versuche begrenzt", st_.count(200) == 7 and st_[-1] == 400, st_)
a("/api/handy", {"koppeln": False}); pruef("Fenster zu, wieder unsichtbar", suche() is None)
try: from playwright.sync_api import sync_playwright
except ImportError: sync_playwright = None
if sync_playwright:
  with sync_playwright() as w:
    br = w.chromium.launch(); s = br.new_page(viewport={"width": 1180, "height": 780}); er = []; s.on("pageerror", lambda e: er.append(str(e))); s.goto(f"{a.b}/?k={a.k}"); s.click("#hauf"); s.wait_for_selector("#qr svg"); s.wait_for_timeout(400); s.screenshot(path="/tmp/h1.png"); s.screenshot(path="/tmp/h1.png")
    t = Tel(a("/api/handy")["koppeln"]["adresse"]); t.koppeln(); s.wait_for_selector("#hliste .geraet"); s.wait_for_timeout(300); s.screenshot(path="/tmp/h2.png"); pruef("Oberfläche koppelt", not s.is_visible("#qr") and not er, er)
    s.click("#hneu"); s.wait_for_selector("#qr svg"); t3 = Tel(a("/api/handy")["koppeln"]["adresse"]); z, st, d = anfrage(t3, "Galaxy S24 Ultra", "g6"); t3("POST", "/anfrage/zeigen", {"nr": d["nr"], "zufall": b6(z)}); s.wait_for_selector("#hja"); s.screenshot(path="/tmp/h3.png")
    s.click("#hja"); s.wait_for_selector("#hfrage", state="hidden"); pruef("Oberfläche bestätigt ohne QR", len(a("/api/handy")["geraete"]) == 2 and not er, er)
    s.click("#hzu"); s.click("#hauf"); s.wait_for_timeout(300); pruef("Zeigt danach die Liste statt eines Codes", s.is_visible("#hliste .geraet") and not s.is_visible("#qr")); br.close()
a.p.kill(); a.p.wait(); shutil.rmtree(D, ignore_errors=True); print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
