"""Quellen überwachen, aufnehmen, Aufnahmen verwalten."""
import datetime, json, os, re, shutil, struct, subprocess, sys, threading, time, uuid

import numpy as np
import soxr

from eingang import Eingang
from aktuell import Aktuell
from handy import Handy
from notion import Notion
from schreiber import Schreiber, aendere, als_text
from sparen import Sparer
from spur import RATE, Spur, Uhr, spurdatei, umwandeln
from termine import Termine

HIER = os.path.dirname(os.path.abspath(__file__))
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
ROLLEN = ("system", "system2", "system3", "system4")      # mehr als 4 blockieren den Player (6 Verbindungen je Fenster)


def nenne(rolle):
    return "Mikrofon" if rolle == "mikrofon" else f"Systemsound {rolle[6:]}".strip()


def mit_altem_namen(wo):
    """Die App hieß bis zum 23.12.2026 yumosh Mitschrift. Vorhandene Ordner weiter benutzen."""
    alt = os.path.join(wo, "yumosh Mitschrift")
    return alt if os.path.isdir(alt) else os.path.join(wo, "yumosh Nokta")


def datenordner():
    if os.environ.get("MITSCHRIFT_DATEN"):
        p = os.environ["MITSCHRIFT_DATEN"]
    elif WIN:
        p = mit_altem_namen(os.environ["APPDATA"])
    elif MAC:
        p = mit_altem_namen(os.path.expanduser("~/Library/Application Support"))
    else:
        p = os.path.expanduser("~/.yumosh-mitschrift")
    os.makedirs(p, exist_ok=True)
    return p


def schreibe_json(pfad, d):
    tmp = f"{pfad}.{threading.get_ident()}.teil"      # je Schreiber eine eigene, sonst nehmen sich zwei die Datei weg
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    for i in range(10):
        try:
            return os.replace(tmp, pfad)
        except PermissionError:      # Syncthing oder Virenscanner liest gerade
            if i == 9:
                raise
            time.sleep(0.1)


def neuer_ordner(wo, start, kurs, titel):
    """Legt den Ordner einer Aufnahme an: Datum, Uhrzeit und lesbarer Name."""
    sauber = re.sub(r"[^\w .-]", "", f"{kurs} {titel}").strip(" .")[:60].strip(" .")
    basis = id_ = f"{start:%Y-%m-%d_%H-%M-%S}" + (f"_{sauber}" if sauber else "")
    n = 1
    while True:
        try:
            os.makedirs(os.path.join(wo, id_))
            return id_, os.path.join(wo, id_)
        except FileExistsError:
            n += 1
            id_ = f"{basis} ({n})"


def vom_handy(m):
    """Kennungen der Handyaufnahmen, die in dieser Aufnahme stecken"""
    return ([m["handy"]] if m.get("handy") else []) + m.get("handys", [])


def lies_json(pfad, ersatz=None):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return ersatz


def quelle_starten(arg):
    k = {"creationflags": 0x08000000} if WIN else {}
    log = open(os.path.join(datenordner(), "quellen.log"), "ab")
    if log.tell() > 2_000_000:
        log.truncate(0)
    try:
        return subprocess.Popen([sys.executable, os.path.join(HIER, "quelle.py"), arg],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, **k)
    finally:
        log.close()


def geraete():
    p = quelle_starten("--liste")
    try:
        aus, _ = p.communicate(timeout=20)
        return json.loads(aus)
    except Exception as e:
        p.kill()
        return {"mikrofone": [], "system": [], "fehler": f"Geräte nicht lesbar ({type(e).__name__})"}


class Quelle:
    """Hält einen Quellenprozess am Leben und verteilt dessen Ton."""

    def __init__(self, rolle, spec, melden):
        self.rolle, self.spec, self.melden = rolle, dict(spec), melden
        self.spur = None
        self.name, self.zustand, self.text = "", "startet", ""
        self.stetig = False
        self.pegel = self.rms = 0.0
        self.t_pegel = self.t_msg = self.t_ton = time.monotonic()
        self.fehlversuche, self.ersatz = 0, False
        self.p, self.aus = None, False
        self.gemeldet = False
        threading.Thread(target=self._lauf, daemon=True).start()
        threading.Thread(target=self._wache, daemon=True).start()

    def stopp(self):
        self.aus = True
        self._toeten()

    def _toeten(self):
        p = self.p
        if p:
            try:
                p.kill()
            except OSError:
                pass

    def _wache(self):
        while not self.aus:
            time.sleep(0.5)
            t = time.monotonic()
            # Prozess hängt, oder ein Gerät, das immer liefern müsste, schweigt
            grenze = 12 if self.zustand == "startet" else 4
            if t - self.t_msg > grenze or (self.zustand == "läuft" and self.stetig and t - self.t_ton > 3):
                self.t_msg = self.t_ton = t
                self._toeten()

    def _lies(self, p, n):
        b = p.stdout.read(n)
        if len(b) < n:
            raise EOFError
        return b

    def _lauf(self):
        while not self.aus:
            wechsel = False
            spec = dict(self.spec)
            if self.ersatz:
                spec["id"], spec["kanal"] = "", 0
            self.t_msg = self.t_ton = time.monotonic()
            resampler = None
            try:
                p = self.p = quelle_starten(json.dumps(spec))
            except OSError as e:
                self.text = str(e)
                time.sleep(2)
                continue
            if self.aus:
                self._toeten()
            try:
                while True:
                    art, n = struct.unpack("<cI", self._lies(p, 5))
                    d = self._lies(p, n) if n else b""
                    self.t_msg = time.monotonic()
                    if art == b"A":
                        self.t_ton = self.t_msg
                        x = np.frombuffer(d, "<f4")
                        if resampler:
                            x = resampler.resample_chunk(x)
                        if len(x):
                            self._ton(np.nan_to_num(x))
                    elif art == b"I":
                        i = json.loads(d)
                        self.name, self.stetig = i["name"], i["stetig"]
                        resampler = None if i["rate"] == RATE else soxr.ResampleStream(i["rate"], RATE, 1, "float32")
                        self.zustand, self.text = "läuft", ""
                        if self.gemeldet:
                            self.melden(f"{nenne(self.rolle)} läuft wieder: {self.name}")
                            self.gemeldet = False
                        t_ok = time.monotonic()
                    elif art == b"E":
                        e = json.loads(d)
                        self.text, wechsel = e["text"], e["code"] == "wechsel"
            except (EOFError, OSError, ValueError):
                pass
            if self.aus:
                break
            p.kill()
            p.wait()
            for s in (p.stdin, p.stdout):
                try:
                    s.close()
                except OSError:
                    pass
            lief = self.zustand == "läuft"
            self.pegel = self.rms = 0
            self.zustand = "getrennt"
            self.text = self.text or "Verbindung verloren"
            if lief and time.monotonic() - t_ok > 10:
                self.fehlversuche = 0
            if not wechsel:
                self.fehlversuche += 1
                if not self.gemeldet:
                    self.melden(f"{nenne(self.rolle)} unterbrochen: {self.text}")
                    self.gemeldet = True
                # Lieber das Standardmikrofon als gar kein Ton
                if self.fehlversuche == 4 and self.rolle == "mikrofon" and self.spec.get("id") and self.spur:
                    self.ersatz = True
                    self.melden("Gewähltes Mikrofon fehlt, Standardmikrofon übernimmt")
                time.sleep(min(0.3 * self.fehlversuche, 2))

    def _ton(self, x):
        a = float(np.abs(x).max())
        r = float(np.sqrt(np.mean(x * x)))
        t = time.monotonic()
        ab = 0.5 ** ((t - self.t_pegel) / 0.15)
        self.t_pegel = t
        self.pegel, self.rms = max(a, self.pegel * ab), max(r, self.rms * ab)
        s = self.spur
        if s:
            try:
                s.rein(x)
            except (OSError, ValueError) as e:
                self.melden(f"Schreibfehler: {e}", True)

    def stand(self):
        alt = 0.5 ** ((time.monotonic() - self.t_pegel) / 0.15)
        return {"name": self.name, "zustand": self.zustand, "text": self.text, "ersatz": self.ersatz,
                "pegel": round(self.pegel * alt, 6), "rms": round(self.rms * alt, 6)}


class Wachhalten:
    """Verhindert Standby während der Aufnahme."""

    def __init__(self):
        self.p = None

    def an(self):
        if MAC:
            self.p = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])

    def takt(self):     # Windows: gilt je Thread, darum aus dem Taktgeber
        if WIN:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x1)

    def ab(self):
        if WIN:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if self.p:
            self.p.terminate()
            self.p = None


def verbinde_skripte(t, u, sek):
    """Hängt Transkript u hinter t. Gleiche Stimmen oder gleiche Namen werden dieselbe Person."""
    sprecher, stimmen, neu = dict(t["sprecher"]), dict(t.get("stimmen", {})), {}
    allgemein = re.compile(r"Person \d+$")
    for k, name in u["sprecher"].items():
        v = u.get("stimmen", {}).get(k)
        ziel = next((a for a, n in t["sprecher"].items() if n.lower() == name.lower() and not allgemein.match(n)), None)
        if ziel is None and v:
            w, a = max(((sum(p * q for p, q in zip(v, x)), a) for a, x in t.get("stimmen", {}).items()), default=(0, None))
            if w >= .5 and a not in neu.values():
                ziel = a
        if ziel is None:
            ziel, i = k, 1
            while ziel in sprecher:
                i += 1
                ziel = f"{k}-{i}"
            sprecher[ziel] = name
            if v:
                stimmen[ziel] = v
        elif allgemein.match(sprecher[ziel]) and not allgemein.match(name):
            sprecher[ziel] = name
        neu[k] = ziel
    n = len(t["sprecher"])
    vergeben = {x for k, x in sprecher.items() if k in t["sprecher"]}
    for k in sprecher:
        if k not in t["sprecher"] and allgemein.match(sprecher[k]) and sprecher[k] in vergeben:
            while f"Person {n}" in sprecher.values():
                n += 1
            sprecher[k] = f"Person {n}"
    l = [{**x, "von": round(x["von"] + sek, 2), "bis": round(x["bis"] + sek, 2), "sprecher": neu[x["sprecher"]], "w": [[round(a + sek, 2), round(b + sek, 2), w] for a, b, w in x["w"]]}
         for x in u["abschnitte"]]
    g = [{**x, "von": round(x["von"] + sek, 2), "bis": round(x["bis"] + sek, 2)} for x in u.get("geraeusche", [])]
    return {**t, "geraeusche": t.get("geraeusche", []) + g, "sprecher": sprecher, "stimmen": stimmen, "abschnitte": t["abschnitte"] + l, **({"bearbeitet": True} if t.get("bearbeitet") or u.get("bearbeitet") else {})}


class Rekorder:
    def __init__(self):
        self.daten = datenordner()
        self.cfg_pfad = os.path.join(self.daten, "einstellungen.json")
        self.cfg = {"ordner": mit_altem_namen(os.path.expanduser("~")), "rechner": uuid.uuid4().hex,
                    "kurse": [], "sparen": True, "groesse": 100, "auto_transkript": True, "frage_loeschen": True, "mitlaufen": False, "anzeige": False, "anzeige_auto": True, "streifen": 45, "zusammenfassung": True, "akzent": "#ff6a1a", "streifenfarbe": "akzent", "breite": 290, "tasten": {}, "hoehen": {}, "aufnahme_bausteine": [], "anzeige_groesse": 0, "spurnamen": {}, "bewegung": True, "auto_update": True, "transkript": {},
                    "mikrofon": {"art": "mikrofon", "id": "", "kanal": 0}}
        self.cfg.update(lies_json(self.cfg_pfad, {}))
        if "live" not in self.cfg:      # frühere Fassungen hatten vier Modi mit eigenen Spuren
            alt, m = self.cfg.pop("systeme", {}), self.cfg.pop("modus", "meeting")
            system = {"system": self.cfg.pop("system", {"art": "ausgabe", "id": ""})}
            self.cfg["live"] = {"mikrofon": m != "online", "systeme": alt.get(m) or alt.get("meeting") or system}
        schreibe_json(self.cfg_pfad, self.cfg)
        os.makedirs(self.cfg["ordner"], exist_ok=True)
        self.l = threading.RLock()
        self.quellen, self.lauf = {}, None
        self.zuletzt = 0.0
        self.hinweise, self.hinweis_nr = [], 0
        self.arbeit = threading.Lock()
        self.schreiber = Schreiber(self)
        self.t_sperre, self.meta_sperre = threading.Lock(), threading.Lock()
        self.eingang = Eingang(self)
        self.termine = Termine(self)
        self.notion = Notion(self)
        self.sparer = Sparer(self)
        self.handy = Handy(self)
        self.aktuell = Aktuell(self)
        threading.Thread(target=self._takt, daemon=True).start()
        threading.Thread(target=self._retten, daemon=True).start()

    def sichern(self):
        schreibe_json(self.cfg_pfad, self.cfg)

    def aktiv(self):
        """Rolle und Quelle aller Spuren der Live-Aufnahme."""
        l = self.cfg["live"]
        sy = l["systeme"]
        return {**({"mikrofon": self.cfg["mikrofon"]} if l["mikrofon"] else {}), **{r: sy[r] for r in ROLLEN if r in sy}}

    # ----- Quellen -----
    def melden(self, text, ernst=False, merken=True):
        self.hinweis_nr += 1
        self.hinweise = (self.hinweise + [{"nr": self.hinweis_nr, "text": text, "ernst": ernst}])[-20:]
        r = self.lauf
        if r and merken:
            r["meta"]["ereignisse"].append({"t": round(r["uhr"].jetzt(), 1), "text": text})
            if ernst and not r.get("ende"):
                r["ende"] = True
                threading.Thread(target=self.stopp, daemon=True).start()

    def _quellen_abgleichen(self, an):
        with self.l:
            soll = self.aktiv() if an else {}
            for r in list(self.quellen):
                if r not in soll or self.quellen[r].spec != soll[r]:
                    spur = self.quellen[r].spur
                    self.quellen.pop(r).stopp()
                    if r in soll:
                        self.quellen[r] = Quelle(r, soll[r], self.melden)
                        self.quellen[r].spur = spur
            for r in soll:
                if r not in self.quellen:
                    self.quellen[r] = Quelle(r, soll[r], self.melden)

    def einstellen(self, d):
        with self.l:
            if d.get("mikrofon_an"):
                self.cfg["live"]["mikrofon"] = True
            if "sparen" in d:
                self.cfg["sparen"] = bool(d["sparen"])
            if "groesse" in d:
                self.cfg["groesse"] = min(200, max(60, int(d["groesse"])))
            if "auto_transkript" in d:
                self.cfg["auto_transkript"] = bool(d["auto_transkript"])
            if "streifen" in d:
                self.cfg["streifen"] = min(100, max(0, int(d["streifen"])))
            if "akzent" in d and re.fullmatch("#[0-9a-fA-F]{6}", str(d["akzent"])):
                self.cfg["akzent"] = d["akzent"].lower()
            if d.get("streifenfarbe") in ("akzent", "grau"):
                self.cfg["streifenfarbe"] = d["streifenfarbe"]
            if "breite" in d:
                self.cfg["breite"] = min(600, max(220, int(d["breite"])))
            if isinstance(d.get("hoehen"), dict):
                self.cfg["hoehen"] = {k: min(400, max(24, int(v))) for k, v in d["hoehen"].items() if k in ("spur", "welle")}
            if isinstance(d.get("tasten"), dict):
                self.cfg["tasten"] = {str(k)[:12]: str(v)[:20] for k, v in d["tasten"].items() if k in ("rueck", "wieder", "weg")}
            if isinstance(d.get("aufnahme_bausteine"), list):
                self.cfg["aufnahme_bausteine"] = [str(x)[:80] for x in d["aufnahme_bausteine"][:200]]
            if "anzeige_groesse" in d:      # 0: so groß wie die Oberfläche
                g = int(d["anzeige_groesse"])
                self.cfg["anzeige_groesse"] = min(200, max(50, g)) if g else 0
            if isinstance(d.get("spurnamen"), dict):
                self.cfg["spurnamen"] = {str(k)[:12]: str(v).strip()[:30] for k, v in d["spurnamen"].items() if str(v).strip()}
            if "bewegung" in d:
                self.cfg["bewegung"] = bool(d["bewegung"])
            if "auto_update" in d:
                self.cfg["auto_update"] = bool(d["auto_update"])
            if "zusammenfassung" in d:
                self.cfg["zusammenfassung"] = bool(d["zusammenfassung"])
            if "anzeige" in d:
                self.cfg["anzeige"] = bool(d["anzeige"])
            if "anzeige_auto" in d:
                self.cfg["anzeige_auto"] = bool(d["anzeige_auto"])
            if "mitlaufen" in d:
                self.cfg["mitlaufen"] = bool(d["mitlaufen"])
            if "frage_loeschen" in d:
                self.cfg["frage_loeschen"] = bool(d["frage_loeschen"])
            if d.get("hinweis_gelesen"):
                self.cfg["hinweis_gelesen"] = True
            if "transkript" in d:
                self.cfg["transkript"] = self.schreiber.wahl(d["transkript"])
            if "mikrofon" in d:
                self.cfg["mikrofon"] = d["mikrofon"]
            sy = self.cfg["live"]["systeme"]
            if "system" in d:       # {"rolle": ..., "quelle": {...}}, ohne Rolle entsteht eine neue Spur
                rolle = d["system"].get("rolle") or next((r for r in ROLLEN if r not in sy and
                                                          not (self.lauf and r in self.lauf["spuren"])), None)
                if not rolle:
                    raise ValueError("Mehr als 4 Systemspuren gehen nicht")
                if rolle not in ROLLEN or (d["system"].get("rolle") and rolle not in sy):
                    raise ValueError("Spur nicht gefunden")
                sy[rolle] = d["system"]["quelle"]
            if "spur_weg" in d:
                if self.lauf:
                    raise ValueError("Während der Aufnahme lassen sich Spuren nicht entfernen")
                if len(self.aktiv()) < 2:
                    raise ValueError("Mindestens eine Spur muss bleiben")
                if d["spur_weg"] == "mikrofon":
                    self.cfg["live"]["mikrofon"] = False
                sy.pop(d["spur_weg"], None)
            if d.get("ordner") and not self.lauf:
                o = os.path.abspath(os.path.expanduser(d["ordner"]))
                os.makedirs(o, exist_ok=True)
                self.cfg["ordner"] = o
            self.sichern()
            if self.quellen or self.lauf:
                self._quellen_abgleichen(True)
                for r in self.quellen:
                    if self.lauf and r not in self.lauf["spuren"]:
                        self._spur_anlegen(self.lauf, r)
                        self._meta_sichern(self.lauf)

    def _takt(self):
        n = 0
        while True:
            time.sleep(0.25)
            n += 1
            try:
                r = self.lauf
                if r:
                    r["uhr"].jetzt()
                    for s in list(r["spuren"].values()):
                        s.takt()
                    r["wach"].takt()
                    while r["uhr"].standby:
                        t, weg = r["uhr"].standby.pop(0)
                        self.melden(f"Rechner war {int(weg)} s im Standby, Aufnahme läuft weiter")
                    if n % 20 == 0:
                        frei = shutil.disk_usage(self.cfg["ordner"]).free
                        if frei < 500e6:
                            self.melden("Speicher voll, Aufnahme gesichert und beendet", True)
                        elif frei < 5e9 and not r.get("knapp"):
                            r["knapp"] = True
                            self.melden(f"Nur noch {frei / 1e9:.1f} GB frei")
                    if n % 40 == 0:
                        self._meta_sichern(r)
                    with self.l:      # Sicherheitsnetz: jede laufende Spur braucht ihre Quelle
                        if self.lauf is r:
                            if any(x not in self.quellen for x in r["spuren"]):
                                self._quellen_abgleichen(True)
                            for x, sp in r["spuren"].items():
                                if x in self.quellen and self.quellen[x].spur is not sp:
                                    self.quellen[x].spur = sp
                elif self.quellen and time.monotonic() - self.zuletzt > 4:
                    with self.l:      # erneut prüfen, die Aufnahme kann inzwischen begonnen haben
                        if not self.lauf and time.monotonic() - self.zuletzt > 4:
                            self._quellen_abgleichen(False)   # Oberfläche zeigt keine Pegel, Mikrofon frei
            except OSError as e:
                self.melden(f"Schreibfehler: {e}", True)
            except Exception as e:
                self.melden(f"Interner Fehler: {type(e).__name__}: {e}")

    def _spur_anlegen(self, r, rolle):
        """Beginnt eine Spur. Kommt sie später dazu, füllt die Spur den Anfang selbst mit Stille."""
        q = self.quellen[rolle]
        r["meta"]["spuren"].append({"rolle": rolle, "art": q.spec["art"], "name": q.name, "datei": rolle + ".wav"})
        q.spur = r["spuren"][rolle] = Spur(os.path.join(r["ordner"], rolle + ".wav"), r["uhr"])

    def _meta_sichern(self, r):
        r["meta"]["dauer"] = round(r["uhr"].jetzt(), 2)
        schreibe_json(os.path.join(r["ordner"], "aufnahme.json"), r["meta"])

    # ----- Aufnahme -----
    def start(self, titel="", kurs=""):
        with self.l:
            if self.lauf:
                return
            if shutil.disk_usage(self.cfg["ordner"]).free < 1e9:
                raise ValueError("Zu wenig Speicher frei (unter 1 GB)")
            jetzt = datetime.datetime.now().astimezone()
            name, ordner = neuer_ordner(self.cfg["ordner"], jetzt, kurs, titel)
            meta = {"id": name, "titel": titel.strip(), "kurs": kurs.strip(), "modus": "live",
                    "start": jetzt.isoformat(timespec="seconds"), "dauer": 0, "status": "aufnahme",
                    "rechner": self.cfg["rechner"], "spuren": [], "ereignisse": []}
            self._quellen_abgleichen(True)
            wach = Wachhalten()
            wach.an()
            r = {"meta": meta, "uhr": Uhr(), "spuren": {}, "ordner": ordner, "wach": wach}
            for rolle in self.aktiv():
                self._spur_anlegen(r, rolle)
            schreibe_json(os.path.join(ordner, "aufnahme.json"), meta)
            self.lauf = r
            if meta["kurs"]:
                self.merke_kurs(meta["kurs"])

    def merke_kurs(self, kurs):
        with self.l:
            self.cfg["kurse"] = [kurs] + [k for k in self.cfg["kurse"] if k != kurs][:59]
            self.sichern()

    def pause(self, an):
        with self.l:
            r = self.lauf
            if not r:
                return
            if an:
                for s in r["spuren"].values():
                    s.spuelen()
                r["uhr"].pause()
            else:
                r["uhr"].weiter()

    def stopp(self):
        with self.l:
            r = self.lauf
            if not r:
                return
            dauer = r["uhr"].jetzt()
            for q in self.quellen.values():
                q.spur = None
            for rolle, s in r["spuren"].items():
                try:
                    s.schluss(dauer)
                except OSError as e:
                    self.melden(f"{nenne(rolle)}: {e}")
                for m in r["meta"]["spuren"]:
                    if m["rolle"] == rolle and rolle in self.quellen:
                        m["name"] = self.quellen[rolle].name or m["name"]
            r["wach"].ab()
            self.lauf = None
            r["meta"]["dauer"] = round(dauer, 2)
            r["meta"]["status"] = "verarbeitung"
            try:
                schreibe_json(os.path.join(r["ordner"], "aufnahme.json"), r["meta"])
            except OSError as e:
                self.melden(str(e))
        threading.Thread(target=self._fertig, args=(r["ordner"],), daemon=True).start()
        return r["meta"]["id"]

    def _fertig(self, ordner, gerettet=False):
        with self.arbeit:
            pfad = os.path.join(ordner, "aufnahme.json")
            m = lies_json(pfad)
            if not m:
                return
            try:
                dauer = 0
                for s in m["spuren"]:
                    basis = os.path.join(ordner, s["rolle"])
                    if os.path.exists(basis + ".wav"):
                        s["dauer"] = round(umwandeln(basis + ".wav", basis + ".flac"), 2)
                    if os.path.exists(basis + ".flac"):
                        s["datei"] = s["rolle"] + ".flac"
                        dauer = max(dauer, s.get("dauer", 0))
                        g = np.fromfile(basis + ".pegel", np.uint8)
                        s["anteil"] = round(float((g > 2).mean()), 3)
                if gerettet:
                    m["ereignisse"].append({"t": dauer, "text": "Nach Absturz wiederhergestellt"})
                m["dauer"], m["status"] = dauer or m["dauer"], "fertig"
                m.pop("fehler", None)
            except Exception as e:
                m["status"], m["fehler"] = "fehler", f"{e}"
            # Titel oder Kurs können sich inzwischen geändert haben
            neu = lies_json(pfad, {})
            for k in ("titel", "kurs"):
                m[k] = neu.get(k, m[k])
            try:
                schreibe_json(pfad, m)
            except OSError as e:
                self.melden(str(e))
        if m["status"] == "fertig" and self.cfg["auto_transkript"] and m["dauer"] > 5:
            self.schreiber.starte(m["id"])

    # ----- Transkript -----
    def transkript(self, id_):
        t = lies_json(os.path.join(self.pfad(id_), "transkript.json"))
        if not t:
            raise ValueError("Noch kein Transkript")
        return t

    def transkript_aendern(self, id_, d):
        with self.t_sperre:
            t = aendere(self.transkript(id_), d)
            t["bearbeitet"] = True
            schreibe_json(os.path.join(self.pfad(id_), "transkript.json"), t)
            return t

    def transkribieren(self, id_, d):
        p = self.pfad(id_)
        if lies_json(os.path.join(p, "aufnahme.json"))["status"] != "fertig":
            raise ValueError("Die Aufnahme ist noch nicht fertig")
        self.einstellen({"transkript": d})
        alt = os.path.join(p, "transkript.json")
        if (lies_json(alt) or {}).get("bearbeitet"):
            shutil.copy2(alt, os.path.join(p, "transkript_alt.json"))
        self.schreiber.starte(id_, d)

    def transkript_text(self, id_):
        t = als_text(lies_json(os.path.join(self.pfad(id_), "aufnahme.json")), self.transkript(id_))
        with open(os.path.join(self.pfad(id_), "transkript.txt"), "w", encoding="utf-8") as f:
            f.write(t)
        return t

    def _retten(self):
        """Abgebrochene Aufnahmen dieses Rechners fertigstellen. Andere Rechner im Sync bleiben unberührt."""
        for o in self._ordner():
            m = lies_json(os.path.join(o, "aufnahme.json"))
            if m and m.get("rechner") == self.cfg["rechner"] and m["status"] != "fertig" \
                    and not (self.lauf and self.lauf["ordner"] == o):
                self._fertig(o, gerettet=m["status"] == "aufnahme")

    # ----- Verwaltung -----
    def _ordner(self):
        try:
            return [e.path for e in os.scandir(self.cfg["ordner"])
                    if e.is_dir() and os.path.exists(os.path.join(e.path, "aufnahme.json"))]
        except OSError:
            return []

    def pfad(self, id_):
        o = os.path.join(self.cfg["ordner"], id_)
        if not id_ or os.path.basename(id_) != id_ or id_ in (".", "..") or \
                not os.path.exists(os.path.join(o, "aufnahme.json")):
            raise ValueError("Aufnahme nicht gefunden")
        return o

    def liste(self):
        l = []
        for o in self._ordner():
            m = lies_json(os.path.join(o, "aufnahme.json"))
            if m:
                m["transkript"] = self.schreiber.stand.get(m["id"]) or \
                    ({"zustand": "fertig"} if os.path.exists(os.path.join(o, "transkript.json")) else None)
                l.append(m)
        for m in l:
            if m and m["status"] != "fertig":
                m["fremd"] = m.get("rechner") != self.cfg["rechner"]
        return sorted((m for m in l if m), key=lambda m: m["start"], reverse=True)

    def aendern(self, id_, d):
        neu = {k: str(d[k]).strip() for k in ("titel", "kurs") if k in d}
        with self.l:
            r = self.lauf
            if r and r["meta"]["id"] == id_:
                r["meta"].update(neu)
                return self._meta_sichern(r)
        p = os.path.join(self.pfad(id_), "aufnahme.json")
        with self.meta_sperre:
            m = lies_json(p)
            m.update(neu)
            schreibe_json(p, m)
        if neu.get("kurs"):
            self.merke_kurs(neu["kurs"])

    def meta(self, id_, **neu):
        """Einzelne Angaben einer fertigen Aufnahme ändern, None entfernt sie."""
        p = os.path.join(self.pfad(id_), "aufnahme.json")
        with self.meta_sperre:
            m = lies_json(p)
            for k, v in neu.items():
                m.pop(k, None) if v is None else m.update({k: v})
            schreibe_json(p, m)
            return m

    def vorschlag(self, id_, v):
        self.meta(id_, vorschlag=v)

    # ----- Zusammenfügen und Teilen -----
    def _baue(self, plan, start, kurs, titel, extra, skript):
        """plan: je Rolle [(Pfad oder None, von, Anzahl)] in 20-ms-Paketen."""
        import opus
        id_, ziel = neuer_ordner(self.cfg["ordner"], start, kurs, titel)
        try:
            for r, teile in plan["spuren"].items():
                dauer = opus.fuege(teile, os.path.join(ziel, r + ".opus"))
                with open(os.path.join(ziel, r + ".pegel"), "wb") as f:
                    for p, von, n in teile:
                        b = b""
                        if p:
                            with open(os.path.splitext(p)[0] + ".pegel", "rb") as q:
                                b = q.read()[von // 5:]
                        f.write((b + bytes(n // 5))[:n // 5])
            if skript:
                schreibe_json(os.path.join(ziel, "transkript.json"), skript)
            schreibe_json(os.path.join(ziel, "aufnahme.json"), {
                "id": id_, "titel": titel, "kurs": kurs, "modus": extra["modus"], "start": start.isoformat(timespec="seconds"), "dauer": round(dauer, 2), "status": "fertig",
                "rechner": self.cfg["rechner"], **extra, "spuren": [{**s, "datei": s["rolle"] + ".opus", "dauer": round(dauer, 2)} for s in plan["meta"]]})
        except BaseException:
            shutil.rmtree(ziel, ignore_errors=True)
            raise
        return id_

    def _bereit(self, id_):
        """Metadaten und Ordner, alle Spuren als Opus."""
        import opus
        o = self.pfad(id_)
        m = lies_json(os.path.join(o, "aufnahme.json"))
        if m["status"] != "fertig":
            raise ValueError("Die Aufnahme ist noch nicht fertig")
        if self.schreiber.stand.get(id_, {}).get("zustand") in ("wartet", "läuft"):
            raise ValueError("Das Transkript läuft gerade noch. Danach geht es.")
        for s in m["spuren"]:
            p = spurdatei(o, s["rolle"])
            if p and p.endswith(".flac"):
                opus.verkleinern(p)
        if not m.get("teile"):
            m["teile"] = [{"t": 0, "start": m["start"], "dauer": m["dauer"], "name": m.get("importiert") or "Aufnahme"}]
        return m, o

    def zusammen(self, a, b):
        import opus
        from send2trash import send2trash
        with self.arbeit:
            x, y = sorted((self._bereit(i) for i in (a, b)), key=lambda q: datetime.datetime.fromisoformat(q[0]["start"]))
            lang = [max(opus.anzahl(p) for p in (spurdatei(o, s["rolle"]) for s in m["spuren"]) if p) for m, o in (x, y)]
            sek = lang[0] * opus.PAKET / RATE
            rollen = [r for r in ("mikrofon",) + ROLLEN if any(s["rolle"] == r for m, _ in (x, y) for s in m["spuren"])]
            plan = {"spuren": {r: [(spurdatei(o, r), 0, n) for (_, o), n in zip((x, y), lang)] for r in rollen},
                    "meta": [next(s for m, _ in (x, y) for s in m["spuren"] if s["rolle"] == r) for r in rollen]}
            schieb = lambda l: [{**e, "t": round(e["t"] + sek, 2)} for e in l]
            t, u = (lies_json(os.path.join(o, "transkript.json")) for _, o in (x, y))
            mx, my = x[0], y[0]
            extra = {"modus": mx["modus"], "importiert": mx.get("importiert"), "quellen": mx.get("quellen", []) + my.get("quellen", []), "teile": mx["teile"] + schieb(my["teile"]),
                     "ereignisse": mx["ereignisse"] + schieb(my["ereignisse"]), "handys": vom_handy(mx) + vom_handy(my)}
            neu = self._baue(plan, datetime.datetime.fromisoformat(mx["start"]), mx["kurs"] or my["kurs"], mx["titel"] or my["titel"], extra, verbinde_skripte(t, u, sek) if t and u else None)
            for _, o in (x, y):
                send2trash(o)
        if not (t and u) and self.cfg["auto_transkript"]:
            self.schreiber.starte(neu)
        return neu

    def trennen(self, id_, teil):
        import opus
        from send2trash import send2trash
        with self.arbeit:
            m, o = self._bereit(id_)
            if not 0 < teil < len(m["teile"]):
                raise ValueError("Hier lässt sich nichts trennen")
            ab = m["teile"][teil]["t"]
            schnitt = round(ab * RATE / opus.PAKET)
            pfade = {s["rolle"]: spurdatei(o, s["rolle"]) for s in m["spuren"]}
            ende = max(opus.anzahl(p) for p in pfade.values() if p)
            t = lies_json(os.path.join(o, "transkript.json"))
            aus = []
            for von, bis, teile in ((0, schnitt, m["teile"][:teil]), (schnitt, ende, m["teile"][teil:])):
                a, e = von * opus.PAKET / RATE, bis * opus.PAKET / RATE
                sk = None
                if t:
                    l = [{**x, "von": round(x["von"] - a, 2), "bis": round(x["bis"] - a, 2), "w": [[round(p - a, 2), round(q - a, 2), w] for p, q, w in x["w"]]}
                         for x in t["abschnitte"] if a <= (x["von"] + x["bis"]) / 2 < e]
                    wer = {x["sprecher"] for x in l}
                    g = [{**x, "von": round(x["von"] - a, 2), "bis": round(x["bis"] - a, 2)} for x in t.get("geraeusche", []) if a <= x["von"] < e]
                    sk = {**t, "abschnitte": l, "geraeusche": g, "sprecher": {k: v for k, v in t["sprecher"].items() if k in wer}, "stimmen": {k: v for k, v in t.get("stimmen", {}).items() if k in wer}}
                extra = {"modus": m["modus"], "importiert": teile[0]["name"], "quellen": m.get("quellen", []), "teile": [{**x, "t": round(x["t"] - a, 2)} for x in teile],
                         "ereignisse": [{**x, "t": round(x["t"] - a, 2)} for x in m["ereignisse"] if a - .3 <= x["t"] < e - .3], "handys": vom_handy(m)}
                aus.append(self._baue({"spuren": {r: [(p, von, bis - von)] for r, p in pfade.items()}, "meta": m["spuren"]},
                                      datetime.datetime.fromisoformat(teile[0]["start"]), m["kurs"], m["titel"] if not von else "", extra, sk))
            send2trash(o)
        return aus

    def loeschen(self, id_):
        if self.lauf and self.lauf["meta"]["id"] == id_:
            raise ValueError("Diese Aufnahme läuft noch")
        from send2trash import send2trash
        self.schreiber.stoppe(id_)
        with self.arbeit:
            send2trash(self.pfad(id_))

    def pegel(self, id_, n=1200):
        aus = {}
        for s in lies_json(os.path.join(self.pfad(id_), "aufnahme.json"))["spuren"]:
            try:
                g = np.fromfile(os.path.join(self.pfad(id_), s["rolle"] + ".pegel"), np.uint8)
            except OSError:
                continue
            if len(g) > n:
                g = np.maximum.reduceat(g, np.linspace(0, len(g), n, endpoint=False).astype(int))
            aus[s["rolle"]] = g.tolist()
        return aus

    def stand(self, pegel):
        if pegel:
            self.zuletzt = time.monotonic()
            if not self.lauf and not self.quellen:
                self._quellen_abgleichen(True)
        r = self.lauf
        s = {"groesse": self.cfg["groesse"], "hinweis_gelesen": bool(self.cfg.get("hinweis_gelesen")), "spuren": self.aktiv(),
             "quellen": {k: q.stand() for k, q in list(self.quellen.items())},
             "hinweise": self.hinweise, "import": self.eingang.stand(), "sparen": self.cfg["sparen"], "frage_loeschen": self.cfg["frage_loeschen"], "mitlaufen": self.cfg["mitlaufen"], "anzeige": self.cfg["anzeige"], "anzeige_auto": self.cfg["anzeige_auto"], "anzeige_sichtbar": getattr(self, "anzeige_sichtbar", True), "streifen": self.cfg["streifen"], "zusammenfassung": self.cfg["zusammenfassung"], "akzent": self.cfg["akzent"], "streifenfarbe": self.cfg["streifenfarbe"], "breite": self.cfg["breite"], "tasten": self.cfg["tasten"], "hoehen": self.cfg["hoehen"], "anzeige_px": getattr(self, "anzeige_px", None), "anzeige_groesse": self.cfg["anzeige_groesse"], "spurnamen": self.cfg["spurnamen"], "bewegung": self.cfg["bewegung"],
             "transkripte": {k: dict(v) for k, v in list(self.schreiber.stand.items())}, "handy": self.handy.laeuft(), "aufnahme": None}
        if r:
            s["aufnahme"] = {"id": r["meta"]["id"], "zeit": r["uhr"].jetzt(), "pause": r["uhr"].pausiert,
                             "titel": r["meta"]["titel"], "kurs": r["meta"]["kurs"]}
        return s
