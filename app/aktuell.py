"""Sucht neue Fassungen in den öffentlichen Veröffentlichungen auf GitHub und spielt sie still ein, wenn nichts läuft.

Ohne Schlüssel und ohne die GitHub-Schnittstelle (die zählt anonyme Anfragen): Geladen wird nur version.json der
neuesten Veröffentlichung, darin stehen Fassung, Größen und Prüfsummen. Die bisherige Fassung wird vor jedem Wechsel
unter „alt“ neben dem Programm aufgehoben, von dort geht es auch zurück. Startet die neue Fassung nicht, holt der
Installer die alte selbst zurück; diese Fassung wird dann nicht noch einmal von allein eingespielt.
"""
import hashlib, json, os, re, shutil, ssl, subprocess, sys, threading, time, urllib.error, urllib.request, zipfile

from version import VERSION

BASIS, REPO = os.environ.get("NOKTA_GITHUB", "https://github.com"), "Yumosh20/ymsh-nokta"
WIN = sys.platform == "win32"
PAKET = "yumosh-Nokta-Windows.zip" if WIN else "yumosh-Nokta-Mac.zip"
APK = "yumosh-Nokta.apk"
SEITEN = (f"https://github.com/{REPO}/releases",)
HIER = os.path.dirname(os.path.abspath(__file__))


def zahl(v):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


class NurSicher(urllib.request.HTTPRedirectHandler):
    """GitHub leitet Downloads auf einen anderen Rechner um, das muss verschlüsselt bleiben."""
    def redirect_request(self, req, *a):
        neu = super().redirect_request(req, *a)
        if neu and BASIS.startswith("https") and not neu.full_url.startswith("https://"):
            raise urllib.error.URLError("unsichere Umleitung")
        return neu


def version_in(ordner):
    try:
        with open(os.path.join(ordner, "app", "version.py"), encoding="utf-8") as f:
            return re.search(r'VERSION = "([0-9.]+)"', f.read())[1]
    except (OSError, TypeError):
        return None


class Aktuell:
    def __init__(self, rek):
        self.rek, self.l = rek, threading.RLock()
        self.ordner = os.path.join(rek.daten, "update")
        self.alt = os.path.join(os.path.dirname(HIER), "alt")      # frühere Fassungen, für den Rückweg
        self.neu, self.fehler, self.lauf, self.geprueft = None, "", None, 0
        self.laedt = threading.Lock()
        self.vorne = lambda: False      # setzt main.py: ist das Fenster gerade das aktive?
        self._nachher()
        if not os.environ.get("NOKTA_OHNE_UPDATE"):
            threading.Thread(target=self._immer, daemon=True).start()

    # ----- GitHub -----
    def _oeffne(self, adresse, frist=30):
        ctx = None
        if BASIS.startswith("https"):
            import certifi
            ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
        oeffner = urllib.request.build_opener(NurSicher, *([urllib.request.HTTPSHandler(context=ctx)] if ctx else []))
        try:
            return oeffner.open(urllib.request.Request(adresse, headers={"User-Agent": "yumosh-Nokta/" + VERSION}), timeout=frist)
        except urllib.error.HTTPError as e:
            raise ValueError("Noch keine Veröffentlichung gefunden" if e.code == 404 else f"GitHub meldet Fehler {e.code}")
        except (OSError, urllib.error.URLError):
            raise ValueError("GitHub ist gerade nicht erreichbar")

    def suche(self):
        """Neueste Veröffentlichung, sonst None."""
        with self.l:
            try:
                with self._oeffne(f"{BASIS}/{REPO}/releases/latest/download/version.json") as a:
                    r = json.loads(a.read(1 << 20))
                v = r["version"]
                if not zahl(v)[0]:
                    raise KeyError("version")
                self.neu = {"version": v, "text": str(r.get("text") or "").strip()[:4000],
                            "dateien": {n: {"adresse": f"{BASIS}/{REPO}/releases/download/v{v}/{n}", "groesse": int(d["groesse"]), "sha256": str(d["sha256"])}
                                        for n, d in r["dateien"].items()}}
                self.fehler, self.geprueft = "", time.time()
            except ValueError as e:
                self.fehler = str(e)
            except (KeyError, TypeError, AttributeError):
                self.fehler = "GitHub hat unerwartet geantwortet"
        return self.stand()

    def _immer(self):
        time.sleep(float(os.environ.get("NOKTA_UPDATE_WARTEN", 20)))
        gesucht = 0
        while True:
            if time.time() - gesucht >= 6 * 3600:
                gesucht = time.time()
                vorher = self.neu and self.neu["version"]
                s = self.suche()
                if s["neu"] and s["neu"]["version"] != vorher and not s["auto"]:
                    self.rek.melden(f"Update verfügbar: ymshNokta {s['neu']['version']}. Unten links kannst du es installieren.", merken=False)
            try:
                self.still()
            except (ValueError, OSError):
                pass      # gerade beschäftigt: später noch einmal
            time.sleep(float(os.environ.get("NOKTA_UPDATE_TAKT", 120)))

    def still(self):
        """Von allein einspielen: nur wenn gewünscht, wirklich nichts läuft und das Fenster nicht gerade benutzt wird."""
        with self.l:
            s = self.stand()
            if not s["auto"] or not s["neu"] or self.lauf or s["neu"]["version"] in self._gesperrt():
                return
            if self.vorne():
                return
            self._frei()
            self._beginne(True)

    def _verwaltung_merken(self):
        """Hat yumosh Studio Nokta installiert, steht dort die Fassung. Nachtragen, damit nie eine ältere darübergelegt wird."""
        if not os.path.isdir(os.path.join(os.path.dirname(HIER), "studio")):
            return
        basis = os.environ.get("APPDATA") if WIN else os.path.expanduser("~/Library/Application Support")
        p = os.path.join(basis or "", "yumosh Studio", "module", "installiert.json")
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            d["nokta"]["version"] = VERSION
            with open(p + ".teil", "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(p + ".teil", p)
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _gesperrt(self):
        g = self.rek.cfg.get("update_gesperrt")
        return g if isinstance(g, list) else []

    def _sperre(self, v):
        """Diese Fassung nicht mehr von allein einspielen. Alle bisherigen bleiben gesperrt."""
        self.rek.cfg["update_gesperrt"] = sorted({*self._gesperrt(), v})

    def stand(self):
        n = self.neu
        da = n and zahl(n["version"]) > zahl(VERSION) and PAKET in n["dateien"]
        return {"version": VERSION, "vorher": self.vorher()[0], "auto": bool(self.rek.cfg.get("auto_update", True)), "zuletzt": self.rek.cfg.get("zuletzt_update"),
                "gesperrt": self._gesperrt(), "fehler": self.fehler, "geprueft": self.geprueft, "lauf": self.lauf,
                "neu": {"version": n["version"], "text": n["text"], "groesse": n["dateien"][PAKET]["groesse"]} if da else None}

    # ----- Laden und prüfen -----
    def lade(self, name):
        """Lädt eine Datei der Veröffentlichung. Gibt es keine Prüfsumme oder passt sie nicht, bleibt nichts liegen."""
        with self.laedt:
            d, ziel = self.neu["dateien"][name], os.path.join(self.ordner, self.neu["version"], name)
            if not re.fullmatch(r"[0-9a-f]{64}", d["sha256"]):
                raise ValueError("Zu diesem Update fehlt die Prüfsumme")
            if os.path.exists(ziel) and summe(ziel) == d["sha256"]:
                return ziel
            shutil.rmtree(self.ordner, ignore_errors=True)
            os.makedirs(os.path.dirname(ziel), exist_ok=True)
            h, n = hashlib.sha256(), 0
            try:
                with self._oeffne(d["adresse"], 60) as a, open(ziel + ".teil", "wb") as f:
                    while b := a.read(1 << 18):
                        n += len(b)
                        if n > d["groesse"]:
                            raise ValueError("Der Download ist beschädigt")
                        f.write(b)
                        h.update(b)
                        if self.lauf and name == PAKET:
                            self.lauf = {"p": n / max(1, d["groesse"]), "text": "Lädt das Update"}
                if h.hexdigest() != d["sha256"]:
                    raise ValueError("Der Download ist beschädigt")
                os.replace(ziel + ".teil", ziel)
            except OSError as e:
                raise ValueError(f"Der Download ist abgebrochen: {e}")
            finally:
                if os.path.exists(ziel + ".teil"):
                    os.remove(ziel + ".teil")
            return ziel

    def _frei(self):
        if self.rek.lauf:
            raise ValueError("Während einer Aufnahme geht kein Update")
        if self.rek.schreiber.aktiv or self.rek.eingang.jetzt or self.rek.handy.laeuft() or self.rek.arbeit.locked() or self.rek.termine.stand().get("arbeitet"):
            raise ValueError("Gerade wird noch transkribiert oder eingelesen. Danach geht das Update.")

    def _beginne(self, leise):
        self.lauf = {"p": 0, "text": "Lädt das Update"}
        threading.Thread(target=self._installiere, args=(leise,), daemon=True).start()

    def installiere(self):
        with self.l:
            if not self.stand()["neu"]:
                raise ValueError("Es gibt nichts Neueres")
            if self.lauf:
                return
            self._frei()
            self._beginne(False)

    def _installiere(self, leise):
        try:
            p = self.lade(PAKET)
            aus = os.path.join(os.path.dirname(p), "aus")
            shutil.rmtree(aus, ignore_errors=True)
            with zipfile.ZipFile(p) as z:
                for i in z.infolist():
                    if i.filename.startswith(("/", "\\")) or ".." in i.filename.split("/") or ":" in i.filename:
                        raise ValueError("Das Update enthält ungültige Dateinamen")
                    q = z.extract(i, aus)
                    if (i.external_attr >> 16) & 0o100 and not WIN:
                        os.chmod(q, 0o755)
            o = os.path.join(aus, os.listdir(aus)[0])
            self._frei()
            if leise and self.vorne():
                self.lauf = None      # inzwischen benutzt: später, das Paket liegt schon bereit
                return
            self._aufheben(o)
            self._starte_installer(o, self.neu["version"], leise)
        except (ValueError, OSError, zipfile.BadZipFile) as e:
            self.lauf = None
            self.rek.melden(f"Update nicht installiert: {e}", merken=False)

    def _starte_installer(self, o, ziel, leise):
        self.rek.cfg["update_ziel"] = ziel
        self.rek.sichern()
        with open(os.path.join(self.rek.daten, "update.log"), "wb") as log:
            if WIN:
                subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(o, "dateien", "installieren.ps1"), "-Update", *(["-Leise"] if leise else [])],
                                 cwd=o, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=0x08000000 | 0x200)
            else:
                subprocess.Popen(["/bin/bash", os.path.join(o, "Installieren.command"), "update", *(["leise"] if leise else [])], cwd=o, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        self.lauf = {"p": 1, "text": "ymshNokta startet gleich neu"}
        time.sleep(1.5)
        for q in list(self.rek.quellen.values()):
            q.stopp()
        os._exit(0)

    # ----- Rückweg -----
    def _aufheben(self, o):
        """Die laufende Fassung als vollständiges Paket unter alt/<Version> ablegen. o ist ein Paket, von dem der Installer stammt."""
        ziel = os.path.join(self.alt, VERSION)
        if os.path.exists(ziel):
            os.replace(ziel, f"{ziel}.{time.strftime('%Y%m%d-%H%M%S')}")
        weg = shutil.ignore_patterns("__pycache__")
        shutil.copytree(HIER, os.path.join(ziel, "app"), ignore=weg)
        shutil.copytree(os.path.join(o, "dateien"), os.path.join(ziel, "dateien"))
        if not WIN:
            shutil.copy2(os.path.join(o, "Installieren.command"), ziel)
        for n in ("uv.exe", "pakete-windows.txt") if WIN else ("uv", "pakete-mac.txt"):     # Pakete passend zur alten Fassung
            q = os.path.join(os.path.dirname(HIER), n)
            if os.path.exists(q):
                shutil.copy2(q, os.path.join(ziel, "dateien", n))

    def vorher(self):
        """(Version, Ordner) der zuletzt aufgehobenen anderen Fassung."""
        try:
            l = [os.path.join(self.alt, n) for n in os.listdir(self.alt)]
        except OSError:
            return None, None
        for o in sorted(l, key=os.path.getmtime, reverse=True):
            v = version_in(o)
            if v and v != VERSION:
                return v, o
        return None, None

    def zurueck(self):
        with self.l:
            v, o = self.vorher()
            if not v:
                raise ValueError("Es gibt keine frühere Fassung")
            if self.lauf:
                return
            self._frei()
            self._sperre(VERSION)      # sonst käme die verlassene Fassung gleich von allein wieder
            self.lauf = {"p": 0, "text": f"Zurück auf {v}"}

        def los():
            try:
                time.sleep(.5)
                self._aufheben(o)
                self._starte_installer(o, v, False)
            except OSError as e:
                self.lauf = None
                self.rek.melden(f"Zurückwechseln ging nicht: {e}", merken=False)
        threading.Thread(target=los, daemon=True).start()

    def _nachher(self):
        """Nach dem Neustart sagen, wie es ausging, und aufräumen."""
        alt, ziel = self.rek.cfg.get("version"), self.rek.cfg.pop("update_ziel", None)
        p = os.path.join(self.rek.daten, "update.log")
        if ziel and ziel != VERSION:
            self._sperre(ziel)
            self.rek.sichern()
        if alt and alt != VERSION:
            self.rek.cfg["zuletzt_update"] = {"von": alt, "auf": VERSION, "wann": time.time()}
        self._verwaltung_merken()
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                t = f.read()
            if alt != VERSION:
                self.rek.melden(f"ymshNokta ist jetzt auf Version {VERSION}", merken=False)
            else:
                z = [x for x in t.splitlines() if x.strip()]
                self.rek.melden(f"Das Update hat nicht geklappt, die bisherige Fassung läuft weiter. {z[-1][:200] if z else ''}", merken=False)
            threading.Thread(target=self._raeume, args=(p,), daemon=True).start()
        if alt != VERSION:
            self.rek.cfg["version"] = VERSION
            self.rek.sichern()

    def _raeume(self, p):
        for _ in range(60):      # Windows gibt die Dateien erst frei, wenn der Installer zu Ende ist
            try:
                os.replace(p, p + ".alt")
                break
            except OSError:
                time.sleep(1)
        shutil.rmtree(self.ordner, ignore_errors=True)

    # ----- Handy-App -----
    def handy(self, version):
        """Das Handy fragt über die gekoppelte Verbindung. Geladen wird erst, wenn dort wirklich etwas Neues wäre."""
        if time.time() - self.geprueft > 60:      # sonst wüsste der Rechner bis zu 6 Stunden nichts von einer neuen Fassung
            self.suche()
        n = self.neu
        if not n or APK not in n["dateien"] or zahl(n["version"]) <= zahl(version):
            return {}
        d = n["dateien"][APK]
        return {"version": n["version"], "groesse": d["groesse"], "sha256": d["sha256"]}

    def handy_stueck(self, ab, n=1 << 20):
        with open(self.lade(APK), "rb") as f:
            f.seek(ab)
            return f.read(n)


def summe(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()
