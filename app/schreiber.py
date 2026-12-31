"""Warteschlange für Transkripte. Jedes läuft als eigener Prozess, Aufnahmen haben Vorrang."""
import json, os, subprocess, sys, threading, time

import diktat

HIER = os.path.dirname(os.path.abspath(__file__))
STANDARD = {"modell": "genau", "sprache": "auto", "trennen": True, "anzahl": 0, "geraeusche": True}
SPRACHEN = ("auto", "gemischt", "de", "en", "tr", "es", "it", "fr", "pt")


MODELLE = "_modelle"      # der Auftrag, der nur Modelle holt


class Schreiber:
    def __init__(self, rek):
        self.rek, self.l = rek, threading.Condition()
        self.jobs, self.stand, self.p, self.aktiv = [], {}, None, None
        threading.Thread(target=self._lauf, daemon=True).start()

    def wahl(self, d):
        w = {**STANDARD, **self.rek.cfg.get("transkript", {}), **{k: d[k] for k in STANDARD if k in d}}
        w["modell"] = w["modell"] if w["modell"] in ("genau", "schnell") else "genau"
        w["sprache"] = w["sprache"] if w["sprache"] in SPRACHEN else "auto"
        w["anzahl"] = min(12, max(0, int(w["anzahl"])))
        w["trennen"] = bool(w["trennen"])
        w["geraeusche"] = bool(w["geraeusche"])
        return w

    def starte(self, id_, d=None):
        w = self.wahl(d or {})
        with self.l:
            if id_ == self.aktiv or any(j[0] == id_ for j in self.jobs):
                return
            self.jobs.append((id_, w))
            self.stand[id_] = {"zustand": "wartet", "p": 0, "text": "Wartet"}
            self.l.notify()

    def vorladen(self):
        """Fehlende Modelle gleich holen, in derselben Schlange wie die Transkripte: nie zwei Downloads zugleich."""
        w = self.wahl({})
        with self.l:
            if self.aktiv != MODELLE and not any(j[0] == MODELLE for j in self.jobs):
                self.jobs.insert(0, (MODELLE, {**w, "nur_laden": True}))
                self.stand[MODELLE] = {"zustand": "wartet", "p": 0, "text": "Wartet"}
                self.l.notify()

    def stoppe(self, id_):
        with self.l:
            self.jobs = [j for j in self.jobs if j[0] != id_]
            self.stand.pop(id_, None)
            if self.aktiv == id_ and self.p:
                self.p.kill()

    def ende(self):
        with self.l:
            self.jobs = []
            if self.p:
                self.p.kill()

    def _lauf(self):
        while True:
            with self.l:
                while not self.jobs or self.rek.lauf:
                    self.l.wait(1)
                id_, w = self.jobs.pop(0)
                self.aktiv = id_
            try:
                f = self._eins(id_, w)
            except Exception as e:
                f = f"{type(e).__name__}: {e}"
            with self.l:
                self.aktiv = self.p = None
                if id_ in self.stand:       # sonst abgebrochen
                    if f:
                        self.stand[id_] = {"zustand": "fehler", "p": 0, "text": f}
                    else:
                        del self.stand[id_]
            if not f and id_ != MODELLE:
                try:
                    self.rek.termine.pruefe(id_)
                except Exception as e:
                    print("Prüfen nach dem Transkript:", repr(e), file=sys.stderr)

    def _eins(self, id_, w):
        auftrag = {"ordner": None if id_ == MODELLE else self.rek.pfad(id_), "modelle": os.path.join(self.rek.daten, "modelle"), "app": os.getpid(), **w, "regeln": diktat.regeln(self.rek.cfg["aufnahme_bausteine"])}
        k = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        with open(os.path.join(self.rek.daten, "transkript.log"), "wb") as log:
            p = subprocess.Popen([sys.executable, os.path.join(HIER, "transkript.py"), json.dumps(auftrag)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, **k)
        with self.l:
            self.p = p
            if id_ not in self.stand:
                p.kill()
        fertig, fehler = False, None
        for z in p.stdout:
            try:
                d = json.loads(z)
            except ValueError:
                continue
            fertig, fehler = fertig or d.get("fertig", False), d.get("fehler") or fehler
            with self.l:
                s = self.stand.get(id_)
                if s:
                    s.update(zustand="läuft", p=d.get("p", s["p"]), text=d.get("text", s["text"]))
            if d.get("hinweis"):
                self.rek.melden(d["text"])
        p.wait()
        return None if fertig else fehler or "Die Transkription ist abgebrochen"


# ---------- Bearbeiten ----------
def aendere(t, d):
    """Eine Änderung am Transkript. t wird verändert."""
    a, op, sp = t["abschnitte"], d["op"], t["sprecher"]
    if op == "name":
        name = str(d["name"]).strip()[:60]
        if not name or d["sprecher"] not in sp:
            raise ValueError("Name fehlt")
        gleich = next((k for k, n in sp.items() if n.lower() == name.lower() and k != d["sprecher"]), None)
        if gleich:       # gleicher Name heißt: dieselbe Person
            for x in a:
                if x["sprecher"] == d["sprecher"]:
                    x["sprecher"] = gleich
            del sp[d["sprecher"]]
        else:
            sp[d["sprecher"]] = name
    elif op == "zuordnen":
        k = d["sprecher"]
        if k == "neu":
            n = 1
            while f"neu-{n}" in sp:
                n += 1
            k = f"neu-{n}"
            sp[k] = str(d.get("name") or f"Person {len(sp) + 1}").strip()[:60]
        if k not in sp:
            raise ValueError("Person nicht gefunden")
        a[int(d["i"])]["sprecher"] = k
        benutzt = {x["sprecher"] for x in a}
        for x in [x for x in sp if x not in benutzt]:
            del sp[x]
    elif op == "text":
        x, neu = a[int(d["i"])], str(d["text"]).strip()
        if not neu:
            a.pop(int(d["i"]))
        elif neu != x["text"]:
            # Zeiten der unveränderten Wörter behalten, neue dazwischen verteilen
            import difflib
            alt, w = x["w"], neu.split()
            aus = []
            for o, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [v[2].strip() for v in alt], w, autojunk=False).get_opcodes():
                if o == "equal":
                    aus += [[*alt[i1 + n][:2], " " + w[j1 + n]] for n in range(i2 - i1)]
                elif j2 > j1:
                    von = alt[i1][0] if i1 < len(alt) else x["bis"]
                    bis = alt[i2 - 1][1] if i2 > i1 else von
                    s = (bis - von) / (j2 - j1)
                    aus += [[round(von + s * n, 2), round(von + s * (n + 1), 2), " " + w[j1 + n]] for n in range(j2 - j1)]
            x["w"], x["text"] = aus, " ".join(w)
    else:
        raise ValueError("Unbekannte Änderung")
    return t


def mit_geraeuschen(t):
    """Abschnitte und Geräusche in zeitlicher Folge."""
    return sorted(t["abschnitte"] + t.get("geraeusche", []), key=lambda x: x["von"])


def als_text(m, t):
    z = lambda s: f"{int(s) // 3600}:{int(s) // 60 % 60:02}:{int(s) % 60:02}"
    kopf = " ".join(x for x in (m.get("kurs"), m.get("titel")) if x) or "Transkript"
    return f"{kopf}\n{m['start'][:16].replace('T', ' ')}\n\n" + "\n\n".join(
        f"[{z(a['von'])}] " + (f"{t['sprecher'][a['sprecher']]}: " if "sprecher" in a else "") + a['text'] for a in mit_geraeuschen(t)) + "\n"
