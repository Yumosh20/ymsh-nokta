"""Importiert fremde Aufnahmen, per Knopf oder aus einem überwachten Ordner (Handy über Syncthing).

Die Originale werden nie verändert oder gelöscht, sonst verschwänden sie über Syncthing auch auf dem Handy.
"""
import datetime as dt, json, os, re, shutil, subprocess, sys, tempfile, threading, time, uuid

HIER = os.path.dirname(os.path.abspath(__file__))
ENDUNGEN = (".m4a", ".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".aac", ".3gp", ".3ga", ".amr", ".mp4", ".webm", ".mka", ".wma", ".aiff", ".aif",
             ".mov", ".mkv", ".m4v", ".avi", ".ts", ".m2ts", ".flv", ".wmv", ".mpg", ".mpeg")
TON = tuple(e for e in ENDUNGEN if e not in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".ts", ".m2ts", ".flv", ".wmv", ".mpg", ".mpeg"))
# In fremden Ordnern (z. B. Blip) liegen auch Videos, Musik und Projekte: dort nur, was Sprachrekorder schreiben
SPRACHE = (".m4a", ".3ga", ".3gp", ".amr", ".aac", ".ogg", ".oga", ".opus")
ALLGEMEIN = re.compile(r"^(stimme|sprache|sprachaufnahme|aufnahme|aufzeichnung|voice|recording|record|audio|rec|memo|neue aufnahme|ses|kayıt)?[\s_\-.()\d]*$", re.I)


def beginn(pfad, dauer, erstellt):
    """Wann die Aufnahme begann: Dateiname, sonst Angabe in der Datei, sonst Änderungszeit minus Dauer."""
    name = os.path.basename(pfad)
    for muster, jahr in ((r"(?<!\d)(20\d\d)[-_.]?(\d\d)[-_.]?(\d\d)[ T_-]+(\d\d)[-_.:h]?(\d\d)(?:[-_.:]?(\d\d))?(?!\d)", 0),
                         (r"(?<!\d)(\d\d)(\d\d)(\d\d)[_ -](\d\d)(\d\d)(\d\d)(?!\d)", 2000)):
        m = re.search(muster, name)
        if m:
            try:
                j, mo, t, h, mi, s = (int(x or 0) for x in m.groups())
                return dt.datetime(j + jahr, mo, t, h, mi, s).astimezone()
            except ValueError:
                pass
    ende = dt.datetime.fromtimestamp(os.path.getmtime(pfad)).astimezone()
    lang = dt.timedelta(seconds=dauer)
    try:
        e = dt.datetime.fromisoformat(erstellt.replace("Z", "+00:00")).astimezone()
        # Manche Programme schreiben Ortszeit und nennen es Weltzeit: dann liegt das Ende um ganze Stunden daneben
        h = round((ende - lang - e).total_seconds() / 3600)
        if h and abs(h) <= 3 and abs(ende - lang - e - dt.timedelta(hours=h)) < dt.timedelta(seconds=90):
            return e + dt.timedelta(hours=h)
        if e.year >= 2005 and e <= ende + dt.timedelta(minutes=2):
            # Manche Rekorder schreiben hier das Ende statt den Anfang hinein
            return e - lang if dauer > 240 and abs(e - ende) < dt.timedelta(minutes=2) else e
    except (AttributeError, ValueError, TypeError, OSError, OverflowError):      # Windows wirft bei Jahren vor 1970 OSError
        pass
    return ende - lang


def titel(pfad):
    n = os.path.splitext(os.path.basename(pfad))[0].strip()
    n = re.sub(r"[ _-]*(20\d\d[-_.]?\d\d[-_.]?\d\d|(?<!\d)\d{6})[ T_-]+\d\d[-_.:h]?\d\d([-_.:]?\d\d)?(?!\d)", "", n).strip(" _-")
    return "" if ALLGEMEIN.match(n) else n[:160]


def kennung(pfad):
    s = os.stat(pfad)
    return f"{os.path.basename(pfad)}|{s.st_size}|{int(s.st_mtime)}"


class Eingang:
    def __init__(self, rek):
        self.rek = rek
        self.l = threading.Condition()
        self.warten, self.jetzt, self.p, self.teiltext = [], None, None, ""
        self.infos = {}       # Angaben vom Handy, nach Dateipfad
        self.merk = os.path.join(rek.daten, "importiert.json")
        try:
            with open(self.merk, encoding="utf-8") as f:
                self.bekannt = set(json.load(f))
        except (OSError, ValueError):
            self.bekannt = set()
        shutil.rmtree(os.path.join(rek.daten, "import"), ignore_errors=True)
        threading.Thread(target=self._arbeit, daemon=True).start()
        threading.Thread(target=self._wache, daemon=True).start()

    # ----- Einstellungen -----
    def cfg(self):
        c = self.rek.cfg.get("eingang") or {}
        # Nur ein Rechner soll den geteilten Ordner einlesen, sonst entsteht alles doppelt
        return {"an": c.get("an", sys.platform != "darwin"), "ordner": c.get("ordner") or os.path.join(self.rek.cfg["ordner"], "Import"),
                "blip": next((p for p in [os.path.join(os.path.expanduser("~"), "Downloads", "Blip")] if os.path.isdir(p)), None)}

    def setze(self, an=None, ordner=None):
        c = self.cfg()
        neu = {k: c[k] for k in ("an", "ordner")}
        if ordner:
            neu["ordner"] = os.path.abspath(os.path.expanduser(ordner))
            if neu["ordner"] == os.path.abspath(self.rek.cfg["ordner"]):
                raise ValueError("Das ist der Aufnahmeordner. Bitte einen eigenen Ordner wählen.")
        if an is not None:
            neu["an"] = bool(an)
        os.makedirs(neu["ordner"], exist_ok=True)
        if neu["ordner"] != c["ordner"]:
            self._merke(kennung(p) for p in self._dateien(neu["ordner"]))   # alte Dateien nicht ungefragt einlesen
        self.rek.cfg["eingang"] = neu
        self.rek.sichern()

    def _merke(self, k):
        from rekorder import schreibe_json
        with self.l:
            self.bekannt.update(k)
            schreibe_json(self.merk, sorted(self.bekannt))

    # ----- Ordner -----
    def _dateien(self, ordner):
        aus, arten = [], TON if os.path.basename(ordner) == "Import" else SPRACHE
        for w, d, fs in os.walk(ordner):
            d[:] = [x for x in d if not x.startswith((".", "~"))]
            aus += [os.path.join(w, f) for f in fs if f.lower().endswith(arten) and not f.startswith((".", "~"))]
        return aus

    def _wache(self):
        vorher = {}
        while True:
            time.sleep(float(os.environ.get("MITSCHRIFT_EINGANG_TAKT", 10)))
            c = self.cfg()
            if not c["an"]:
                continue
            try:
                os.makedirs(c["ordner"], exist_ok=True)
                jetzt = {}
                for p in self._dateien(c["ordner"]):
                    try:
                        jetzt[p] = kennung(p)
                    except OSError:
                        continue
                    # erst wenn sich die Datei zwischen zwei Blicken nicht mehr ändert
                    if jetzt[p] == vorher.get(p) and jetzt[p] not in self.bekannt and os.path.getsize(p):
                        self.hinein([p])
                vorher = jetzt
            except OSError:
                pass

    def hinein(self, pfade, info=None):
        n = 0
        for p in pfade:
            if not os.path.isfile(p):
                raise ValueError("Datei nicht gefunden")
            with self.l:
                if p != self.jetzt and p not in self.warten:
                    if info:
                        self.infos[p] = info
                    self.warten.append(p)
                    n += 1
                    self.l.notify()
        return n

    def termin(self, info):
        """Mehrere Dateien, die zusammen einen Termin ergeben."""
        k = "termin:" + uuid.uuid4().hex
        with self.l:
            self.infos[k] = info
            self.warten.append(k)
            self.l.notify()

    def stand(self):
        with self.l:
            return {"datei": self.teiltext or (self.infos.get(self.jetzt) or {}).get("name") or os.path.basename(self.jetzt), "p": self.anteil, "warten": len(self.warten)} if self.jetzt else None

    # ----- Einlesen -----
    def _arbeit(self):
        while True:
            with self.l:
                while not self.warten or self.rek.lauf:
                    self.l.wait(1)
                self.jetzt, self.anteil = self.warten.pop(0), 0
            p, self.teiltext = self.jetzt, ""
            if p.startswith("termin:"):
                i = self.infos.pop(p)
                try:
                    self._aufnahme(i["teile"], i)
                except Exception as e:
                    self.rek.melden(f"Termin {i['name']} ließ sich nicht einlesen: {e}")
                with self.l:
                    self.jetzt, self.teiltext = None, ""
                continue
            try:
                k = kennung(p)
                try:
                    self._eins(p, self.infos.get(p))
                finally:
                    if p not in self.infos:
                        self._merke([k])      # auch bei Fehlern, sonst käme die Meldung alle 10 s
                if self.infos.pop(p, None):   # vom Handy: liegt jetzt als Aufnahme vor
                    for x in (p, p + ".info"):
                        os.remove(x)
            except Exception as e:
                i = self.infos.pop(p, None)      # Handydatei bleibt liegen, der nächste Start versucht es noch einmal
                self.rek.melden(f"Import von {(i or {}).get('name') or os.path.basename(p)} fehlgeschlagen: {e}")
            with self.l:
                self.jetzt = None

    def _eins(self, pfad, info=None):
        if info and any(m.get("handy") == info["id"] for m in self.rek.liste()):
            return      # war vor einem Absturz schon eingelesen
        i = {"name": os.path.basename(pfad)}
        if info:
            i = {"name": info["name"] or "Handyaufnahme", "titel": info["titel"] or titel(info["name"]), "kurs": info["kurs"], "start": info["start"],
                 "ereignisse": info.get("ereignisse", []), "geraet": info["geraet"], "extra": {"handy": info["id"], "von": info["geraet"]}}
        self._aufnahme([{"pfad": pfad}], i)

    def _hole(self, pfad, ziel, von, bis):
        """Ton einer Datei herausholen. von, bis: Anteil am Fortschritt."""
        os.makedirs(ziel)
        with open(os.path.join(ziel, "auftrag.json"), "w", encoding="utf-8") as f:
            json.dump({"quelle": pfad, "ziel": ziel}, f, ensure_ascii=False)
        k = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        with open(os.path.join(self.rek.daten, "import.log"), "ab") as log:
            if log.tell() > 2_000_000:
                log.truncate(0)
            self.p = subprocess.Popen([sys.executable, os.path.join(HIER, "importieren.py"), f.name],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, **k)
        e = {}
        for z in self.p.stdout:
            e.update(json.loads(z))
            self.anteil = von + (bis - von) * e.get("p", 0)
        self.p.wait()
        if "fertig" not in e:
            raise ValueError(e.get("fehler") or "Die Datei lässt sich nicht lesen")
        return e

    def _aufnahme(self, teile, info):
        """Macht aus einer oder mehreren Dateien eine Aufnahme. Die Originale werden nur gelesen."""
        import opus
        from rekorder import ROLLEN, neuer_ordner, schreibe_json
        tmp = os.path.join(self.rek.daten, "import")
        os.makedirs(tmp, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=tmp)
        try:
            gelesen = []
            for n, t in enumerate(teile):
                if len(teile) > 1:
                    self.teiltext = f"{info['name']} (Teil {n + 1} von {len(teile)})"
                e = self._hole(t["pfad"], os.path.join(tmp, str(n)), n / len(teile) * .95, (n + 1) / len(teile) * .95)
                e["ordner"] = os.path.join(tmp, str(n))
                e["start"] = dt.datetime.fromisoformat(t["start"]).astimezone() if t.get("start") else beginn(t["pfad"], e["fertig"], e.get("erstellt"))
                gelesen.append(e)
            # Dieselbe Tonspur bekommt in jedem Teil dieselbe Rolle
            nummern = {}
            getrennt = sorted({s["nr"] for e in gelesen if len(e["spuren"]) > 1 for s in e["spuren"] if not s["mik"]})
            for e in gelesen:      # Teil mit nur einer, gemischten Spur: gehört zur Hauptspur der anderen Teile
                if getrennt and len(e["spuren"]) == 1 and not e["spuren"][0]["mik"] and e["spuren"][0]["nr"] not in getrennt:
                    e["spuren"][0]["nr"] = getrennt[0]
            for e in gelesen:
                for s in e["spuren"]:
                    alt = nummern.get(s["nr"], {"mik": False, "name": ""})
                    nummern[s["nr"]] = {"mik": alt["mik"] or s["mik"], "name": alt["name"] or s["name"]}
            mik = next((k for k in sorted(nummern) if nummern[k]["mik"]), None)
            reihe = ([mik] if mik is not None else []) + [k for k in sorted(nummern) if k != mik]
            rollen = dict(zip(reihe, (("mikrofon",) + ROLLEN) if mik is not None or len(reihe) != 1 else ("mikrofon",)))
            fertig = os.path.join(tmp, "fertig")
            os.makedirs(fertig)
            plan, t0, grenzen, ereignisse = {r: [] for r in rollen.values()}, 0, [], list(info.get("ereignisse", []))
            for n, e in enumerate(gelesen):
                da = {rollen[s["nr"]]: os.path.join(e["ordner"], s["datei"]) for s in e["spuren"] if s["nr"] in rollen}
                lang = max(opus.anzahl(p) for p in da.values())
                for r in plan:
                    plan[r].append((da.get(r), 0, lang))
                name = os.path.basename(teile[n]["pfad"]) if "geraet" not in info else info["name"]
                t = t0 * opus.PAKET / opus.RATE
                grenzen.append({"t": round(t, 2), "start": e["start"].isoformat(timespec="seconds"), "dauer": round(lang * opus.PAKET / opus.RATE, 2), "name": name})
                if len(teile) > 1:
                    ereignisse.append({"t": round(t, 1), "text": f"Teil {n + 1}, {e['start']:%H:%M} Uhr: {name}"})
                if e.get("kaputt"):
                    ereignisse.append({"t": round(t, 1), "text": f"{e['kaputt']} beschädigte Stellen in der Datei übersprungen"})
                t0 += lang
            spuren = []
            for k, r in rollen.items():
                ziel = os.path.join(fertig, r + ".opus")
                if len(gelesen) == 1:
                    os.replace(plan[r][0][0], ziel)
                else:
                    opus.fuege(plan[r], ziel)
                with open(os.path.join(fertig, r + ".pegel"), "wb") as f:      # 10 Werte je Sekunde, ein Paket sind 20 ms
                    for p, _, lang in plan[r]:
                        b = open(os.path.splitext(p)[0] + ".pegel", "rb").read() if p else b""
                        f.write((b + bytes(lang // 5 + 1))[:lang // 5 if len(gelesen) > 1 else len(b)])
                n = nummern[k]
                einzeln = len(rollen) == 1
                spuren.append({"rolle": r, "art": "mikrofon" if n["mik"] or (einzeln and "geraet" in info) else "datei", "datei": r + ".opus", "dauer": round(t0 * opus.PAKET / opus.RATE, 2),
                               "name": n["name"] or info.get("geraet") or info["name"], "titel": "Mikrofon" if n["mik"] or "geraet" in info else "Ton" if einzeln else f"Tonspur {k + 1}"})
            dauer = round(t0 * opus.PAKET / opus.RATE, 2)
            start = gelesen[0]["start"]
            if info.get("start"):
                try:
                    start = dt.datetime.fromisoformat(info["start"]).astimezone()
                except ValueError:
                    pass
            if "titel" not in info:
                info["titel"] = titel(teile[0]["pfad"])
            quellen = [kennung(t["pfad"]) for t in teile]
            id_, ziel = neuer_ordner(self.rek.cfg["ordner"], start, info.get("kurs", ""), info["titel"])
            for f in os.listdir(fertig):
                shutil.move(os.path.join(fertig, f), os.path.join(ziel, f))
            schreibe_json(os.path.join(ziel, "aufnahme.json"), {
                "id": id_, "titel": info["titel"], "kurs": info.get("kurs", ""), **info.get("extra", {}), "modus": "import", "start": start.isoformat(timespec="seconds"), "dauer": dauer,
                "status": "fertig", "rechner": self.rek.cfg["rechner"], "importiert": info["name"], "quellen": quellen, "teile": grenzen,
                "ereignisse": ereignisse, "spuren": spuren})
            if self.rek.cfg["auto_transkript"] and dauer > 5:
                self.rek.schreiber.starte(id_)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
