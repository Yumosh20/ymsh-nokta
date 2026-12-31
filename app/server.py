"""Oberfläche und Schnittstelle, nur auf diesem Rechner erreichbar."""
import json, os, re, secrets, subprocess, sys, threading, time, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from aktuell import SEITEN as GITHUB
import diktat
import wortvorlagen
from rekorder import ROLLEN, geraete
import freigaben
import mcp
import zusammenfassung
from schreiber import als_text
from spur import spurdatei

HIER = os.path.dirname(os.path.abspath(__file__))
TYP = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
       ".flac": "audio/flac", ".opus": "audio/ogg", ".wav": "audio/wav", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2"}


def ordner_zeigen(p):
    if sys.platform == "win32":
        os.startfile(p)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])


def starten(rek, zeigen=lambda: None, ordner_waehlen=lambda: None, dateien_waehlen=lambda: None, anzeige=lambda: None, schliessen=lambda: None):
    schluessel = secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _antwort(self, d=None, code=200, typ="application/json", extra=()):
            b = d if isinstance(d, bytes) else json.dumps(d, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def _darf(self, extra=None):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return False
            c = re.search(r"mitschrift=([\w-]+)", self.headers.get("Cookie") or "")
            k = self.headers.get("X-Mitschrift") or (c and c.group(1)) or extra or ""
            return secrets.compare_digest(k, schluessel)

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            try:
                if u.path in ("/", "/anzeige") and secrets.compare_digest(q.get("k", ""), schluessel):
                    with open(os.path.join(HIER, "web", "index.html" if u.path == "/" else "anzeige.html"), "rb") as f:
                        return self._antwort(f.read(), typ=TYP[".html"], extra=[
                            ("Set-Cookie", f"mitschrift={schluessel}; HttpOnly; SameSite=Strict; Path=/")])
                # Der Mac-Player schickt keine Cookies mit, darum darf /ton den Schlüssel auch in der Adresse haben
                if not self._darf(q.get("k") if u.path == "/ton" else None):
                    return self._antwort({"fehler": "Kein Zugriff"}, 403)
                if u.path in ("/figtree.woff2", "/figtree-ext.woff2"):
                    with open(os.path.join(HIER, "web", u.path[1:]), "rb") as f:
                        return self._antwort(f.read(), typ=TYP[".woff2"])
                if u.path == "/bedienung.js":
                    with open(os.path.join(HIER, "web", "bedienung.js"), "rb") as f:
                        return self._antwort(f.read(), typ=TYP[".js"])
                if u.path == "/api/stand":
                    return self._antwort(rek.stand(q.get("pegel") == "1"))
                if u.path == "/api/geraete":
                    return self._antwort({**geraete(), "ordner": rek.cfg["ordner"], "kurse": rek.cfg["kurse"],
                                          "eingang": rek.eingang.cfg(), "transkript": rek.schreiber.wahl({}), "auto_transkript": rek.cfg["auto_transkript"]})
                if u.path == "/api/liste":
                    return self._antwort(rek.liste())
                if u.path == "/api/transkript":
                    return self._antwort(rek.transkript(q["id"]))
                if u.path == "/api/handy":
                    return self._antwort(rek.handy.stand())
                if u.path == "/api/pegel":
                    return self._antwort(rek.pegel(q["id"]))
                if u.path == "/ton":
                    if q["rolle"] != "mikrofon" and q["rolle"] not in ROLLEN:
                        raise ValueError("Unbekannte Spur")
                    rek.sparer.gehoert[q["id"]] = time.monotonic()
                    o, w = rek.pfad(q["id"]), q["rolle"] + os.path.splitext(q.get("d", ""))[1]
                    # Mitten im Abspielen nie von FLAC auf Opus wechseln
                    p = os.path.join(o, w) if w.endswith((".flac", ".opus")) and os.path.exists(os.path.join(o, w)) else spurdatei(o, q["rolle"])
                    if not p:
                        raise ValueError("Spur nicht gefunden")
                    return self._datei(p, p.endswith(".opus") and (sys.platform == "darwin" or q.get("wav") == "1"))
                if u.path == "/api/diktat":
                    s = diktat.stand()
                    s["inAufnahmen"] = rek.cfg["aufnahme_bausteine"]
                    if q.get("geraete") == "1":
                        s["mikrofone"] = [m["name"] for m in geraete().get("mikrofone", [])]
                    return self._antwort(s)
                if u.path == "/api/wortvorlagen":
                    return self._antwort({"liste": wortvorlagen.liste(rek.daten)})
                if u.path == "/api/integrationen":
                    return self._antwort({"namen": [x["name"] for x in mcp.liste(rek.daten)]})
                if u.path == "/api/notion_profile":
                    return self._antwort(rek.notion.liste())
                if u.path == "/api/notion":
                    return self._antwort(rek.notion.stand(q.get("neu") == "1"))
                if u.path == "/api/notion_ordnung":
                    return self._antwort(rek.notion.ordnung(q["id"]))
                if u.path == "/api/notion_seiten":
                    return self._antwort(rek.notion.vorschau(q["id"], q["kurs"]))
                if u.path == "/api/termine":
                    return self._antwort(rek.termine.stand())
                if u.path == "/api/freigaben":
                    return self._antwort(freigaben.liste([rek.cfg["ordner"], rek.eingang.cfg()["ordner"]]))
                if u.path == "/api/update":
                    return self._antwort(rek.aktuell.stand())
                self._antwort({"fehler": "Nicht gefunden"}, 404)
            except (ValueError, KeyError, OSError) as e:
                self._fehler(e)

        def _fehler(self, e):
            if isinstance(e, (BrokenPipeError, ConnectionError)):
                self.close_connection = True
                return
            self._antwort({"fehler": str(e)}, 400)

        def _datei(self, p, als_wav=False):
            import opus
            n = opus.wav_laenge(p) if als_wav else os.path.getsize(p)
            a, b, code = 0, n - 1, 200
            m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
            if m and (m[1] or m[2]):
                a = int(m[1]) if m[1] else max(0, n - int(m[2]))
                b = min(int(m[2]), n - 1) if m[1] and m[2] else n - 1
                code = 206
                if a > b:
                    return self._antwort(b"", 416, extra=[("Content-Range", f"bytes */{n}")])
            with open(p, "rb") as f:
                self.send_response(code)
                self.send_header("Content-Type", "audio/wav" if als_wav else TYP[os.path.splitext(p)[1]])
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(b - a + 1))
                if code == 206:
                    self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
                self.end_headers()
                if als_wav:
                    for d in opus.wav_stuecke(p, a, b):
                        self.wfile.write(d)
                    return
                f.seek(a)
                rest = b - a + 1
                while rest > 0:
                    d = f.read(min(rest, 262144))
                    if not d:
                        break
                    self.wfile.write(d)
                    rest -= len(d)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                roh = self.rfile.read(min(n, 1_000_000))
                if not self._darf() or self.headers.get("Content-Type") != "application/json":
                    return self._antwort({"fehler": "Kein Zugriff"}, 403)
                d = json.loads(roh or b"{}")
                p = self.path
                aus = None
                if p == "/api/start":
                    rek.start(d.get("titel", ""), d.get("kurs", ""))
                elif p == "/api/stopp":
                    aus = rek.stopp()
                elif p == "/api/pause":
                    rek.pause(bool(d["an"]))
                elif p == "/api/einstellen":
                    rek.einstellen(d)
                    anzeige()      # Fenster der Pegelanzeige öffnen, schließen oder anpassen
                elif p == "/api/aendern":
                    rek.aendern(d["id"], d)
                elif p == "/api/transkribieren":
                    rek.transkribieren(d["id"], d)
                elif p == "/api/transkript_stopp":
                    rek.schreiber.stoppe(d["id"])
                elif p == "/api/transkript_aendern":
                    aus = rek.transkript_aendern(d["id"], d)
                elif p == "/api/transkript_text":
                    aus = rek.transkript_text(d["id"])
                elif p == "/api/loeschen":
                    rek.loeschen(d["id"])
                elif p == "/api/ordner_zeigen":
                    ordner_zeigen(rek.pfad(d["id"]) if d.get("id") else rek.cfg["ordner"])
                elif p == "/api/ordner_waehlen":
                    o = ordner_waehlen()
                    if o:
                        rek.einstellen({"ordner": o})
                    aus = rek.cfg["ordner"]
                elif p == "/api/importieren":
                    aus = rek.eingang.hinein(d.get("pfade") or dateien_waehlen() or [])
                elif p == "/api/termine":
                    if d.get("waehlen"):
                        o = [ordner_waehlen()] if d["waehlen"] == "ordner" else dateien_waehlen()
                        d["pfade"] = [x for x in o or [] if x]
                    if d.get("pfade"):
                        rek.termine.hinein(d["pfade"])
                    rek.termine.setze(d)
                    aus = rek.termine.los() if d.get("los") else rek.termine.stand()
                elif p == "/api/notion":
                    if d.get("trennen"):
                        rek.notion.trenne(d["trennen"] if isinstance(d["trennen"], str) else None)
                    if d.get("waehle"):
                        rek.notion.waehle(d["waehle"])
                    if d.get("schluessel"):
                        rek.notion.verbinde(d["schluessel"], d.get("name", ""))
                    aus = rek.notion.liste() if d.get("nur_profile") else rek.notion.stand()
                elif p == "/api/zusammenfassung":
                    if "stil" in d:
                        zusammenfassung.setze_stil(rek.daten, d["stil"])
                    aus = {"stil": zusammenfassung.stil(rek.daten)}
                elif p == "/api/notion_verschieben":
                    aus = rek.notion.verschiebe(d["id"], d["unter"])
                elif p == "/api/notion_projekt":
                    aus = rek.notion.projekt(d.get("name"), d.get("unter"))
                elif p == "/api/wortvorlagen":
                    if "liste" in d:
                        aus = wortvorlagen.setze(rek.daten, d["liste"])
                    elif "verschicken" in d:
                        aus = wortvorlagen.verschicke(d["verschicken"])
                elif p == "/api/diktat":
                    if "setze" in d:
                        if "autostart" in d["setze"] and diktat.programm() and not diktat.laeuft():
                            diktat.starte(True)      # nur das laufende ymshTalk trägt den Autostart ein
                            time.sleep(2)
                        diktat.setze(d["setze"])
                    if d.get("verlauf_leeren"):
                        aus = {"archiv": diktat.verlauf_leeren()}
                    if d.get("verlauf_zurueck"):
                        diktat.verlauf_zurueck(d["verlauf_zurueck"])
                    if d.get("umschalten"):
                        diktat.starte(True, True)
                    if d.get("warntest"):
                        diktat.starte(True, warntest=True)
                    if d.get("mail"):
                        diktat.starte(True, mail=True)
                    if d.get("oeffne") or d.get("dienst"):
                        diktat.starte(bool(d.get("dienst")))
                elif p == "/api/integration_senden":
                    x = next((x for x in mcp.liste(rek.daten) if x["name"] == d["name"]), None)
                    if not x:
                        raise ValueError("Diese Integration gibt es nicht mehr")
                    m = next((m for m in rek.liste() if m["id"] == d["id"]), None)
                    if not m:
                        raise ValueError("Aufnahme nicht gefunden")
                    aus = {"antwort": mcp.rufe(x, {"titel": " ".join(v for v in (m.get("kurs"), m.get("titel")) if v) or "Transkript " + m["start"][:10],
                                                   "kurs": m.get("kurs") or "", "datum": m["start"][:10], "text": als_text(m, rek.transkript(m["id"]))})}
                elif p == "/api/integrationen_datei":
                    ordner_zeigen(mcp.pfad(rek.daten))
                elif p == "/api/notion_titel":
                    aus = rek.notion.titel(d["id"], d)
                elif p == "/api/ki_titel":
                    aus = rek.notion.ki_titel(d["id"], bool(d.get("neu")))
                elif p == "/api/notion_senden":
                    aus = rek.notion.sende(d["id"], d)
                elif p == "/api/update":
                    if d.get("suche"):
                        rek.aktuell.suche()
                    if d.get("los"):
                        rek.aktuell.installiere()
                    if d.get("zurueck"):
                        rek.aktuell.zurueck()
                    aus = rek.aktuell.stand()
                elif p == "/api/oeffnen":      # nur Notion und die eigenen GitHub-Seiten, nie beliebige Adressen
                    if d["adresse"] not in GITHUB and not re.match(r"https://([\w-]+\.)*(notion\.so|notion\.com)/", d["adresse"]):
                        raise ValueError("Unbekannte Adresse")
                    webbrowser.open(d["adresse"])
                elif p == "/api/zusammen":
                    aus = rek.zusammen(d["id"], d["mit"])
                elif p == "/api/trennen":
                    aus = rek.trennen(d["id"], int(d["teil"]))
                elif p == "/api/passt":
                    rek.vorschlag(d["id"], None)
                elif p == "/api/eingang":
                    rek.eingang.setze(d.get("an"), d.get("ordner") or (ordner_waehlen() if d.get("waehlen") else None))
                elif p == "/api/handy":
                    rek.handy.setze(d)
                    aus = rek.handy.stand()
                elif p == "/api/eingang_zeigen":
                    o = rek.eingang.cfg()["ordner"]
                    os.makedirs(o, exist_ok=True)
                    ordner_zeigen(o)
                elif p == "/api/freigaben":
                    if d.get("neustart"):
                        if rek.lauf:
                            raise ValueError("Erst die laufende Aufnahme stoppen.")
                        freigaben.neustart()
                        schliessen()
                    else:
                        freigaben.anfordern(d.get("id"))
                elif p == "/api/zeigen":
                    zeigen()
                else:
                    return self._antwort({"fehler": "Nicht gefunden"}, 404)
                self._antwort({"ok": True, "wert": aus})
            except Exception as e:
                self._fehler(e)

    class S(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, *a):
            pass

    s = S(("127.0.0.1", int(os.environ.get("MITSCHRIFT_PORT", 0))), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_port, schluessel
