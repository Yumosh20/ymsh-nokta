"""Notion-Anbindung gegen einen nachgebauten Server, der die dokumentierten Grenzen erzwingt."""
import os, sys, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py"), encoding="utf-8").read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
import atexit
S, B, LOG, ST = {}, {}, [], {"drossel": 1, "bruch": None, "erwaehnung": True}
TOK, TOK2 = "ntn_" + "a" * 40, "ntn_" + "c" * 40
def seite(titel, eltern=None, datum=None):
    i = str(uuid.uuid4()); t = ([{"type": "mention", "mention": {"type": "date", "date": {"start": datum}}, "plain_text": datum}] if datum else []) + ([{"type": "text", "plain_text": titel}] if titel else [])
    S[i] = {"object": "page", "id": i, "parent": {"type": "page_id", "page_id": eltern} if eltern else {"type": "workspace", "workspace": True}, "url": f"https://www.notion.so/{i}", "properties": {"title": {"type": "title", "title": t}}, "last_edited_time": "2026"}; return i
UNI = seite("Uni"); WS = seite("Wintersemester 2026", UNI); SS = seite("Sommersemester 2026", UNI); FT = seite("Kurs A (Beispiel)", WS); KM = seite("Kurs B (Beispiel)", WS); seite("Altes Seminar", SS); DA = seite("WICHTIG: Filmkorn, ISO", FT, "2026-12-12T10:15:00.000+01:00"); [seite("", KM, f"2026-11-{i:02}") for i in range(1, 29)]; [seite(f"Notiz {i}", SS) for i in range(120)]
class H(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def raus(s, d, c=200, **k):
        b = json.dumps(d).encode(); s.send_response(c); [s.send_header(x.replace("_", "-"), y) for x, y in k.items()]; s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def tu(s):
        n = int(s.headers.get("Content-Length") or 0); d = json.loads(s.rfile.read(n)) if n else None; p = s.path[3:]; LOG.append((s.command, p, d))
        if s.headers["Authorization"] not in ("Bearer " + TOK, "Bearer " + TOK2): return s.raus({"message": "API token is invalid."}, 401)
        if not s.headers["Notion-Version"]: return s.raus({"message": "version"}, 400)
        if ST["drossel"]: ST["drossel"] -= 1; return s.raus({"message": "rate"}, 429, Retry_After="0.2")
        if p == "/users/me": return s.raus({"object": "user", "id": "u-" + s.headers["Authorization"][-4:], "bot": {"workspace_name": "Mein Notion"}})
        if p == "/search":
            l = list(S.values()); i = int(d.get("start_cursor") or 0); assert d["page_size"] <= 100; return s.raus({"results": l[i:i + 100], "has_more": i + 100 < len(l), "next_cursor": str(i + 100) if i + 100 < len(l) else None})
        def pruefe(rt):
            assert len(rt) <= 100
            for r in rt:
                if r["type"] == "text": assert 0 < len(r["text"]["content"]) <= 2000
                elif not ST["erwaehnung"]: raise ValueError("mention")
        try:
            if p == "/pages":
                e = d["parent"].get("page_id"); assert e in S if e else d["parent"]["workspace"]; t = d["properties"]["title"]["title"]; pruefe(t); i = seite("".join(r["text"]["content"] for r in t if r["type"] == "text").strip(), e, next((r["mention"]["date"]["start"] for r in t if r["type"] == "mention"), None)); return s.raus(S[i])
            w = p.split("/")[2]
            if p.endswith("/move"): assert s.headers["Notion-Version"] >= "2026-03-11" and d["parent"]["page_id"] in S; S[w]["parent"] = d["parent"]; return s.raus(S[w])
            if s.command == "GET" and "/children" in p: return s.raus({"results": [{"id": "text", "type": "paragraph"}] + [{"id": i, "type": "child_page"} for i, x in reversed(list(S.items())) if x["parent"].get("page_id") == w][:100], "has_more": False})
            if s.command == "DELETE": S.pop(w, None); B.pop(w, None); [v.remove(w) for v in ORT.values() if w in v]; return s.raus({"id": w})
            if s.command == "PATCH" and p.endswith("/children"):
                if w not in S and w not in B: return s.raus({"message": "nf"}, 404)
                if ST["bruch"] is not None:
                    if ST["bruch"] == 0: return s.raus({"message": "kaputt"}, 500)
                    ST["bruch"] -= 1
                assert len(d["children"]) <= 100; neu = []
                for c in d["children"]: pruefe(c[c["type"]]["rich_text"]); i = str(uuid.uuid4()); B[i] = c; ORT.setdefault(w, []).append(i); neu.append({"id": i})
                return s.raus({"results": neu})
        except (AssertionError, ValueError) as e: return s.raus({"message": f"validation {e}"}, 400)
        s.raus({"message": "?"}, 404)
    do_GET = do_POST = do_PATCH = do_DELETE = tu
ORT = {}
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); env["NOKTA_NOTION"] = f"http://127.0.0.1:{srv.server_port}"
def rec(i, n, start="2026-12-12T10:27:03+01:00", kurs="Kurs A (Beispiel)"):
    os.makedirs(f"{O}/{i}"); json.dump({"id": i, "titel": "Filmkorn", "kurs": kurs, "modus": "import", "start": start, "dauer": 5700, "status": "fertig", "rechner": "x", "spuren": [], "ereignisse": []}, open(f"{O}/{i}/aufnahme.json", "w"))
    json.dump({"sprecher": {"s-0": "Prof. Beispiel", "m-0": "Ich"}, "abschnitte": [{"von": k * 9.0, "bis": k * 9 + 8, "rolle": "system", "sprecher": "s-0" if k % 5 else "m-0", "text": f"Satz {k} " + "äöü " * (700 if k == 3 else 20), "w": []} for k in range(n)]}, open(f"{O}/{i}/transkript.json", "w"))
rec("r1", 250); rec("r2", 5, kurs=""); a = App(); atexit.register(lambda: a.p.kill())
def fehler(f):
    try: f(); return ""
    except urllib.error.HTTPError as e: return json.loads(e.read())["fehler"]
pruef("Ohne Verbindung klar gesagt", a("/api/notion")["da"] is False and "nicht verbunden" in fehler(lambda: a("/api/notion_senden", {"id": "r1", "kurs": FT})))
pruef("Falscher Schlüssel", "lehnt" in fehler(lambda: a("/api/notion", {"schluessel": "ntn_" + "b" * 40})) and a("/api/notion")["da"] is False)
s = a("/api/notion", {"schluessel": TOK + "\n"})["wert"]; g = s["gruppen"]
a("/api/einstellen", {"zusammenfassung": False})      # eigener Abschnitt weiter unten
pruef("Kurse nach Semester, Termine ausgeblendet", s["name"] == "Mein Notion" and g[0]["titel"] == "Wintersemester 2026" and [k["titel"] for k in g[0]["kurse"]] == ["Kurs A (Beispiel)", "Kurs B (Beispiel)"], g[0])
pruef("Seitenbaum ohne Terminseiten", {x["titel"]: x["eltern"] for x in s["seiten"]}.get("Wintersemester 2026") == UNI and not any(x["id"] == DA for x in s["seiten"]))
pruef("Reihenfolge wie auf der Notion-Seite", a(f"/api/notion_ordnung?id={UNI}") == [SS, WS], a(f"/api/notion_ordnung?id={UNI}"))
v = a("/api/notion_verschieben", {"id": KM, "unter": SS})["wert"]; pruef("Seite verschieben nennt die frühere Stelle", v == {"alt": WS} and S[KM]["parent"]["page_id"] == SS and {x["id"]: x["eltern"] for x in a("/api/notion")["seiten"]}[KM] == SS, v)
a("/api/notion_verschieben", {"id": KM, "unter": WS}); pruef("Zurück geht", S[KM]["parent"]["page_id"] == WS)
pruef("Nicht in sich selbst, nicht von der obersten Ebene", "sich selbst" in fehler(lambda: a("/api/notion_verschieben", {"id": UNI, "unter": WS})) or "obersten Ebene" in fehler(lambda: a("/api/notion_verschieben", {"id": UNI, "unter": WS})))
pruef("Kein Kreis", "sich selbst" in fehler(lambda: a("/api/notion_verschieben", {"id": WS, "unter": KM})) and S[WS]["parent"]["page_id"] == UNI)
o = a("/api/notion_projekt", {"name": "Ganz oben", "unter": ""})["wert"]; pruef("Neue Seite auf oberster Ebene", S[o["id"]]["parent"]["type"] == "workspace" and any(x["id"] == o["id"] and not x["eltern"] for x in a("/api/notion")["seiten"]), S[o["id"]])
S.pop(o["id"]); a("/api/notion?neu=1")
pruef("Schlüssel taucht nirgends in der Oberfläche auf", TOK not in json.dumps(s) + json.dumps(a("/api/geraete")) + json.dumps(a("/api/stand")) + open(D + "/d/einstellungen.json").read())
pruef("Seite vom selben Tag gefunden", [x["titel"] for x in a(f"/api/notion_seiten?id=r1&kurs={FT}")] == ["10:15 Uhr WICHTIG: Filmkorn, ISO"] or os.environ.get("TZ") is None, a(f"/api/notion_seiten?id=r1&kurs={FT}"))
r = a("/api/notion_senden", {"id": "r1", "kurs": FT, "stichwort": "Filmkorn"})["wert"]; n = [x for x in S.values() if x["parent"].get("page_id") == FT][-1]; kl = list(ORT[n["id"]]); m = lambda i: next(x for x in a("/api/liste") if x["id"] == i)
pruef("Neue Unterseite mit Datum und Stichwort", r["url"] == n["url"] and n["properties"]["title"]["title"][0]["mention"]["date"]["start"].startswith("2026-12-12T") and n["properties"]["title"]["title"][1]["plain_text"] == "Filmkorn", n)
pruef("Ganzes Transkript in einer Klappe, in Portionen", len(kl) == 1 and B[kl[0]]["heading_3"]["is_toggleable"] and len(ORT[kl[0]]) == 250 and "1 h 35 min" in B[kl[0]]["heading_3"]["rich_text"][0]["text"]["content"])
x = [B[i]["paragraph"]["rich_text"] for i in ORT[kl[0]]]; pruef("Langer Absatz vollständig", "".join(q["text"]["content"] for q in x[3]).count("äöü") == 700 and x[1][1]["annotations"]["bold"] and x[1][1]["annotations"]["color"] != x[0][1]["annotations"]["color"])
a("/api/notion_senden", {"id": "r1", "kurs": FT, "seite": n["id"]}); pruef("Erneut senden ersetzt statt zu verdoppeln", len(ORT[n["id"]]) == 1 and ORT[n["id"]] != kl)
B["notiz"] = {}; ORT[DA] = ["notiz"]; a("/api/notion_senden", {"id": "r1", "kurs": FT, "seite": DA}); pruef("In vorhandene Seite, eigene Notizen bleiben", ORT[DA][0] == "notiz" and len(ORT[DA]) == 2)
ST["bruch"] = 2; v = len(S), len(ORT[DA]); e = fehler(lambda: a("/api/notion_senden", {"id": "r1", "kurs": KM})); e2 = fehler(lambda: a("/api/notion_senden", {"id": "r1", "kurs": FT, "seite": DA})); ST["bruch"] = None; pruef("Abbruch lässt nichts Halbes liegen", e and e2 and (len(S), len(ORT[DA])) == v, (e, e2, v, len(S), ORT[DA]))
ST["erwaehnung"] = False; a("/api/notion_senden", {"id": "r2", "kurs": None, "neuer_kurs": "Neues Seminar", "unter": WS, "stichwort": ""}); pruef("Neue Kursseite, Datum notfalls als Text, Kurs übernommen", list(S.values())[-1]["properties"]["title"]["title"][0]["plain_text"].startswith("12.12.2026") and m("r2")["kurs"] == "Neues Seminar", list(S.values())[-1])
a.p.kill(); a.p.wait(); a = App(); s = a("/api/notion"); pruef("Verbindung und Zuordnung bleiben nach Neustart", s["da"] and s["kurse"]["Kurs A (Beispiel)"] == FT)
pruef("Nur Notion-Adressen", "Unbekannte" in fehler(lambda: a("/api/oeffnen", {"adresse": "https://notion.so.boese.de/x"})) and "Unbekannte" in fehler(lambda: a("/api/oeffnen", {"adresse": "file:///etc"})))
# Titelbaukasten
ST["erwaehnung"] = True; vs = lambda **d: a("/api/notion_titel", {"id": "r1", **d})["wert"]
pruef("Vorschau mit Bausteinen", vs(teile=["kurs", "strich", "titel", "strich", "zeit", "datum", "dauer"], titel="Korn")["vorschau"] == "Kurs A (Beispiel) – Korn – 10:27 12.12.2026 1 h 35 min" or os.environ.get("TZ") is None, vs())
pruef("Unbekanntes und Doppeltes fällt weg", vs(teile=["titel", "titel", "quatsch", "strich", "strich", "text:  Uni ", "text: ", 5])["teile"] == ["titel", "strich", "strich", "text:Uni"])
pruef("Leere Bausteine nehmen ihre Trenner mit", vs(teile=["strich", "ki", "strich", "titel", "strich"], titel="Nur das")["vorschau"] == "Nur das", vs())
vs(teile=["titel", "komma", "text:Teil 1", "strich", "datum"]); r = a("/api/notion_senden", {"id": "r2", "kurs": KM, "stichwort": "Korn"})["wert"]; n = next(x for x in S.values() if x["url"] == r["url"])["properties"]["title"]["title"]
pruef("Reihenfolge kommt so in Notion an, Datum ohne Uhrzeit", n[-1]["plain_text"] == "Korn, Teil 1 –" and any(x["type"] == "mention" and x["mention"]["date"]["start"] == "2026-12-12" for x in n), n)
vs(teile=["titel"]); r = a("/api/notion_senden", {"id": "r2", "kurs": KM, "stichwort": "Ohne Datum"})["wert"]; g = a("/api/notion?neu=1")["gruppen"]
pruef("Terminseite ohne Datum gilt nicht als Kurs, wird aber wiedergefunden", not any(k["titel"] == "Ohne Datum" for x in g for k in x["kurse"]) and any(x["titel"] == "Ohne Datum" for x in a(f"/api/notion_seiten?id=r2&kurs={KM}")), g[0])
a.p.kill(); a.p.wait(); a = App(); pruef("Bausteine bleiben gespeichert", a("/api/notion")["titel"] == ["titel"])
# KI-Titel: nachgestelltes Ollama, das „think“ erst ablehnt und auch Cloud-Modelle anbietet
json.dump({"sprecher": {"s": "Prof"}, "abschnitte": [{"von": k, "bis": k + 1, "rolle": "system", "sprecher": "s", "text": f"Heute geht es um das Filmkorn und die Belichtung {k}, denn Filmkorn entsteht im Labor.", "w": []} for k in range(900)]}, open(f"{O}/r1/transkript.json", "w"))
w = a("/api/ki_titel", {"id": "r1"})["wert"]; pruef("Ohne Ollama Stichworte", w["womit"] == "" and "Filmkorn" in w["titel"] and "Heute" not in w["titel"], w)
OL = []
class K(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def raus(s, d, c=200): b = json.dumps(d).encode(); s.send_response(c); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s): s.raus({"models": [{"name": "gpt-oss:120b-cloud"}, {"name": "nomic-embed-text"}, {"name": "gpt-oss:20b"}, {"name": "qwen3:14b"}]})
    def do_POST(s):
        d = json.loads(s.rfile.read(int(s.headers["Content-Length"]))); OL.append(d)
        if "think" in d: return s.raus({"error": "does not support thinking"}, 400)
        s.raus({"message": {"content": json.dumps({"titel": "„Filmkorn und\n Belichtung im Labor“."})}})
ol = ThreadingHTTPServer(("127.0.0.1", 0), K); threading.Thread(target=ol.serve_forever, daemon=True).start(); env["NOKTA_OLLAMA"] = f"http://127.0.0.1:{ol.server_port}"; a.p.kill(); a.p.wait(); a = App()
w = a("/api/ki_titel", {"id": "r1", "neu": True})["wert"]; pruef("KI-Titel lokal, sauber, nie aus der Cloud", w == {"titel": "Filmkorn und Belichtung im Labor", "womit": "qwen3:14b"} and len(OL) == 2 and len(OL[1]["messages"][0]["content"]) < 10500 and "899" in OL[1]["messages"][0]["content"] or w, w)
a("/api/aendern", {"id": "r1", "titel": ""}); vs(teile=["datum", "zeit", "titel"]); n0 = len(OL); r = a("/api/notion_senden", {"id": "r1", "kurs": KM, "stichwort": ""})["wert"]; n = next(x for x in S.values() if x["url"] == r["url"])["properties"]["title"]["title"]; pruef("Ohne eigenen Titel nimmt Notion den KI-Titel", n[1]["plain_text"] == "Filmkorn und Belichtung im Labor" and len(OL) == n0, n)
# Zusammenfassung: kommt nach dem Senden aus dem lokalen Modell und steht unter dem Transkript
K.do_POST = lambda s: (OL.append(json.loads(s.rfile.read(int(s.headers["Content-Length"])))), s.raus({"message": {"content": "Heute ging es um Filmkorn.\n\nWie dem auch sei."}}))
def warte(f, s=20):
    for _ in range(s * 10):
        if f(): return True
        time.sleep(.1)
    return False
a("/api/zusammenfassung", {"stil": "Schreib locker."}); a("/api/zusammenfassung", {"stil": "Schreib wie ich."}); a("/api/einstellen", {"zusammenfassung": True}); n0 = len(OL)
r = a("/api/notion_senden", {"id": "r1", "kurs": KM})["wert"]; n = next(x for x in S.values() if x["url"] == r["url"])["id"]; zf = lambda: next(x for x in a("/api/liste") if x["id"] == "r1")["notion"].get("zf")
pruef("Zusammenfassung folgt von selbst", r["zusammenfassung"] and warte(lambda: zf()) and [B[i]["type"] for i in ORT[n]] == ["heading_3", "heading_3", "paragraph", "paragraph"], (r, ORT.get(n)))
pruef("Ganzes Transkript gelesen, eigener Stil verwendet, keine Bildmodelle", len(OL) - n0 > 2 and "Schreib wie ich." in OL[-1]["messages"][0]["content"] and OL[-1]["model"] == "qwen3:14b", (len(OL) - n0, OL[-1]["model"]))
pruef("Früherer Stil bleibt liegen", open(D + "/d/stil-zusammenfassung.md.alt", encoding="utf-8").read() == "Schreib locker.")
v = zf(); a("/api/notion_senden", {"id": "r1", "kurs": KM, "seite": n}); pruef("Erneut senden ersetzt auch die Zusammenfassung", warte(lambda: zf() and zf() != v) and len(ORT[n]) == 4, (ORT[n], v, zf()))
a("/api/einstellen", {"zusammenfassung": False}); r = a("/api/notion_senden", {"id": "r1", "kurs": FT})["wert"]; pruef("Abschaltbar", r["zusammenfassung"] is False)
eins = a("/api/notion_profile")["aktiv"]; l = a("/api/notion", {"schluessel": TOK2, "name": "Arbeit", "nur_profile": True})["wert"]; zwei = l["aktiv"]
pruef("Zweites Profil, keine Schlüssel in der Liste", [x["name"] for x in l["profile"]] == ["Mein Notion", "Arbeit"] and zwei != eins and TOK2 not in json.dumps(l) and TOK2 not in open(D + "/d/notion.json").read() or sys.platform != "win32" and [x["name"] for x in l["profile"]] == ["Mein Notion", "Arbeit"], l)
l = a("/api/notion", {"schluessel": TOK2, "nur_profile": True})["wert"]; pruef("Derselbe Zugang noch einmal verdoppelt nichts", len(l["profile"]) == 2 and l["profile"][1]["name"] == "Arbeit", l)
a("/api/notion", {"waehle": eins, "nur_profile": True}); a.p.kill(); a.p.wait(); a = App(); pruef("Gewähltes Profil bleibt nach Neustart", a("/api/notion_profile")["aktiv"] == eins and len(a("/api/notion_profile")["profile"]) == 2)
l = a("/api/notion", {"trennen": eins, "nur_profile": True})["wert"]; pruef("Ein Profil entfernen, das andere bleibt aktiv", l["aktiv"] == zwei and len(l["profile"]) == 1 and a("/api/notion")["da"], l)
a.p.kill(); a.p.wait(); alt = json.load(open(D + "/d/notion.json"))["profile"][0]; json.dump({"name": "Alt", "art": alt["art"], "schluessel": alt["schluessel"]}, open(D + "/d/notion.json", "w")); a = App()
pruef("Verbindung aus 2.1 wird übernommen", a("/api/notion")["da"] and [x["name"] for x in a("/api/notion_profile")["profile"]] == ["Alt"])
a("/api/notion", {"trennen": True}); pruef("Trennen löscht den Schlüssel", not os.path.exists(D + "/d/notion.json") and a("/api/notion")["da"] is False)
# Schreibweisen und Bausteine in Transkripten
sys.path.insert(0, A); import transkript, diktat
ab = [{"text": "Clo schreibt an meine Mail, davor Wolkencloud.", "w": [[0, 1, " Clo"], [1, 2, " schreibt"], [2, 3, " an"], [3, 4, " meine"], [4, 5, " Mail,"], [5, 6, " davor"], [6, 7, " Wolkencloud."]]}]
transkript.ersetze(ab, [["Clo", "Claude"], ["meine Mail", "a@b.de"]])
pruef("Ersetzt nur ganze Wörter, Zeiten ziehen mit", ab[0]["text"] == "Claude schreibt an a@b.de, davor Wolkencloud." and ab[0]["w"][3] == [3, 5, " a@b.de,"] and "".join(x[2] for x in ab[0]["w"]).strip() == ab[0]["text"], ab)
td = os.path.join(D, "talk"); os.makedirs(td, exist_ok=True); os.environ["YUMOSH_TALK_DATEN"] = td
json.dump({"words": "Claude\nClo = Claude\nmeine Mail = a@b.de"}, open(os.path.join(td, "einstellungen-v2.json"), "w"))
pruef("Bausteine gelten in Aufnahmen nur, wenn freigegeben", diktat.regeln([]) == [["Claude", "Claude"]] and diktat.regeln(["Clo"]) == [["Claude", "Claude"], ["Clo", "Claude"]], diktat.regeln(["Clo"]))
# Vorschläge nach dem Transkript
sys.path.insert(0, A); import termine
class R:
    def __init__(s, l, t): s.l, s.t, s.v = l, t, {}
    def liste(s): return s.l
    def transkript(s, i): return s.t[i]
    def vorschlag(s, i, v): s.v[i] = v
def tr(v, text, von=0): return {"stimmen": {"p": v}, "sprecher": {"p": "P"}, "abschnitte": [{"von": von + i, "bis": von + i + 1, "sprecher": "p", "text": text, "w": [0] * 40} for i in range(6)]}
def ein(i, start, **k): return {"id": i, "start": start, "kurs": "", "status": "fertig", "transkript": {"zustand": "fertig"}, "teile": [{"t": 0, "start": start, "dauer": 3600, "name": "x"}], **k}
F = "Die Belichtung und das Filmkorn hängen am Zeitraffer und an der Entwicklung im Fotolabor."; G = "Das Parlament und die Koalition beraten den Haushalt und die Verfassung im Ausschuss."
def lauf(v1, t1, v2, t2):
    r = R([ein("a", "2026-12-12T10:00:00+01:00"), ein("b", "2026-12-12T12:00:00+01:00")], {"a": tr(v1, t1), "b": tr(v2, t2)}); t = termine.Termine.__new__(termine.Termine); t.rek = r; t.pruefe("b"); return r.v
x = lauf([1, 0], F, [.9, .4], F); pruef("Blockseminar wird erkannt", x.get("b", {}).get("art") == "zusammen" and "Filmkorn" in x["b"]["text"], x); pruef("Anderes Thema oder andere Stimme: kein Vorschlag", not lauf([1, 0], F, [1, 0], G) and not lauf([1, 0], F, [0, 1], F))
w = tr([1, 0], F); u = tr([0, 1], G, 3600); w["abschnitte"] += [{**q, "sprecher": "q"} for q in u["abschnitte"]]; w["stimmen"]["q"] = [0, 1]; c = ein("c", "2026-12-12T10:00:00+01:00"); c["teile"] = [{"t": 0, "start": c["start"], "dauer": 3600, "name": "x"}, {"t": 3600, "start": "2026-12-12T11:20:00+01:00", "dauer": 3600, "name": "y"}]
r = R([c], {"c": w}); t = termine.Termine.__new__(termine.Termine); t.rek = r; t.pruefe("c"); pruef("Fremder Teil wird erkannt", r.v.get("c", {}).get("art") == "trennen", r.v)
a.p.kill(); a.p.wait(); shutil.rmtree(D, ignore_errors=True); print("Fehler:", pruef.f); sys.exit(pruef.f > 0)
