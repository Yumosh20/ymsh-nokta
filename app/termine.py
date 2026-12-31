"""Vorhandene Aufnahmen: Dateien nach Datum und Uhrzeit zu Terminen ordnen, unklare Stellen über Stimmen und Themen prüfen."""
import collections, datetime as dt, json, os, re, subprocess, sys, tempfile, threading, uuid

from eingang import ENDUNGEN, beginn, kennung, titel

HIER = os.path.dirname(os.path.abspath(__file__))
KEIN_FENSTER = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
SICHER, OFFEN = 5 * 60, 45 * 60       # kürzere Pausen gehören zusammen, längere vermutlich nicht
LANGER_TERMIN = 4 * 3600
GLEICH, FREMD = .5, .35               # Ähnlichkeit der Stimmen


def minuten(s):
    m = round(s / 60)
    return f"{m} min" if m < 90 else f"{m // 60} h {m % 60} min" if m % 60 else f"{m // 60} h"


def grenze(vor, nach, seit):
    """Was zwischen zwei aufeinanderfolgenden Dateien liegt. seit: Beginn des laufenden Termins."""
    ende = vor["start"] + dt.timedelta(seconds=vor["dauer"])
    p = (nach["start"] - ende).total_seconds()
    g = {"pause": p, "unklar": False, "gleich": None}
    if vor["start"].date() != nach["start"].date() and p > 3600:
        return {**g, "zusammen": False, "text": "Anderer Tag"}
    if p < -120:
        return {**g, "zusammen": False, "text": "Überschneiden sich zeitlich"}
    lang = (ende - seit).total_seconds()
    text = "Direkt danach" if p < 60 else f"{minuten(p)} Pause"
    if p <= SICHER:
        return {**g, "zusammen": True, "text": text}
    # Nach rund 80 Minuten kann nach einer kurzen Pause auch schon die nächste Vorlesung kommen
    zusammen = p <= OFFEN and (lang < 80 * 60 or p <= 12 * 60) and lang < LANGER_TERMIN
    return {**g, "zusammen": zusammen, "unklar": True, "text": text}


def ordne(dateien):
    """Setzt an jede Datei ihre Grenze zur vorigen. Von Hand gesetzte Grenzen bleiben."""
    seit = None
    for i, d in enumerate(dateien):
        if not i:
            d["grenze"] = None
            seit = d["start"]
            continue
        alt = d.get("grenze") or {}
        g = grenze(dateien[i - 1], d, seit)
        if alt.get("nachbar") == dateien[i - 1]["id"]:
            g["gleich"], g["geprueft"] = alt.get("gleich"), alt.get("geprueft")
            if g["unklar"] and g["gleich"] is not None:
                if g["gleich"] >= GLEICH:
                    g["zusammen"], g["text"] = g["pause"] < 3 * 3600, g["text"] + ", gleiche Stimme"
                elif g["gleich"] < FREMD:
                    g["zusammen"], g["text"] = False, g["text"] + ", andere Stimme"
                else:
                    g["text"] += ", Stimme nicht eindeutig"
            if alt.get("hand") is not None:
                g["zusammen"] = g["hand"] = alt["hand"]
        g["nachbar"] = dateien[i - 1]["id"]
        d["grenze"] = g
        if not g["zusammen"]:
            seit = d["start"]


ALLERWELT = set("""vorlesung seminar beispiel beispiele frage fragen moment leute anfang bereich punkt punkte sache sachen thema themen
minute minuten stunde stunden woche wochen studierende studierenden sitzung person personen menschen möglichkeit richtung grunde
prinzip antwort problem probleme unterschied ergebnis zusammenhang danke hallo genau vielleicht eigentlich natürlich nächste letzte
schluss stelle seite seiten folie folien pause klausur referat gruppe gruppen aufgabe aufgaben semester termin montag dienstag mittwoch
donnerstag freitag samstag sonntag weise großteil teil teile anderes ersten zweite zweiten ganze ganzen dinge jahre jahren jahr zeiten""".split())


def begriffe(text, n=40):
    """Kennzeichnende Hauptwörter eines Transkripts, mit der häufigsten Schreibweise."""
    klein = set(re.findall(r"(?<!\w)[a-zäöüß]{5,}", text))
    zahl, form = collections.Counter(), {}
    for w in re.findall(r"(?<!\w)[A-ZÄÖÜ][\wäöüß-]{3,}", text):
        l = w.lower()
        if l in klein or l in ALLERWELT or len(l) < 5:
            continue
        k = re.sub(r"(en|er|es|e|n|s)$", "", l) if len(l) > 6 else l
        zahl[k] += 1
        form.setdefault(k, collections.Counter())[w] += 1
    return {k: form[k].most_common(1)[0][0] for k, z in zahl.most_common(n) if z >= 2}


class Termine:
    def __init__(self, rek):
        self.rek, self.l = rek, threading.RLock()
        self.dateien, self.angaben = [], {}       # angaben: je erster Datei eines Termins, was von Hand eingetragen wurde
        self.arbeitet, self.nr, self.p, self.fassung = "", 0, None, 0

    # ----- Dateien aufnehmen -----
    def hinein(self, pfade):
        alle = []
        for p in pfade:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                for w, d, fs in os.walk(p):
                    d[:] = sorted(x for x in d if not x.startswith((".", "~", "$")))
                    alle += [os.path.join(w, f) for f in sorted(fs)]
            else:
                alle.append(p)
            if len(alle) > 20000:
                raise ValueError("So viele Dateien auf einmal gehen nicht. Bitte einen kleineren Ordner wählen.")
        with self.l:
            da = {os.path.normcase(d["pfad"]) for d in self.dateien}
            neu = [p for p in dict.fromkeys(alle) if p.lower().endswith(ENDUNGEN) and not os.path.basename(p).startswith((".", "~"))
                   and os.path.normcase(p) not in da and os.path.isfile(p)]
            if not neu:
                raise ValueError("Hier sind keine neuen Audio- oder Videodateien" if self.dateien else "Hier sind keine Audio- oder Videodateien")
            self.arbeitet = f"Sehe mir {len(neu)} Dateien an" if len(neu) > 1 else "Sehe mir die Datei an"
            self.nr += 1
            nr = self.nr
        threading.Thread(target=self._sieh_an, args=(neu, nr), daemon=True).start()

    def _prozess(self, datei, auftrag, *arg):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8", dir=self.rek.daten) as f:
            json.dump(auftrag, f, ensure_ascii=False)
        try:
            with open(os.path.join(self.rek.daten, "import.log"), "ab") as log:
                p = self.p = subprocess.Popen([sys.executable, os.path.join(HIER, datei), *arg, f.name], stdin=subprocess.DEVNULL,
                                              stdout=subprocess.PIPE, stderr=log, **KEIN_FENSTER)
            for z in p.stdout:
                try:
                    yield json.loads(z)
                except ValueError:
                    continue
            p.wait()
        finally:
            os.remove(f.name)

    def _sieh_an(self, pfade, nr):
        try:
            bekannt = {q for m in self.rek.liste() for q in m.get("quellen", [])}
            neu, schlecht = [], 0
            for d in self._prozess("importieren.py", pfade, "--blick"):
                if nr != self.nr:
                    self.p.kill()
                    return
                if "i" not in d:
                    continue
                p = pfade[d["i"]]
                if d.get("fehler") or not d["spuren"]:
                    schlecht += 1
                    continue
                neu.append({"id": uuid.uuid4().hex, "pfad": p, "name": os.path.basename(p), "dauer": d["dauer"], "spuren": d["spuren"], "video": d["video"],
                            "start": beginn(p, d["dauer"], d["erstellt"]), "k": kennung(p), "da": kennung(p) in bekannt, "groesse": os.path.getsize(p)})
            with self.l:
                if nr != self.nr:
                    return
                self.dateien = sorted(self.dateien + neu, key=lambda d: d["start"])
                self._neu()
            if schlecht:
                self.rek.melden(f"{schlecht} Dateien ohne lesbaren Ton übersprungen" if schlecht > 1 else "Eine Datei ohne lesbaren Ton übersprungen")
            self._stimmen(nr)
        except Exception as e:
            self.rek.melden(f"Die Dateien ließen sich nicht ansehen: {e}")
        finally:
            with self.l:
                if nr == self.nr:
                    self.arbeitet = ""
                    self.fassung += 1

    def _neu(self):
        ordne(self.dateien)
        self.fassung += 1

    def _stimmen(self, nr):
        """Hört bei unklaren Pausen hinein. Läuft nur, wenn keine Aufnahme und kein Transkript den Rechner braucht."""
        with self.l:
            offen = [(self.dateien[i - 1], d) for i, d in enumerate(self.dateien) if i and d["grenze"]["unklar"] and not d["grenze"].get("geprueft")
                     and -60 < d["grenze"]["pause"] < 3 * 3600 and min(d["dauer"], self.dateien[i - 1]["dauer"]) > 40][:40]
            if not offen or nr != self.nr:
                return
            self.arbeitet = "Vergleicht Stimmen bei unklaren Pausen"
            self.fassung += 1
        auftrag = {"modelle": os.path.join(self.rek.daten, "modelle"), "paare": [[{k: x[k] for k in ("pfad", "dauer")} for x in p] for p in offen]}
        for a in self._prozess("stimmen.py", auftrag):
            if nr != self.nr or self.rek.lauf:
                self.p.kill()
                return
            if "i" not in a:
                continue
            with self.l:
                g = offen[a["i"]][1]["grenze"]
                if g and g["nachbar"] == offen[a["i"]][0]["id"]:
                    g["gleich"], g["geprueft"] = a["gleich"], True
                    self._neu()

    # ----- Vorschlag -----
    def _gruppen(self):
        g = []
        for d in self.dateien:
            if d["grenze"] and d["grenze"]["zusammen"]:
                g[-1].append(d)
            else:
                g.append([d])
        return g

    def _kurs(self, start, namen, liste):
        """Gleicher Wochentag und ähnliche Uhrzeit wie eine frühere Aufnahme, oder der Kurs steht im Dateinamen."""
        kurse = collections.Counter()
        for m in liste:
            if not m.get("kurs"):
                continue
            s = dt.datetime.fromisoformat(m["start"]).astimezone()
            if s.weekday() == start.weekday() and abs((s.hour - start.hour) * 60 + s.minute - start.minute) <= 40 and abs((s - start).days) < 200:
                kurse[m["kurs"]] += 1
        for k in self.rek.cfg["kurse"]:
            if len(k) > 5 and any(k.lower() in n.lower() for n in namen):
                return k
        return kurse.most_common(1)[0][0] if kurse else ""

    def stand(self):
        liste = [m for m in self.rek.liste() if m.get("kurs")]
        with self.l:
            aus = []
            for g in self._gruppen():
                a = self.angaben.get(g[0]["id"], {})
                start = dt.datetime.fromisoformat(a["start"]).astimezone() if a.get("start") else g[0]["start"]
                ende = max(d["start"] + dt.timedelta(seconds=d["dauer"]) for d in g) + (start - g[0]["start"])
                da = all(d["da"] for d in g)
                aus.append({"id": g[0]["id"], "start": start.isoformat(timespec="seconds"), "ende": ende.isoformat(timespec="seconds"), "dauer": sum(d["dauer"] for d in g),
                            "an": a.get("an", not da), "da": da, "kurs": a.get("kurs", self._kurs(start, [d["name"] for d in g], liste)),
                            "titel": a.get("titel", next((t for t in (titel(d["pfad"]) for d in g) if t), "")),
                            "vor": g[0]["grenze"] and {k: g[0]["grenze"][k] for k in ("text", "unklar")},
                            "teile": [{"id": d["id"], "name": d["name"], "ordner": os.path.dirname(d["pfad"]), "start": d["start"].isoformat(timespec="seconds"), "dauer": d["dauer"], "spuren": d["spuren"],
                                       "video": d["video"], "groesse": d["groesse"], "grenze": d["grenze"] and {k: d["grenze"][k] for k in ("text", "unklar")}} for d in g]})
            return {"termine": aus, "arbeitet": self.arbeitet, "fassung": self.fassung}

    def setze(self, d):
        with self.l:
            if d.get("leeren"):
                self.nr += 1
                self.dateien, self.angaben, self.arbeitet = [], {}, ""
                if self.p and self.p.poll() is None:
                    self.p.kill()
            wo = {x["id"]: x for x in self.dateien}
            for wert, art in ((True, "verbinden"), (False, "trennen")):
                if d.get(art):
                    x = wo[d[art]]
                    if x["grenze"]:
                        x["grenze"]["hand"] = wert
                        if wert and x["id"] in self.angaben:      # Angaben gehören jetzt zum Termin davor
                            self.angaben.pop(x["id"])
            if d.get("weg"):
                self.dateien.remove(wo[d["weg"]])
            if d.get("angabe"):
                a = {k: d["angabe"][k] for k in ("kurs", "titel", "an", "start") if k in d["angabe"]}
                if a.get("start"):
                    dt.datetime.fromisoformat(a["start"])
                self.angaben.setdefault(d["angabe"]["id"], {}).update(a)
            self._neu()

    def los(self):
        with self.l:
            s = self.stand()["termine"]
            g = {x[0]["id"]: x for x in self._gruppen()}
            an = [t for t in s if t["an"]]
            if not an:
                raise ValueError("Kein Termin ausgewählt")
            for t in an:
                self.rek.eingang.termin({"teile": [{"pfad": d["pfad"], "start": d["start"].isoformat(timespec="seconds")} for d in g[t["id"]]],
                                         "start": t["start"], "kurs": t["kurs"].strip(), "titel": t["titel"].strip(), "name": t["teile"][0]["name"]})
                if t["kurs"].strip():
                    self.rek.merke_kurs(t["kurs"].strip())
            self.setze({"leeren": True})
            return len(an)

    # ----- Nach dem Transkript -----
    def pruefe(self, id_):
        """Vergleicht Inhalt und Stimmen mit den Nachbarn vom selben Tag und merkt sich einen Vorschlag."""
        liste = [m for m in self.rek.liste() if m["status"] == "fertig"]
        m = next((x for x in liste if x["id"] == id_), None)
        if not m or not m.get("teile"):
            return
        t = self.rek.transkript(id_)
        # Innerhalb: klingt ein Teil nach einem ganz anderen Termin?
        for k, teil in enumerate(m["teile"][1:], 1):
            vor, ab = m["teile"][k - 1], teil["t"]
            pause = (dt.datetime.fromisoformat(teil["start"]) - dt.datetime.fromisoformat(vor["start"])).total_seconds() - vor["dauer"]
            if pause < SICHER:
                continue
            a, b = [x for x in t["abschnitte"] if x["von"] < ab], [x for x in t["abschnitte"] if x["von"] >= ab]
            r = self._vergleich(a, b, t, t)
            if r and not r["stimme"] and len(r["gemeinsam"]) <= 1:
                return self.rek.vorschlag(id_, {"art": "trennen", "teil": k, "text": f"Teil {k + 1} klingt nach einem anderen Termin: andere Stimme, keine gemeinsamen Begriffe."})
        # Nachbarn: gehört das doch zusammen (Blockseminar)?
        z = lambda x: dt.datetime.fromisoformat(x["start"]).astimezone()
        for n in liste:
            if n["id"] == id_ or not n.get("teile") or z(n).date() != z(m).date() or n.get("transkript", {}) != {"zustand": "fertig"}:
                continue
            x, y = sorted((n, m), key=z)
            letzte = x["teile"][-1]
            pause = (z(y) - dt.datetime.fromisoformat(letzte["start"]).astimezone()).total_seconds() - letzte["dauer"]
            if not -60 < pause < 3 * 3600 or (x["kurs"] and y["kurs"] and x["kurs"] != y["kurs"]) or \
                    any(z(x) < z(o) < z(y) for o in liste if o["id"] not in (x["id"], y["id"])):
                continue
            u = self.rek.transkript(n["id"])
            r = self._vergleich(t["abschnitte"], u["abschnitte"], t, u)
            if r and r["stimme"] and len(r["gemeinsam"]) >= 4:
                return self.rek.vorschlag(id_, {"art": "zusammen", "mit": n["id"], "text": f"Gehört vermutlich zum Termin um {z(n):%H:%M} Uhr: gleiche Stimme, gemeinsame Begriffe {', '.join(r['gemeinsam'][:5])}."})

    @staticmethod
    def _vergleich(a, b, ta, tb):
        """None, wenn zu wenig gesprochen wird, um etwas zu sagen."""
        if min(sum(len(x["w"]) for x in l) for l in (a, b)) < 150:
            return None
        p, q = begriffe(" ".join(x["text"] for x in a)), begriffe(" ".join(x["text"] for x in b))

        def haupt(l):
            c = collections.Counter()
            for x in l:
                c[x["sprecher"]] += x["bis"] - x["von"]
            return c.most_common(1)[0][0]

        ha, hb = haupt(a), haupt(b)
        if ta is tb and ha == hb:
            gleich = True
        else:
            va, vb = ta.get("stimmen", {}).get(ha), tb.get("stimmen", {}).get(hb)
            if not va or not vb:
                return None
            gleich = sum(x * y for x, y in zip(va, vb)) >= GLEICH
        return {"stimme": gleich, "gemeinsam": [p[k] for k in p if k in q]}
