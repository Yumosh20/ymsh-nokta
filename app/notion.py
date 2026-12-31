"""Notion: Kursseiten lesen und Transkripte als Unterseite je Termin ablegen. Nur Text, nie Ton.

Der Zugangsschlüssel gehört zu einer eigenen internen Verbindung des Nutzers und sieht nur Seiten, die er dafür freigibt.
"""
import base64, datetime as dt, json, os, ssl, sys, threading, time, urllib.error, urllib.parse, urllib.request

from schreiber import mit_geraeuschen

import titel as titelbau
import zusammenfassung

BASIS = os.environ.get("NOKTA_NOTION", "https://api.notion.com")
FASSUNG = "2025-09-03"
FASSUNG_SCHIEBEN = "2026-03-11"      # erst diese kennt /pages/{id}/move
FARBEN = ["orange", "blue", "purple", "yellow", "green", "pink", "brown", "red"]


class NotionFehler(ValueError):
    def __init__(self, text, code=0):
        super().__init__(text)
        self.code = code


def _dpapi(b, auf):
    """Windows: nur dieser Benutzer auf diesem Rechner kann den Schlüssel wieder lesen."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]

    ein, aus = Blob(len(b), ctypes.cast(ctypes.create_string_buffer(b, len(b)), ctypes.POINTER(ctypes.c_char))), Blob()
    c, k = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    f = c.CryptUnprotectData if auf else c.CryptProtectData
    f.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    if not f(ctypes.byref(ein), None, None, None, None, 1, ctypes.byref(aus)):
        raise OSError("Der Notion-Schlüssel lässt sich nicht lesen")
    try:
        return ctypes.string_at(aus.p, aus.n)
    finally:
        k.LocalFree.argtypes = [ctypes.c_void_p]
        k.LocalFree(aus.p)


def _titel(seite):
    """Lesbarer Titel und, wenn darin ein Datum steht, dieses."""
    t = next((p["title"] for p in seite.get("properties", {}).values() if p.get("type") == "title"), [])
    datum = next((x["mention"]["date"]["start"] for x in t if x.get("type") == "mention" and x["mention"].get("type") == "date" and x["mention"].get("date")), None)
    text = "".join("" if x.get("type") == "mention" and x["mention"].get("type") == "date" else x.get("plain_text", "") for x in t).strip()
    return text, datum


def _text(s, **stil):
    return [{"type": "text", "text": {"content": s[i:i + 1900]}, **({"annotations": stil} if stil else {})} for i in range(0, len(s), 1900)] or []


class Notion:
    def __init__(self, rek):
        self.rek, self.l = rek, threading.RLock()
        self.pfad = os.path.join(rek.daten, "notion.json")
        self.cache, self.geholt = [], -1e9
        self.token, self.name, self.aktiv = None, "", None
        self.schreibt = threading.Lock()      # nur eine Zusammenfassung auf einmal
        self.stempel, self.holt = 0, False      # stempel: hier geändert, ein älterer Abruf zählt dann nicht mehr
        d = self._lies()
        if d.get("schluessel"):      # Stand bis 2.1: genau ein Schlüssel
            d = {"aktiv": "p1", "profile": [{"id": "p1", "name": d.get("name") or "Notion", "art": d.get("art"), "schluessel": d["schluessel"]}]}
        self.profile = d.get("profile") or []
        self._waehle(d.get("aktiv"))

    def _lies(self):
        from rekorder import lies_json
        return lies_json(self.pfad, {})

    # ----- Profile -----
    def _waehle(self, id_):
        """Macht ein Profil zum aktiven. Jedes hat seinen eigenen Schlüssel und damit seine eigenen Seiten."""
        x = next((p for p in self.profile if p["id"] == id_), self.profile[0] if self.profile else None)
        self.token, self.name, self.aktiv, self.cache, self.geholt = None, "", None, [], -1e9
        if not x:
            return
        self.aktiv, self.name = x["id"], x["name"]
        try:
            b = base64.b64decode(x["schluessel"])
            self.token = (_dpapi(b, True) if x.get("art") == "windows" else b).decode()
        except (OSError, ValueError) as e:
            self.rek.melden(f"{e}. Bitte das Notion-Profil „{self.name}“ neu verbinden.")

    def _sichern(self):
        from rekorder import schreibe_json
        if not self.profile:
            if os.path.exists(self.pfad):
                os.remove(self.pfad)
            return
        schreibe_json(self.pfad, {"aktiv": self.aktiv, "profile": self.profile})
        if sys.platform != "win32":
            os.chmod(self.pfad, 0o600)

    def liste(self):
        """Nur Namen, nie Schlüssel. Geht auch, wenn Notion nicht erreichbar ist."""
        return {"aktiv": self.aktiv, "profile": [{"id": p["id"], "name": p["name"]} for p in self.profile]}

    def waehle(self, id_):
        with self.l:
            if not any(p["id"] == id_ for p in self.profile):
                raise NotionFehler("Dieses Profil gibt es nicht mehr")
            self._waehle(id_)
            self._sichern()

    # ----- Verbindung -----
    def _ruf(self, art, pfad, d=None, fassung=FASSUNG):
        if not self.token:
            raise NotionFehler("Notion ist noch nicht verbunden")
        ctx = None
        if BASIS.startswith("https"):
            import certifi
            ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
        for versuch in range(6):
            r = urllib.request.Request(BASIS + "/v1" + pfad, None if d is None else json.dumps(d).encode(), method=art, headers={
                "Authorization": "Bearer " + self.token, "Notion-Version": fassung, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=40, context=ctx) as a:
                    return json.load(a)
            except urllib.error.HTTPError as e:
                if e.code in (409, 429, 503) and versuch < 5:
                    time.sleep(min(30, float(e.headers.get("Retry-After") or 1 + versuch)))
                    continue
                try:
                    text = json.loads(e.read()).get("message", "")
                except ValueError:
                    text = ""
                raise NotionFehler({401: "Notion lehnt den Schlüssel ab", 403: "Der Verbindung fehlt in Notion ein Recht (Inhalte lesen, einfügen und ändern)",
                                    404: "Diese Seite ist für die Verbindung nicht freigegeben"}.get(e.code) or f"Notion meldet: {text[:200] or e.code}", e.code)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                raise NotionFehler("Notion ist gerade nicht erreichbar") from e

    def verbinde(self, token, name=""):
        """Legt ein Profil an und macht es zum aktiven. Derselbe Zugang noch einmal ersetzt seinen Eintrag."""
        token = str(token or "").strip()
        if len(token) < 20 or any(c.isspace() for c in token):
            raise NotionFehler("Das ist kein vollständiger Schlüssel")
        with self.l:
            alt, self.token = self.token, token
            try:
                ich = self._ruf("GET", "/users/me")
            finally:
                self.token = alt
            raum = (ich.get("bot") or {}).get("workspace_name") or ich.get("name") or "Notion"
            id_ = str(ich.get("id") or "") or "p" + base64.urlsafe_b64encode(os.urandom(6)).decode()
            da = next((p for p in self.profile if p["id"] == id_), None)
            name = str(name or "").strip()[:40] or (da or {}).get("name") or raum
            if not da and any(p["name"] == name for p in self.profile):
                name = next(f"{name} {i}" for i in range(2, 99) if not any(p["name"] == f"{name} {i}" for p in self.profile))
            win = sys.platform == "win32"
            b = _dpapi(token.encode(), False) if win else token.encode()
            neu = {"id": id_, "name": name, "art": "windows" if win else "datei", "schluessel": base64.b64encode(b).decode()}
            self.profile = [neu if p["id"] == id_ else p for p in self.profile] if da else self.profile + [neu]
            self._waehle(id_)
            self._sichern()

    def trenne(self, id_=None):
        with self.l:
            id_ = id_ or self.aktiv
            self.profile = [p for p in self.profile if p["id"] != id_]
            self._waehle(self.aktiv if self.aktiv != id_ else None)
            self._sichern()

    # ----- Seiten -----
    def seiten(self, neu=False):
        with self.l:
            if neu or self.geholt < 0:
                self.cache, self.geholt = self._suche(), time.monotonic()
            elif time.monotonic() - self.geholt > 300 and not self.holt:
                # sofort die bekannte Liste zeigen, die neue kommt nach: sonst wartet der Dialog sekundenlang
                self.holt = True
                threading.Thread(target=self._erneuern, args=(self.aktiv, self.stempel), daemon=True).start()
            return self.cache

    def _erneuern(self, profil, stempel):
        try:
            alle = self._suche()
            with self.l:
                if self.aktiv == profil and self.stempel == stempel:
                    self.cache, self.geholt = alle, time.monotonic()
        except (NotionFehler, OSError):
            pass      # die bisherige Liste bleibt, der nächste Aufruf versucht es wieder
        finally:
            self.holt = False

    def _suche(self):
        alle, weiter = [], None
        for _ in range(30):
            a = self._ruf("POST", "/search", {"filter": {"property": "object", "value": "page"}, "page_size": 100,
                                               "sort": {"direction": "descending", "timestamp": "last_edited_time"}, **({"start_cursor": weiter} if weiter else {})})
            for s in a["results"]:
                if s.get("object") != "page" or s.get("in_trash") or s.get("archived"):
                    continue
                t, datum = _titel(s)
                alle.append({"id": s["id"], "titel": t, "datum": datum, "zeichen": (s.get("icon") or {}).get("emoji", ""), "url": s.get("url", ""), "eltern": s["parent"].get("page_id"), "zuletzt": s.get("last_edited_time", "")})
            weiter = a.get("next_cursor")
            if not a.get("has_more") or not weiter:
                break
        return alle

    def verschiebe(self, id_, unter):
        """Hängt eine Seite unter eine andere. Zurück auf die oberste Ebene kann Notion das nicht, darum bleiben Seiten von dort liegen."""
        with self.l:
            wo = {s["id"]: s for s in self.seiten()}
            if id_ not in wo or unter not in wo:
                raise NotionFehler("Diese Seite kenne ich nicht mehr. Bitte die Seiten neu laden.")
            alt = wo[id_].get("eltern")
            if not alt:
                raise NotionFehler("Seiten der obersten Ebene oder aus Datenbanken lassen sich nur in Notion selbst verschieben")
            x, n = unter, 0
            while x and n < 50:
                if x == id_:
                    raise NotionFehler("Eine Seite kann nicht in sich selbst liegen")
                x, n = (wo.get(x) or {}).get("eltern"), n + 1
            self._ruf("POST", f"/pages/{urllib.parse.quote(id_, safe='')}/move", {"parent": {"type": "page_id", "page_id": unter}}, FASSUNG_SCHIEBEN)
            wo[id_]["eltern"] = unter
            self.stempel += 1
            return {"alt": alt}

    def stand(self, neu=False):
        """Kursseiten nach übergeordneter Seite (Semester) gruppiert, zuletzt benutzte zuerst."""
        if not self.token:
            return {"da": False, **self.liste()}
        alle = self.seiten(neu)
        wo, gruppen = {s["id"]: s for s in alle}, {}
        eigene = self._gesendet()      # Terminseiten ohne Datum im Titel sind trotzdem keine Kurse
        baum = []
        for s in alle:
            if s["datum"] or not s["titel"] or s["id"] in eigene or (wo.get(s["eltern"]) or {}).get("datum"):
                continue
            baum.append({k: s.get(k) for k in ("id", "titel", "eltern", "zeichen")})
            g = gruppen.setdefault(s["eltern"], {"id": s["eltern"], "titel": (wo.get(s["eltern"]) or {}).get("titel") or "Weitere Seiten", "kurse": []})
            g["kurse"].append({"id": s["id"], "titel": s["titel"]})
        # Seiten mit Terminen darunter sind ziemlich sicher Kurse: deren Semester nach vorn
        mit = {s["eltern"] for s in alle if s["datum"]}
        g = sorted(gruppen.values(), key=lambda g: -sum(k["id"] in mit for k in g["kurse"]))
        return {"da": True, **self.liste(), "name": self.name, "gruppen": g, "seiten": baum, "kurse": self.rek.cfg.get("notion_kurse", {}), "titel": self.teile()}

    def ordnung(self, id_):
        """Unterseiten in der Reihenfolge, in der sie in Notion auf der Seite stehen (die Suche kennt keine)."""
        aus, weiter = [], ""
        for _ in range(5):
            a = self._ruf("GET", f"/blocks/{urllib.parse.quote(id_, safe='')}/children?page_size=100" + weiter)
            aus += [b["id"] for b in a["results"] if b.get("type") == "child_page"]
            if not a.get("has_more") or not a.get("next_cursor"):
                break
            weiter = "&start_cursor=" + urllib.parse.quote(a["next_cursor"])
        return aus

    def _gesendet(self):
        """Seiten, die schon ein Transkript von hier haben: {Seite: Beginn der Aufnahme}"""
        return {m["notion"]["seite"]: m["start"] for m in self.rek.liste() if m.get("notion", {}).get("seite")}

    # ----- Titel -----
    def teile(self):
        return titelbau.pruefe(self.rek.cfg.get("notion_titel", titelbau.STANDARD))

    def titel(self, id_, d):
        """Speichert die gewählten Bausteine und zeigt, wie der Titel dieser Aufnahme aussieht."""
        m = next(x for x in self.rek.liste() if x["id"] == id_)
        if "teile" in d:
            self.rek.cfg["notion_titel"] = titelbau.pruefe(d["teile"])
            self.rek.sichern()
        return {"teile": self.teile(), "vorschau": titelbau.lesbar(titelbau.baue(self.teile(), m, str(d.get("titel", m["titel"])).strip(), m.get("ki_titel", ""), d.get("kurs", "")))}

    def ki_titel(self, id_, neu=False):
        m = next(x for x in self.rek.liste() if x["id"] == id_)
        if not m.get("ki_titel") or neu:
            t, womit = titelbau.vorschlag(self.rek.transkript(id_), m["kurs"])
            if t:
                self.rek.meta(id_, ki_titel=t, ki_womit=womit)
            return {"titel": t, "womit": womit}
        return {"titel": m["ki_titel"], "womit": m.get("ki_womit", "")}

    def vorschau(self, id_, kurs):
        """Seiten dieses Kurses vom selben Tag, in die sich das Transkript einfügen lässt."""
        m = next(x for x in self.rek.liste() if x["id"] == id_)
        tag = m["start"][:10]
        l, eigene = [], self._gesendet()
        for s in self.seiten():
            if s["eltern"] == kurs and not s["datum"] and eigene.get(s["id"], "")[:10] == tag:
                l.append({"id": s["id"], "titel": s["titel"]})
            if s["eltern"] == kurs and s["datum"]:
                d = dt.datetime.fromisoformat(s["datum"].replace("Z", "+00:00"))
                if (d.astimezone().date().isoformat() if d.tzinfo else s["datum"][:10]) == tag:
                    l.append({"id": s["id"], "titel": " ".join(x for x in ((d.astimezone() if d.tzinfo else d).strftime("%H:%M Uhr") if "T" in s["datum"] else "", s["titel"]) if x) or "ohne Uhrzeit"})
        return l

    # ----- Senden -----
    def _bloecke(self, t):
        z = lambda s: f"{int(s) // 3600}:{int(s) // 60 % 60:02}:{int(s) % 60:02}"
        farbe = {k: FARBEN[i % len(FARBEN)] for i, k in enumerate(t["sprecher"])}
        return [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": _text(z(a["von"]) + "  ", color="gray") + (
                    _text(t["sprecher"][a["sprecher"]] + ": ", bold=True, color=farbe[a["sprecher"]]) + _text(a["text"]) if "sprecher" in a else _text(a["text"], color="gray"))}}
                for a in mit_geraeuschen(t)]

    def projekt(self, name, unter):
        """Legt eine leere Seite an: unter einer freigegebenen Seite oder, ohne Angabe, auf oberster Ebene."""
        name = str(name or "").strip()[:200]
        if not name:
            raise NotionFehler("Die Seite braucht einen Namen")
        unter = unter or None
        with self.l:
            try:
                s = self._ruf("POST", "/pages", {"parent": {"page_id": unter} if unter else {"type": "workspace", "workspace": True}, "properties": {"title": {"title": _text(name)}}})
            except NotionFehler as e:
                if unter or e.code not in (400, 403):
                    raise
                raise NotionFehler("Mit diesem Zugang erlaubt Notion keine Seite auf oberster Ebene. Lege sie mit dem + neben einer Seite darunter an.", e.code) from e
            self.cache.insert(0, {"id": s["id"], "titel": name, "datum": None, "url": s.get("url", ""), "eltern": unter, "zuletzt": ""})
            self.stempel += 1
            return {"id": s["id"], "url": s.get("url", "")}

    def sende(self, id_, d):
        with self.l:
            m = next((x for x in self.rek.liste() if x["id"] == id_), None)
            if not m:
                raise ValueError("Aufnahme nicht gefunden")
            t = self.rek.transkript(id_)
            kurs = d.get("kurs")
            if d.get("neuer_kurs"):
                kurs = self.projekt(d["neuer_kurs"], d["unter"])["id"]
            seite, alt, neu = d.get("seite"), m.get("notion") or {}, None
            start = dt.datetime.fromisoformat(m["start"]).astimezone()
            if not seite:
                wort = str(d.get("stichwort") or "").strip()[:200]
                teile = self.teile()
                if ("ki" in teile or "titel" in teile and not wort) and not m.get("ki_titel"):
                    m["ki_titel"] = self.ki_titel(id_)["titel"]
                kursname = next((s["titel"] for s in self.cache if s["id"] == kurs), "")
                bau = titelbau.baue(teile, m, wort, m.get("ki_titel", ""), kursname) or [("datum", start.isoformat(timespec="seconds"))]
                titel, datum = titelbau.notion(bau), next((w for art, w in bau if art == "datum"), None)
                try:
                    neu = self._ruf("POST", "/pages", {"parent": {"page_id": kurs}, "properties": {"title": {"title": titel}}})
                except NotionFehler as e:
                    if e.code != 400:
                        raise
                    neu = self._ruf("POST", "/pages", {"parent": {"page_id": kurs}, "properties": {"title": {"title": _text(titelbau.lesbar(bau))}}})
                seite, url = neu["id"], neu.get("url", "")
                self.cache.insert(0, {"id": seite, "titel": titelbau.lesbar([x for x in bau if x[0] != "datum"]), "datum": datum, "url": url, "eltern": kurs, "zuletzt": ""})
            else:
                url = next((s["url"] for s in self.cache if s["id"] == seite), "") or alt.get("url", "")
            klappe = None
            try:
                l = f"{int(m['dauer']) // 3600} h {int(m['dauer']) // 60 % 60} min" if m["dauer"] >= 3600 else f"{max(1, round(m['dauer'] / 60))} min"
                a = self._ruf("PATCH", f"/blocks/{seite}/children", {"children": [{"object": "block", "type": "heading_3", "heading_3": {
                    "rich_text": _text(f"Transkript, {start:%H:%M} Uhr, {l}"), "is_toggleable": True}}]})
                klappe = a["results"][-1]["id"]
                b = self._bloecke(t)
                for i in range(0, len(b), 90):
                    self._ruf("PATCH", f"/blocks/{klappe}/children", {"children": b[i:i + 90]})
            except NotionFehler:
                for weg in ([neu["id"]] if neu else [klappe] if klappe else []):      # nichts Halbes liegen lassen
                    try:
                        self._ruf("DELETE", f"/blocks/{weg}")
                    except NotionFehler:
                        pass
                raise
            if alt.get("block") and alt.get("seite") == seite:      # erst jetzt die frühere Fassung ersetzen
                try:
                    self._ruf("DELETE", f"/blocks/{alt['block']}")
                except NotionFehler:
                    pass
            frueher = alt.get("zf") if alt.get("seite") == seite else None
            self.rek.meta(id_, notion={"seite": seite, "url": url, "block": klappe, "kurs": kurs, "wann": dt.datetime.now().astimezone().isoformat(timespec="seconds"), **({"zf": frueher} if frueher else {})})
            name = next((s["titel"] for s in self.cache if s["id"] == kurs), "")
            if kurs and name:
                self.rek.cfg.setdefault("notion_kurse", {})[m["kurs"] or name] = kurs
                self.rek.sichern()
                if not m["kurs"]:
                    self.rek.aendern(id_, {"kurs": name})
            zf = bool(self.rek.cfg.get("zusammenfassung", True))
            if zf:
                threading.Thread(target=self._zusammenfassen, args=(id_, seite, klappe, t, start), daemon=True).start()
            return {"url": url, "zusammenfassung": zf}

    def _zusammenfassen(self, id_, seite, klappe, t, start):
        """Läuft nach dem Senden im Hintergrund: schreibt lokal und hängt den Text unter das Transkript."""
        with self.schreibt:
            try:
                absaetze = zusammenfassung.schreibe(t, f"{start:%d.%m.%Y, %H:%M} Uhr", zusammenfassung.stil(self.rek.daten))
                kinder = [{"object": "block", "type": "heading_3", "heading_3": {"rich_text": _text("Zusammenfassung")}}]
                kinder += [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": _text(a)}} for a in absaetze]
                with self.l:
                    m = next((x for x in self.rek.liste() if x["id"] == id_), None)
                    n = (m or {}).get("notion") or {}
                    if n.get("block") != klappe:      # inzwischen neu gesendet: die neuere Fassung schreibt ihre eigene
                        return
                    a = self._ruf("PATCH", f"/blocks/{seite}/children", {"children": kinder, "after": klappe})
                    neu = [x["id"] for x in a["results"]][:len(kinder)]
                    for weg in n.get("zf") or []:
                        try:
                            self._ruf("DELETE", f"/blocks/{weg}")
                        except NotionFehler:
                            pass
                    self.rek.meta(id_, notion={**n, "zf": neu})
                self.rek.melden("Die Zusammenfassung steht in Notion.", merken=False)
            except Exception as e:      # das Transkript ist schon drüben, nur sagen, woran es lag
                grund = "Ollama läuft nicht oder antwortet nicht" if isinstance(e, OSError) else str(e)
                self.rek.melden(f"Keine Zusammenfassung: {grund}. Das Transkript liegt in Notion.", True, merken=False)
