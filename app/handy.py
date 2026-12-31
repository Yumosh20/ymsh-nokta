"""Nimmt Aufnahmen vom Handy entgegen, nur im eigenen Netz und nur von gekoppelten Handys.

Das Handy kennt den Fingerabdruck unseres Zertifikats aus dem QR-Code, darum kann sich niemand dazwischensetzen.
Bestätigt wird erst, wenn die Datei vollständig und mit richtiger Prüfsumme auf der Platte liegt. Danach darf das Handy löschen.
"""
import base64, hashlib, hmac, json, os, re, secrets, select, shutil, socket, ssl, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HAFEN = int(os.environ.get("MITSCHRIFT_HANDY_PORT", 47830))
RUFHAFEN = int(os.environ.get("MITSCHRIFT_RUF_PORT", 47832))      # dort lauscht die Handy-App, solange sie offen ist
STUECK, GROESSTE = 8 << 20, 4 << 30
GUELTIG = 600
ANFRAGEN, WARTEN = 8, 90      # Anfragen ohne QR-Code je Fenster; so lange bleibt eine offen
FALSCH = re.compile(r"vethernet|wsl|virtualbox|vmware|docker|hyper-v|tailscale|zerotier|loopback|bluetooth|utun|bridge|awdl|llw", re.I)
SEITE = """<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ymshNokta</title>
<style>body{background:#17181b;color:#eceae5;font:17px/1.5 system-ui,sans-serif;margin:0;padding:18vh 26px;max-width:460px}h1{font-size:25px;line-height:1.25}p{color:#9b9fa8}
a{display:block;background:#eceae5;color:#17181b;text-align:center;font-weight:600;padding:16px;border-radius:12px;margin:26px 0;text-decoration:none}</style>
<h1>Handy mit dem Rechner verbinden</h1><p>Öffnet die App und fragt dort noch einmal nach.</p><a id="a">In ymshNokta öffnen</a><p>Passiert nichts, fehlt die App auf diesem Handy.</p>
<script>const d=location.hash.slice(1);if(/^[\\w.,~-]+$/.test(d))document.getElementById("a").href="intent://koppeln?d="+d+"#Intent;scheme=yumoshnokta;package=de.yumosh.nokta;end"</script></html>"""


def b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64(s):
    return base64.urlsafe_b64decode(str(s) + "=" * (-len(str(s)) % 4))


def zahl(finger, rechner, handy):
    """Sechs Ziffern, die Handy und Rechner zeigen. Stimmen sie, sitzt niemand dazwischen."""
    return "%06d" % (int.from_bytes(hashlib.sha256(b"NOKTA-ZAHL" + finger + rechner + handy).digest()[:8], "big") % 1000000)


def sauber(name, sonst=""):
    return re.sub(r"[^\w .()+-]", "", str(name or ""))[:40].strip() or sonst


def adressen():
    """Eigene IPv4-Adressen im lokalen Netz, die wahrscheinlichste zuerst."""
    if os.environ.get("MITSCHRIFT_HANDY_IP"):
        return [os.environ["MITSCHRIFT_HANDY_IP"]]
    import ipaddress, psutil
    haupt, aus, an = None, [], psutil.net_if_stats()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))       # schickt nichts, fragt nur nach dem Weg
            haupt = s.getsockname()[0]
    except OSError:
        pass
    for name, l in psutil.net_if_addrs().items():
        for a in l:
            if a.family == socket.AF_INET and (name not in an or an[name].isup):
                ip = ipaddress.ip_address(a.address)
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    aus.append((a.address != haupt or bool(FALSCH.search(name)), bool(FALSCH.search(name)), a.address))
    return [x[2] for x in sorted(aus)][:4]


def rundruf():
    """(eigene Adresse, Rundrufadresse) je Netz. Unter macOS geht 255.255.255.255 nicht über jede Karte, darum beides."""
    if os.environ.get("MITSCHRIFT_RUF_IP"):
        return [("0.0.0.0", os.environ["MITSCHRIFT_RUF_IP"])]
    import psutil
    eigene, aus = adressen(), []
    for l in psutil.net_if_addrs().values():
        for a in l:
            if a.family == socket.AF_INET and a.address in eigene:
                aus += [(a.address, z) for z in {a.broadcast or "255.255.255.255", "255.255.255.255"}]
    return aus


def suche_handys(dauer=1.0):
    """Handys mit offener App im eigenen Netz."""
    offen, da = {}, {}
    try:
        for ich, ziel in rundruf():
            try:
                if ich not in offen:
                    s = offen[ich] = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((ich, 0))
                    s.setblocking(False)
                offen[ich].sendto(b"NOKTA-HANDY?", (ziel, RUFHAFEN))
            except OSError:
                continue
        ende = time.monotonic() + dauer
        while offen and len(da) < 20 and time.monotonic() < ende:
            for s in select.select(list(offen.values()), [], [], .1)[0]:
                try:
                    d, wo = s.recvfrom(300)
                    t = d.decode("ascii").split(" ")
                    if len(t) == 2 and t[0] == "NOKTA-HANDY!" and re.fullmatch(r"[\w-]{1,200}", t[1]):
                        da[wo[0]] = {"ip": wo[0], "name": sauber(unb64(t[1]).decode("utf-8", "ignore"), "Handy")}
                except (OSError, ValueError):
                    continue
    finally:
        for s in offen.values():
            s.close()
    return sorted(da.values(), key=lambda x: x["name"].lower())


def zertifikat(pfad):
    """Eigenes Zertifikat, einmal erzeugt. Gibt den Fingerabdruck zurück."""
    if not os.path.exists(pfad):
        import datetime as dt
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ec
        k, n, jetzt = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "yumosh Nokta")]), dt.datetime.now(dt.timezone.utc)
        c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(jetzt - dt.timedelta(days=2)).not_valid_after(jetzt + dt.timedelta(days=9000)).sign(k, hashes.SHA256()))
        tmp = pfad + ".teil"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()) + c.public_bytes(ser.Encoding.PEM))
        os.replace(tmp, pfad)
    with open(pfad, encoding="ascii") as f:
        t = f.read()
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(t[t.index("-----BEGIN CERT"):])).digest()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"     # unter Windows hieße das: zwei Programme auf demselben Port

    def handle_error(self, *a):
        pass


class Handy:
    def __init__(self, rek):
        self.rek, self.l = rek, threading.RLock()
        self.ordner = os.path.join(rek.daten, "handy")
        os.makedirs(self.ordner, exist_ok=True)
        self.merk = os.path.join(self.ordner, "erhalten.json")
        try:
            with open(self.merk, encoding="utf-8") as f:
                self.erhalten = json.load(f)
        except (OSError, ValueError):
            self.erhalten = []
        self.server = self.seite = self.udp = None
        self.fehler, self.code, self.bis, self.versuche = "", None, 0, 0
        self.anfrage, self.anfragen, self.verbindungen = None, 0, 0
        self.gefunden, self.sucht = [], False
        self.schliesst = None
        self.laden, self.zuletzt, self.sperren = {}, {}, {}
        if self.cfg()["an"]:
            self._an()
        # Was vor einem Absturz ankam, aber noch nicht eingelesen war
        for f in sorted(os.listdir(self.ordner)):
            if f.endswith(".info"):
                self._einlesen(os.path.join(self.ordner, f))

    def cfg(self):
        c = self.rek.cfg.get("handy") or {}
        return {"an": bool(c.get("an")), "geraete": c.get("geraete") or [], "name": str(c.get("name") or "")}

    def name(self):
        return self.cfg()["name"] or rechnername()

    def _setze(self, **neu):
        self.rek.cfg["handy"] = {**self.cfg(), **neu}
        self.rek.sichern()

    # ----- Ein und aus -----
    def _an(self):
        with self.l:
            if self.server:
                return
            try:
                pem = os.path.join(self.rek.daten, "handy.pem")
                self.finger = zertifikat(pem)
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(pem)
                self.server = Server(("0.0.0.0", HAFEN), self._annahme(ctx))
                self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.udp.bind(("0.0.0.0", HAFEN))
                self.udp.settimeout(.5)      # ein wartender Faden hielte den Port sonst auch nach dem Schließen fest
                self.fehler = ""
            except (OSError, ssl.SSLError) as e:
                self._aus()
                self.fehler = f"Empfang vom Handy startet nicht: {e}"
                return
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            threading.Thread(target=self._rufe, args=(self.udp,), daemon=True).start()

    def _aus(self):
        with self.l:
            self._koppeln_ende()
            self.anfrage = None
            s, u, self.server, self.udp = self.server, self.udp, None, None
            if u:
                u.close()
            if s:
                s.shutdown()
                s.server_close()

    def _rufe(self, u):
        """Das Handy fragt per Rundruf, unter welcher Adresse wir gerade zu finden sind."""
        soll = b"NOKTA1 " + b64(self.finger).encode()
        while u is self.udp:
            try:
                d, wo = u.recvfrom(200)
                if d == soll:
                    u.sendto(b"NOKTA1 %d" % HAFEN, wo)
                elif d == b"NOKTA?" and self.code and time.monotonic() < self.bis:      # Suche ohne QR-Code, nur beim Koppeln
                    u.sendto(("NOKTA! %d %s" % (HAFEN, b64(self.name().encode()))).encode(), wo)
            except (ConnectionError, TimeoutError):      # Windows meldet hier, dass ein Empfänger weg ist
                continue
            except OSError:
                return

    # ----- Koppeln -----
    def _koppeln_ende(self):
        s, self.seite, self.code, self.gefunden = self.seite, None, None, []
        if self.anfrage and not self.anfrage.get("antwort"):
            self.anfrage = None
        if s:
            self.schliesst = threading.Thread(target=lambda: (s.shutdown(), s.server_close()), daemon=True)
            self.schliesst.start()

    def koppeln(self):
        with self.l:
            self._setze(an=True)
            self._an()
            if self.fehler:
                raise ValueError(self.fehler)
            self.code, self.bis, self.versuche = secrets.token_urlsafe(12), time.monotonic() + GUELTIG, 0
            self.anfrage, self.anfragen = None, 0
            if self.schliesst:                  # der Port der alten Kopplungsseite muss erst frei sein
                self.schliesst.join(2)
            if not self.seite:
                class H(BaseHTTPRequestHandler):
                    timeout = 15

                    def log_message(self, *a):
                        pass

                    def do_GET(self):
                        b = SEITE.encode()
                        self.send_response(200 if self.path == "/" else 404)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(b) if self.path == "/" else 0))
                        self.end_headers()
                        if self.path == "/":
                            self.wfile.write(b)
                try:
                    self.seite = Server(("0.0.0.0", HAFEN + 1), H)
                except OSError as e:
                    raise ValueError(f"Koppeln geht gerade nicht: {e}")
                threading.Thread(target=self.seite.serve_forever, daemon=True).start()

    def adresse(self):
        ip = adressen()
        if not ip:
            return None
        name = b64(self.name().encode()[:60])
        return f"http://{ip[0]}:{HAFEN + 1}/#{b64(self.finger)}~{self.code}~{HAFEN}~{','.join(ip)}~{name}"

    def _suche(self):
        try:
            self.gefunden = suche_handys()
        finally:
            self.sucht = False

    def lade_ein(self, ip):
        """Bittet ein gefundenes Handy, den Zahlenvergleich zu öffnen. Verbunden wird erst nach beiden Bestätigungen."""
        if not any(h["ip"] == ip for h in self.gefunden):
            raise ValueError("Dieses Handy ist nicht mehr zu sehen")
        if not self.code or time.monotonic() > self.bis:
            self.koppeln()
        self.anfragen = 0
        d = ("NOKTA-KOMM %d %s" % (HAFEN, b64(self.name().encode()[:60]))).encode()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for _ in range(2):      # ein einzelnes Paket geht im WLAN schon mal verloren
                s.sendto(d, (ip, RUFHAFEN))

    def stand(self):
        with self.l:
            if self.code and time.monotonic() > self.bis:
                self._koppeln_ende()
            c, k = self.cfg(), None
            if self.code:
                u = self.adresse()
                k = {"rest": int(self.bis - time.monotonic()), "adresse": u, "qr": qr(u) if u else None}
            a = self.anfrage
            frage = {"nr": a["nr"], "name": a["name"], "zahl": a["zahl"]} if a and a["zahl"] and not a.get("antwort") and not a.get("abgelehnt") else None
            return {"an": c["an"], "fehler": self.fehler, "koppeln": k, "anfrage": frage, "name": self.name(), "verbindungen": self.verbindungen,
                    "handys": self.gefunden, "geraete": [{"id": g["id"], "name": g["name"], "zuletzt": g.get("zuletzt")} for g in c["geraete"]]}

    def setze(self, d):
        with self.l:
            if d.get("koppeln"):
                self.koppeln()
            if d.get("suchen") and not self.sucht:
                self.sucht = True
                threading.Thread(target=self._suche, daemon=True).start()
            if d.get("einladen"):
                self.lade_ein(str(d["einladen"]))
            if "name" in d:
                self._setze(name=sauber(d["name"]))
            a = self.anfrage
            if a and a["zahl"] and d.get("zusagen") == a["nr"] and self.code:
                a["antwort"] = self._neu(a["name"], a["geraet"])
                self._koppeln_ende()
            if a and d.get("ablehnen") == a["nr"]:
                a["abgelehnt"] = True
            if d.get("koppeln") is False:
                self._koppeln_ende()
            if d.get("trennen"):
                self._setze(geraete=[g for g in self.cfg()["geraete"] if g["id"] != d["trennen"]])
            if "an" in d:
                self._setze(an=bool(d["an"]))
                self._an() if d["an"] else self._aus()
                if self.fehler and d["an"]:
                    raise ValueError(self.fehler)

    def laeuft(self):
        with self.l:
            for k, (t, _) in list(self.laden.items()):
                if time.monotonic() - t > 20:
                    del self.laden[k]
            return next((x[1] for x in self.laden.values()), None)

    # ----- Annahme -----
    def _annahme(self, ctx):
        ich = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 40

            def setup(self):     # Handschlag erst im eigenen Faden, sonst blockiert einer alle
                self.request.settimeout(15)
                self.request = ctx.wrap_socket(self.request, server_side=True)
                super().setup()
                ich.verbindungen += 1

            def finish(self):
                try:
                    super().finish()
                finally:
                    self.request.close()

            def log_message(self, *a):
                pass

            offen = 0      # noch nicht gelesener Rest der Anfrage

            def read(self, n):
                b = self.rfile.read(min(n, self.offen))
                self.offen -= len(b)
                return b

            def _antwort(self, d, code=200):
                while self.offen and code >= 400:      # sonst bricht die Verbindung ab, bevor die Antwort ankommt
                    if not self.read(1 << 18):
                        break
                b = json.dumps(d, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                if code >= 400:
                    self.close_connection = True
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b)

            def _tu(self, art):
                try:
                    u = urllib.parse.urlsplit(self.path)
                    n = int(self.headers.get("Content-Length") or 0)
                    if not 0 <= n <= STUECK:
                        return self._antwort({"fehler": "Zu groß"}, 413)
                    self.offen = n
                    if art == "POST" and u.path == "/koppeln":
                        return self._antwort(ich._gekoppelt(json.loads(self.read(2000))))
                    if art == "POST" and u.path == "/anfrage":
                        return self._antwort(ich._anfrage(json.loads(self.read(2000))))
                    m = re.fullmatch(r"/anfrage/(zeigen|stand|weg)", u.path)
                    if art == "POST" and m:
                        return self._antwort(ich._anfrage_schritt(m[1], json.loads(self.read(2000))))
                    g = ich._wer(self.headers.get("Authorization") or "")
                    if not g:
                        return self._antwort({"fehler": "Nicht gekoppelt"}, 401)
                    if art == "GET" and u.path == "/hallo":
                        neu = sauber(dict(urllib.parse.parse_qsl(u.query)).get("name"))
                        if neu and neu != g["name"]:        # am Handy umbenannt
                            with ich.l:
                                ich._setze(geraete=[{**x, "name": neu} if x["id"] == g["id"] else x for x in ich.cfg()["geraete"]])
                        return self._antwort({"name": ich.name()})
                    if art == "GET" and u.path == "/update":
                        return self._antwort(ich.rek.aktuell.handy(u.query))
                    if art == "GET" and u.path == "/update/apk":
                        b = ich.rek.aktuell.handy_stueck(int(u.query))
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(len(b)))
                        self.end_headers()
                        return self.wfile.write(b)
                    if art == "GET" and u.path == "/kurse":
                        return self._antwort(ich._kurse())
                    m = re.fullmatch(r"/aufnahme/([0-9a-f]{32})(/fertig|/aendern)?", u.path)
                    if not m:
                        return self._antwort({"fehler": "Nicht gefunden"}, 404)
                    with ich.l:
                        sperre = ich.sperren.setdefault(m[1], threading.Lock())
                    with sperre:
                        if art == "GET":
                            return self._antwort(ich._stand(m[1], u.query == "neu=1"))
                        if m[2] == "/aendern":
                            return self._antwort(ich._aendern(m[1], json.loads(self.read(n))))
                        if m[2]:
                            return self._antwort(ich._fertig(m[1], json.loads(self.read(n)), g))
                        q = dict(urllib.parse.parse_qsl(u.query))
                        self._antwort(ich._stueck(m[1], int(q["ab"]), self, n, int(q.get("von", 0)), g))
                except (ValueError, KeyError, TypeError) as e:
                    self._antwort({"fehler": str(e)}, 400)
                except (ssl.SSLError, ConnectionError, TimeoutError):
                    self.close_connection = True
                except OSError as e:
                    self._antwort({"fehler": f"Der Rechner kann nicht speichern: {e}"}, 507)

            def do_GET(self):
                self._tu("GET")

            def do_POST(self):
                self._tu("POST")

        return H

    def _gekoppelt(self, d):
        with self.l:
            self.versuche += 1
            ok = self.code and time.monotonic() < self.bis and self.versuche <= 20 and hmac.compare_digest(str(d["code"]).encode(), self.code.encode())
            if not ok:
                raise ValueError("Der Code ist abgelaufen. Bitte am Rechner einen neuen anzeigen.")
            antwort = self._neu(d.get("name"), d.get("geraet"))
            self._koppeln_ende()
        return antwort

    def _neu(self, name, geraet):
        k, id_ = secrets.token_urlsafe(24), secrets.token_hex(8)
        name = sauber(name, "Handy")
        # Dasselbe Handy neu gekoppelt ersetzt seinen alten Eintrag
        rest = [g for g in self.cfg()["geraete"] if not geraet or g.get("geraet") != str(geraet)[:64]]
        self._setze(geraete=rest + [{"id": id_, "name": name, "geraet": str(geraet or "")[:64], "pruef": hashlib.sha256(k.encode()).hexdigest()}])
        self.rek.melden(f"{name} ist verbunden", merken=False)
        return {"id": id_, "schluessel": k, "name": self.name()}

    # ----- Koppeln ohne QR-Code -----
    # Erst legt sich das Handy auf seine Zufallszahl fest (nur die Prüfsumme), dann nennt der Rechner seine,
    # dann deckt das Handy auf. So kann niemand dazwischen die sechs Ziffern passend würfeln.
    def _anfrage(self, d):
        with self.l:
            if not self.code or time.monotonic() > self.bis:
                raise ValueError("Am Rechner zuerst auf „Handy verbinden“ klicken.")
            a, geraet = self.anfrage, str(d.get("geraet", ""))[:64]
            if a and not a.get("abgelehnt") and a["geraet"] != geraet and time.monotonic() - a["zeit"] < WARTEN:
                raise ValueError("Gerade verbindet sich schon ein anderes Gerät.")
            self.anfragen += 1
            if self.anfragen > ANFRAGEN:
                raise ValueError("Zu viele Versuche. Am Rechner das Fenster schließen und neu öffnen.")
            self.anfrage = {"nr": secrets.token_hex(8), "bund": str(d["bund"])[:64], "zufall": secrets.token_bytes(32), "zahl": None,
                            "name": sauber(d.get("name"), "Handy"), "geraet": geraet, "zeit": time.monotonic()}
            return {"nr": self.anfrage["nr"], "zufall": b64(self.anfrage["zufall"]), "name": self.name()}

    def _passend(self, d):
        a, z = self.anfrage, unb64(d["zufall"])
        if not a or a["nr"] != d["nr"] or not hmac.compare_digest(b64(hashlib.sha256(z).digest()).encode(), a["bund"].encode()):
            raise ValueError("Die Anfrage ist abgelaufen. Bitte noch einmal wählen.")
        return a, z

    def _anfrage_schritt(self, was, d):
        with self.l:
            a, z = self._passend(d)
            if was == "zeigen":
                a["zahl"] = a["zahl"] or zahl(self.finger, a["zufall"], z)
                return {}
            if was == "weg":                        # am Handy abgebrochen, auch ein schon erteiltes Ja gilt nicht
                if a.get("antwort"):
                    self._setze(geraete=[g for g in self.cfg()["geraete"] if g["id"] != a["antwort"]["id"]])
                self.anfrage = None
                return {}
            if a.get("abgelehnt"):
                raise ValueError("Am Rechner abgelehnt.")
            return a.get("antwort") or {"wartet": True}

    def _wer(self, kopf):
        m = re.fullmatch(r"Nokta ([0-9a-f]{16})\.([\w-]{32})", kopf)
        return m and next((g for g in self.cfg()["geraete"] if g["id"] == m[1] and
                           hmac.compare_digest(g["pruef"], hashlib.sha256(m[2].encode()).hexdigest())), None)

    def _teil(self, id_):
        return os.path.join(self.ordner, id_ + ".teil")

    def _da(self, id_):
        return next((m for m in self.rek.liste() if id_ == m.get("handy") or id_ in m.get("handys", [])), None)

    def _kurse(self):
        """Kurse für das Handy: aus Notion nach Semester, dazu die zuletzt hier benutzten."""
        g = []
        try:
            g = [{"titel": x["titel"], "kurse": [k["titel"] for k in x["kurse"]][:60]} for x in self.rek.notion.stand().get("gruppen", [])][:12]
        except ValueError:      # Notion gerade nicht erreichbar
            pass
        return {"gruppen": g, "kurse": self.rek.cfg["kurse"][:30]}

    def _aendern(self, id_, d):
        """Am Handy umbenannt, nachdem die Aufnahme schon hier war."""
        m = self._da(id_)
        if m:
            self.rek.aendern(m["id"], {k: str(d[k])[:160] for k in ("titel", "kurs") if k in d})
        return {"da": bool(m)}

    def _stand(self, id_, neu=False):
        # Am Handy ausdrücklich noch einmal gesendet: annehmen, wenn sie hier inzwischen gelöscht wurde
        if neu and id_ in self.erhalten and not self._da(id_) and not any(f.startswith(id_) and not f.endswith(".teil") for f in os.listdir(self.ordner)):
            with self.l:
                from rekorder import schreibe_json
                self.erhalten = [x for x in self.erhalten if x != id_]
                schreibe_json(self.merk, self.erhalten)
        if id_ in self.erhalten:
            return {"fertig": True}
        t = self._teil(id_)
        return {"fertig": False, "da": os.path.getsize(t) if os.path.exists(t) else 0}

    def _stueck(self, id_, ab, ein, n, von, g):
        s = self._stand(id_)
        if s["fertig"]:
            raise ValueError("Schon angekommen")
        if ab != s["da"]:
            raise ValueError("Falsche Stelle")
        if ab + n > GROESSTE:
            raise ValueError("Zu groß")
        if shutil.disk_usage(self.ordner).free < max(0, von - ab) + 1e9:
            raise OSError("Speicher voll")
        with open(self._teil(id_), "ab") as f:
            rest = n
            while rest:
                b = ein.read(min(rest, 1 << 18))
                if not b:
                    raise ConnectionError
                f.write(b)
                rest -= len(b)
        with self.l:
            self.laden[id_] = (time.monotonic(), {"datei": g["name"], "p": min(1, (ab + n) / von) if von else 0})
        return {"da": ab + n}

    def _fertig(self, id_, d, g):
        from rekorder import schreibe_json
        if id_ in self.erhalten:
            return {"fertig": True}
        t = self._teil(id_)
        if not os.path.exists(t) or os.path.getsize(t) != d["groesse"]:
            raise ValueError("Unvollständig")
        h = hashlib.sha256()
        with open(t, "rb+") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
            os.fsync(f.fileno())
        if h.hexdigest() != d["sha256"]:
            os.remove(t)
            raise ValueError("Prüfsumme stimmt nicht")
        e = re.sub(r"[^a-z0-9]", "", str(d.get("endung", "")).lower())[:5] or "ogg"
        ziel = os.path.join(self.ordner, f"{id_}.{e}")
        info = {"id": id_, "datei": os.path.basename(ziel), "geraet": g["name"], **{k: str(d.get(k) or "")[:160].strip() for k in ("titel", "kurs", "start", "name")}}
        info["ereignisse"] = [{"t": float(x["t"]), "text": str(x["text"])[:200]} for x in (d.get("ereignisse") or [])[:200]]
        schreibe_json(ziel + ".info", info)
        os.replace(t, ziel)
        with self.l:
            self.erhalten = (self.erhalten + [id_])[-5000:]
            schreibe_json(self.merk, self.erhalten)
            self.laden.pop(id_, None)
            jetzt = time.strftime("%Y-%m-%dT%H:%M:%S")
            self._setze(geraete=[{**x, "zuletzt": jetzt} if x["id"] == g["id"] else x for x in self.cfg()["geraete"]])
        self._einlesen(ziel + ".info")
        return {"fertig": True}

    def _einlesen(self, info):
        p = info[:-5]
        if not os.path.exists(p):      # Absturz genau vor dem Umbenennen: das Handy schickt es noch einmal
            t = self._teil(os.path.basename(p).split(".")[0])
            os.remove(info) if not os.path.exists(t) else None
            return
        try:
            with open(info, encoding="utf-8") as f:
                self.rek.eingang.hinein([p], json.load(f))
        except (OSError, ValueError) as e:
            self.rek.melden(f"Aufnahme vom Handy nicht lesbar: {e}")


def rechnername():
    return re.sub(r"\.(local|fritz\.box|lan|home)$", "", socket.gethostname()) or "Rechner"


def qr(text):
    import segno
    return segno.make(text, error="m", micro=False).svg_inline(border=3, dark="#17181b", light="#fff", omitsize=True)
