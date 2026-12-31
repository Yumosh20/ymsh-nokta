"""Handy-App auf einem laufenden Emulator gegen das echte PC-Programm. Erwartet fertig/test.apk und adb."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback, urllib.request
import websocket
W = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PA = "de.yumosh.nokta"; P = os.path.join(W, "protokoll"); os.makedirs(P, exist_ok=True)
f = 0; z_ = open(P + "/ergebnis.txt", "w", encoding="utf-8")
def pruef(n, ok, z=""):
    global f; t = f"{'OK  ' if ok else 'FEHL'} {n} {'' if ok else z}"; print(t, flush=True); z_.write(t + "\n"); z_.flush(); f += not ok
def adb(*a, roh=False, **k):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=120, **k); return r.stdout if roh else (r.stdout + r.stderr).decode(errors="replace").strip()
sh = lambda c: adb("shell", c)
def warte(g, s=20, t=.3):
    e = time.time() + s
    while time.time() < e:
        try:
            r = g()
            if r: return r
        except Exception: pass
        time.sleep(t)
def bild(n): open(f"{P}/{n}.png", "wb").write(adb("exec-out", "screencap", "-p", roh=True))
class Seite:
    """Spricht über die Entwicklerschnittstelle mit der Oberfläche in der App."""
    def __init__(s):
        s.ws = None; s.n = 0; assert warte(s._verbinde, 40), "Oberfläche nicht erreichbar"
    def _verbinde(s):
        pid = sh(f"pidof {PA}").split()[0]; adb("forward", "tcp:9333", f"localabstract:webview_devtools_remote_{pid}")
        l = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json", timeout=3)); u = next(x for x in l if "index.html" in x["url"])
        s.ws = websocket.create_connection(u["webSocketDebuggerUrl"], timeout=15, suppress_origin=True); return s("typeof stand==='object'&&!!stand")
    def __call__(s, js):
        s.n += 1; s.ws.send(json.dumps({"id": s.n, "method": "Runtime.evaluate", "params": {"expression": js, "returnByValue": True, "awaitPromise": True}}))
        while True:
            r = json.loads(s.ws.recv())
            if r.get("id") == s.n:
                if "exceptionDetails" in r["result"]: raise RuntimeError(r["result"]["exceptionDetails"])
                return r["result"]["result"].get("value")
def start(): sh(f"am start -W -n {PA}/.MainActivity"); return Seite()
# ----- PC-Programm mit nachgebildeten Geräten -----
D = tempfile.mkdtemp(); O = D + "/aufnahmen"; os.makedirs(D + "/d"); json.dump({"ordner": O, "auto_transkript": False, "hinweis_gelesen": True}, open(D + "/d/einstellungen.json", "w"))
env = dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1", MITSCHRIFT_HANDY_IP="10.0.2.2")
def pc():
    global p, basis, k; p = subprocess.Popen([sys.executable, W + "/app/main.py"], env=env, stdout=subprocess.PIPE, text=True); basis, k = p.stdout.readline().strip().split("/?k=")
def api(w, d=None):
    r = urllib.request.Request(basis + "/api/" + w, None if d is None else json.dumps(d).encode(), {"X-Mitschrift": k, "Content-Type": "application/json"}); return json.load(urllib.request.urlopen(r, timeout=20))
handys = lambda: [m for m in api("liste") if m.get("handy")]
def ablauf():
    v = sh("getprop ro.build.version.sdk"); print("Android", v); pruef("Installieren", "Success" in adb("install", "-r", "-g", W + "/fertig/test.apk"))
    s = start(); time.sleep(2); bild("1_hinweis"); pruef("Hinweis beim ersten Start", not s("$('b_recht').hidden")); s("$('rechtok').click()"); time.sleep(1); bild("2_start")
    s("$('kurs').value='Medien (SL/PL)';$('titel').value='Erste';$('rec').click()"); pruef("Aufnahme läuft", warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>1"), 15), s("JSON.stringify(stand)")); bild("3_aufnahme")
    d = sh(f"dumpsys activity services {PA}"); pruef("Läuft als Dienst im Vordergrund", "isForeground=true" in d)
    n = sh("dumpsys notification --noredact"); pruef("Benachrichtigung mit Stopp und Pause", PA in n and "Stopp" in n and "Pause" in n)
    sh("input keyevent KEYCODE_HOME"); sh("input keyevent KEYCODE_SLEEP"); time.sleep(12); sh("input keyevent KEYCODE_WAKEUP"); sh("wm dismiss-keyguard"); s = start()
    t = s("stand.aufnahme&&stand.aufnahme.zeit"); pruef("Läuft bei ausgeschaltetem Bildschirm weiter", t and t > 12, t)
    s("$('pause').click()"); time.sleep(1); a = s("stand.aufnahme.zeit"); time.sleep(3); b = s("stand.aufnahme.zeit"); pruef("Pause hält die Zeit an", abs(a - b) < .2, (a, b)); s("$('pause').click()"); time.sleep(2)
    s("$('rec').click()"); m = warte(lambda: s("stand.aufnahme?null:liste.find(m=>m.titel==='Erste'&&m.status==='fertig')"), 15); pruef("Gespeichert, Dauer ohne Pause", m and abs(m["dauer"] - b) < 4, (m, b)); pruef("Größe passt zu rund 14 MB je Stunde", m and m["groesse"] / max(1, m["dauer"]) * 3600 < 20e6, m); bild("4_liste")
    s(f"rufe('spiele',{{id:'{m['id']}'}})"); pruef("Abspielen auf dem Handy", warte(lambda: s("stand.spieler.an&&stand.spieler.t>.5"), 10), s("JSON.stringify([stand.spieler,stand.meldungen])")); s(f"rufe('spiele',{{id:'{m['id']}'}})")
    w_ = s(f"rufe('welle',{{id:'{m['id']}'}})"); pruef("Wellenform mitgeschrieben", w_["fertig"] and abs(len(w_["werte"]) - m["dauer"] * 10) < 12, (w_["fertig"], len(w_["werte"]), m["dauer"]))
    s("oeffne(liste[0])"); time.sleep(1); bild("4b_welle"); s("zurueck()"); s(f"rufe('erledigt',{{ids:['{m['id']}'],an:true}})"); time.sleep(1); pruef("Schon erledigt merkt sich die App", s("liste[0].erledigt===true&&sichtbar().length===0")); s(f"rufe('erledigt',{{ids:['{m['id']}'],an:false}})")
    # Echte Finger: Android liefert die Lage des Fensters, darunter die Zeile aus der Seite
    f_ = re.search(r"WebView\{[^}]*\s(\d+),(\d+)-", sh(f"dumpsys activity {PA}")); time.sleep(.6); q = s("(()=>{document.querySelector('.eintrag').scrollIntoView({block:'center'});const r=document.querySelector('.eintrag').getBoundingClientRect(),p=devicePixelRatio;return [r.left*p,r.top*p,r.width*p,r.height*p]})()"); x = int(q[0] + q[2] / 3); y = int(q[1] + q[3] / 2 + (int(f_[2]) if f_ else 0))
    sh(f"input swipe {x} {y} {x + 420} {y + 4} 350"); time.sleep(1.2); bild("4c_gewischt"); pruef("Mit dem Finger nach rechts: schon erledigt", s("liste[0].erledigt===true"), (f_ and f_[0], q, x, y)); s("$('t_erl').click()"); time.sleep(.6); sh(f"input swipe {x} {y} {x + 420} {y + 4} 350"); time.sleep(1.2); pruef("Und wieder zurück", s("liste[0].erledigt===false")); s("$('t_neu').click()"); time.sleep(.6)
    sh(f"input swipe {x + 420} {y} {x} {y + 4} 350"); time.sleep(1); bild("4d_name"); pruef("Nach links: Umbenennen", not s("$('b_name').hidden")); s("zurueck()"); time.sleep(.5); sh(f"input swipe {x} {y} {x} {y} 900"); time.sleep(.6); bild("4e_auswahl"); pruef("Gedrückt halten wählt aus", s("gewaehlt.size===1&&$('b_aufnahme').hidden")); s("zurueck()"); time.sleep(.4)
    pruef("Mikrofone und Apps lesbar", len(s("rufe('mikrofone')")) > 0 and len(s("rufe('apps')")) > 2, s("JSON.stringify([rufe('mikrofone'),rufe('apps').length])"))
    for x in (3, 8, 25):      # Wie viel Ton fehlt gegenüber der Uhr?
        s("$('titel').value='Dauer';$('rec').click()"); warte(lambda: s(f"stand.aufnahme&&stand.aufnahme.zeit>{x}"), x + 15, .05); t = s("(()=>{const t=rufe('stand').aufnahme.zeit;$('rec').click();return t})()")
        m2 = warte(lambda: s("stand.aufnahme?null:liste.find(m=>m.titel==='Dauer'&&m.status==='fertig')"), 15); pruef(f"Nichts fehlt nach {x} s", m2 and -.3 < m2["dauer"] - t < 3, (m2 and m2["dauer"], t)); z_.write(f"     Uhr {t} Datei {m2 and m2['dauer']} {m2 and m2['ereignisse']}\n"); s(f"rufe('loeschen',{{id:'{m2['id']}'}})"); time.sleep(1)
    # Der Encoder gehört Android. Stirbt sein Dienst, muss die Aufnahme trotzdem weiterlaufen
    s("$('titel').value='Codec';$('rec').click()"); warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>4"), 20); v_ = sh("pidof media.swcodec"); sh("su 0 pkill -9 -f media.swcodec"); time.sleep(8); t = s("rufe('stand').aufnahme?.zeit"); n_ = sh("pidof media.swcodec"); s("stand.aufnahme&&$('rec').click()")
    m2 = warte(lambda: s("stand.aufnahme?null:liste.find(m=>m.titel==='Codec'&&m.status==='fertig')"), 15); pruef("Encoder von Android stirbt: Aufnahme läuft weiter", v_ != n_ and t and t > 10 and m2 and -.8 < m2["dauer"] - t < 3, (v_, n_, t, m2, s("JSON.stringify(stand)"))); m2 and s(f"rufe('loeschen',{{id:'{m2['id']}'}})"); time.sleep(1)
    for x in (3, 12):         # App ganz einfrieren, wie bei schwerer Last: kurz fängt der Puffer ab, lang wird mit Stille gefüllt
        s("$('titel').value='Frost';$('rec').click()"); warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>4"), 20); pid = sh(f"pidof {PA}").split()[0]; t0 = time.time(); a = s("rufe('stand').aufnahme.zeit")
        sh(f"run-as {PA} kill -STOP {pid}"); time.sleep(x); sh(f"run-as {PA} kill -CONT {pid}"); time.sleep(4); b = s("rufe('stand').aufnahme.zeit"); u = time.time() - t0; s("$('rec').click()")
        m2 = warte(lambda: s("stand.aufnahme?null:liste.find(m=>m.titel==='Frost'&&m.status==='fertig')"), 20); pruef(f"{x} s eingefroren: Zeit bleibt richtig", m2 and -.8 < m2["dauer"] - a - u < 2.5, (a, b, u, m2)); z_.write(f"     Uhr {u:.1f} Aufnahme {b - a:.1f} {m2 and m2['ereignisse']}\n"); s(f"rufe('loeschen',{{id:'{m2['id']}'}})"); time.sleep(1)
    # Koppeln und übertragen
    pc(); link = api("handy", {"koppeln": True})["wert"]["koppeln"]["adresse"]
    sh(f"am start -W -a android.intent.action.VIEW -d 'yumoshnokta://koppeln?d={link.split('#')[1]}' {PA}"); s = Seite(); pruef("Fragt vor dem Verbinden", warte(lambda: not s("$('b_koppeln').hidden"), 8)); time.sleep(.5); bild("5_koppeln"); pruef("Vor der Zusage nicht verbunden", not api("handy")["geraete"])
    s("$('kja').click()"); pruef("Gekoppelt", warte(lambda: api("handy")["geraete"], 20), s("JSON.stringify(stand)"))
    l = warte(handys, 40); pruef("Aufnahme kommt am Rechner an", l and l[0]["titel"] == "Erste" and l[0]["kurs"] == "Medien (SL/PL)" and abs(l[0]["dauer"] - m["dauer"]) < .5 and l[0]["status"] == "fertig", (l, s("JSON.stringify(stand)")))
    pruef("Handy löscht danach die Datei", warte(lambda: s("liste.find(m=>m.titel==='Erste').status") == "gesendet", 15) and ".ogg" not in sh(f"run-as {PA} ls files/aufnahmen"), sh(f"run-as {PA} ls -la files/aufnahmen")); time.sleep(1); bild("6_uebertragen")
    i_ = s("liste.find(m=>m.titel==='Erste').id"); s(f"rufe('aendern',{{id:'{i_}',titel:'Erste neu',kurs:'Anderer Kurs'}})"); pruef("Umbenennen nach dem Übertragen kommt am Rechner an", warte(lambda: any(m["titel"] == "Erste neu" and m["kurs"] == "Anderer Kurs" for m in handys()), 25) and warte(lambda: s("liste.find(m=>m.titel==='Erste neu').geaendert===false"), 10), handys())
    pruef("Kurse vom Rechner", warte(lambda: "kurse" in s("rufe('pckurse')"), 10), s("JSON.stringify(rufe('pckurse'))"))
    # Verbindung wird wiederverwendet: eine große Datei in Stücken darf nicht je Stück neu verbinden
    q = D + "/Stimme 261104_120000.wav"; subprocess.run([sys.executable, "-c", "import wave,sys\nw=wave.open(sys.argv[1],'wb');w.setnchannels(1);w.setsampwidth(2);w.setframerate(44100)\nw.writeframes(bytes(range(256))*47000);w.close()", q], check=True)
    vorher = len(handys()); vor = api("handy")["verbindungen"]; gross = os.path.getsize(q); adb("push", q, "/sdcard/Music/gross.wav"); sh("content call --uri content://media --method scan_volume --arg external_primary")
    i = warte(lambda: re.search(r"_id=(\d+), _display_name=gross\.wav", sh("content query --uri content://media/external/audio/media --projection _id:_display_name")), 25)
    if i:
        t0 = time.time(); sh(f"am start -W -a android.intent.action.SEND -d content://media/external/audio/media/{i[1]} -t audio/wav --eu android.intent.extra.STREAM content://media/external/audio/media/{i[1]} --grant-read-uri-permission -n {PA}/.MainActivity"); s = Seite()
        ok = warte(lambda: len(handys()) == vorher + 1, 90); neu = api("handy")["verbindungen"] - vor; st = gross // (1 << 20) + 1; print(f"MESSUNG {gross} Byte in {st} Stücken, {neu} neue Verbindungen, {time.time() - t0:.1f} s", flush=True)
        pruef("Große Datei nutzt die Verbindung weiter", ok and neu <= 4 and st >= 10, (ok, neu, st, s("JSON.stringify(stand)")))
    else:
        pruef("Große Testdatei im Medienspeicher", False)
    # Ohne QR-Code: suchen, Zahl vergleichen, beide bestätigen
    s("rufe('trennen')"); api("handy", {"trennen": api("handy")["geraete"][0]["id"]}); api("handy", {"koppeln": True, "name": "Studio PC"}); s("$('lage').click()")
    s("rufe('suche',{auch:'10.0.2.2'})"); r = warte(lambda: s("stand.rechner.length&&stand.rechner"), 10); pruef("Findet den Rechner mit Namen", r and r[0]["name"] == "Studio PC", r)
    s("zuletztGesucht=1e15"); s("rufe('paare',stand.rechner[0])"); n = warte(lambda: s("stand.anfrage&&stand.anfrage.zahl"), 15); a = warte(lambda: api("handy")["anfrage"], 10); pruef("Dieselbe Zahl auf beiden", n and a and n == a["zahl"], (n, a, s("JSON.stringify(stand)"))); time.sleep(.5); bild("5b_zahl")
    s("$('zja').click()"); time.sleep(2); pruef("Wartet auf den Rechner", not api("handy")["geraete"] and s("stand.anfrage&&stand.anfrage.wartet")); api("handy", {"zusagen": a["nr"]}); pruef("Ohne QR-Code gekoppelt", warte(lambda: s("stand.pc&&stand.pc.name==='Studio PC'&&!stand.anfrage"), 20), s("JSON.stringify(stand)"))
    # Rechner aus, aufnehmen, Rechner kommt wieder
    p.kill(); p.wait(); s("$('titel').value='Zweite';$('rec').click()"); warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>4"), 15); s("$('rec').click()"); pruef("Ohne Rechner bleibt sie auf dem Handy", warte(lambda: s("stand.pc.fehler&&!stand.pc.sucht&&liste.some(m=>m.titel==='Zweite'&&m.status==='fertig')"), 30), s("JSON.stringify(stand)")); time.sleep(.6); bild("7_wartet")
    pc(); s("$('lage').click()"); pruef("Geht nach, sobald der Rechner da ist", warte(lambda: any(m["titel"] == "Zweite" for m in handys()), 40))
    # Hart abgeschossen
    s("$('titel').value='Absturz';$('rec').click()"); warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>8"), 20); sh(f"am force-stop {PA}"); time.sleep(1); s = start(); r = warte(lambda: next((m for m in handys() if m["titel"] == "Absturz"), None), 40); pruef("Nach Absturz gerettet und übertragen", r and r["dauer"] > 5, (r, s("JSON.stringify(liste)")))
    # Teilen aus anderer App
    import av, numpy as np
    q = D + "/Stimme 261105_140000.m4a"
    with av.open(q, "w") as c:
        st = c.add_stream("aac", rate=44100); fr = av.AudioFrame.from_ndarray((.3 * np.sin(np.arange(44100 * 9) / 20)).astype("f4")[None], format="fltp", layout="mono"); fr.sample_rate = 44100
        for x in av.AudioResampler(format="fltp", layout="stereo", rate=44100, frame_size=1024).resample(fr):
            for y in st.encode(x): c.mux(y)
        for y in st.encode(None): c.mux(y)
    adb("push", q, "/sdcard/Music/Stimme 261105_140000.m4a"); sh("content call --uri content://media --method scan_volume --arg external_primary"); sh("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d 'file:///sdcard/Music/Stimme%20261105_140000.m4a'")
    i = warte(lambda: re.search(r"_id=(\d+), _display_name=Stimme", sh("content query --uri content://media/external/audio/media --projection _id:_display_name")), 25); pruef("Testdatei im Medienspeicher", i)
    if i:
        sh(f"am start -W -a android.intent.action.SEND -d content://media/external/audio/media/{i[1]} -t audio/mp4 --eu android.intent.extra.STREAM content://media/external/audio/media/{i[1]} --grant-read-uri-permission -n {PA}/.MainActivity"); s = Seite()
        r = warte(lambda: next((m for m in handys() if "Stimme" in m["importiert"]), None), 40); pruef("Geteilte Datei kommt mit richtigem Datum an", r and r["start"].startswith("2026-11-05T14:00") and abs(r["dauer"] - 9) < .3 and r["titel"] == "", (r, s("JSON.stringify([stand,liste])"))); bild("8_geteilt")
        n0 = s("liste.length"); s("rufe('einstellen',{loeschen:false})"); sh(f"am start -W -a android.intent.action.SEND -d content://media/external/audio/media/{i[1]} -t audio/mp4 --eu android.intent.extra.STREAM content://media/external/audio/media/{i[1]} --grant-read-uri-permission -n {PA}/.MainActivity"); s = Seite(); x_ = "liste.find(m=>(m.name||'').includes('Stimme'))"
        pruef("Noch einmal geteilt: kein zweiter Eintrag, nichts geht von selbst raus", warte(lambda: s(x_ + ".da"), 15) and time.sleep(3) is None and s("liste.length") == n0 and s(x_ + ".status") == "gesendet", s("JSON.stringify([stand.meldungen,liste])"))
        w_ = warte(lambda: (lambda w: w if w["fertig"] else None)(s(f"rufe('welle',{{id:{x_}.id}})")), 20, .5); pruef("Wellenform fremder Datei", w_ and 80 < len(w_["werte"]) < 100 and 40 < sorted(w_["werte"])[len(w_["werte"]) // 2] < 90, w_)
        s(f"rufe('senden',{{ids:[{x_}.id]}})"); pruef("Von Hand noch einmal: liegt schon dort", warte(lambda: s("stand.meldungen.some(m=>m.text.includes('Liegt schon'))"), 20), s("JSON.stringify(stand)")); b_ = next(m for m in handys() if "Stimme" in m["importiert"]); shutil.rmtree(next(r_ for r_, _, f_ in os.walk(O) if "aufnahme.json" in f_ and json.load(open(r_ + "/aufnahme.json"))["id"] == b_["id"]))
        s(f"rufe('senden',{{ids:[{x_}.id]}})"); pruef("Am Rechner gelöscht und von Hand gesendet: wieder da", warte(lambda: any("Stimme" in m["importiert"] for m in handys()), 40)); s("rufe('einstellen',{loeschen:true})")
    # Update über den Rechner, der es von einem nachgebauten GitHub holt
    import hashlib, http.server
    neu_ = open(W + "/fertig/test-neu.apk", "rb").read(); anf = []
    class G(http.server.BaseHTTPRequestHandler):
        def log_message(s, *a): pass
        def do_GET(s):
            anf.append((s.path, s.headers.get("Authorization"))); u = f"http://{s.headers['Host']}"; w = "/Yumosh20/ymsh-nokta/releases"
            if s.path == "/datei": b, c, k = neu_, 200, {}
            elif s.path == w + "/latest/download/version.json": b, c, k = json.dumps({"version": "99.0.0", "dateien": {"yumosh-Nokta.apk": {"groesse": len(neu_), "sha256": hashlib.sha256(neu_).hexdigest()}}}).encode(), 200, {}
            elif s.path == w + "/download/v99.0.0/yumosh-Nokta.apk": b, c, k = b"", 302, {"Location": u + "/datei"}
            else: b, c, k = b"{}", 404, {}
            s.send_response(c); [s.send_header(*x) for x in k.items()]; s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    gh = http.server.ThreadingHTTPServer(("0.0.0.0", 0), G); threading.Thread(target=gh.serve_forever, daemon=True).start(); env["NOKTA_GITHUB"] = f"http://127.0.0.1:{gh.server_port}"; p.kill(); p.wait(); pc()
    s = start(); s("rufe('update_suchen')"); pruef("Handy erfährt das Update vom Rechner", warte(lambda: s("stand.update.neu") == "99.0.0", 40), s("JSON.stringify(stand.update)"))
    s(f"rufe('update_basis',{{basis:'http://10.0.2.2:{gh.server_port}'}})"); s("rufe('update_suchen')"); pruef("Handy findet das Update direkt", warte(lambda: s("stand.update.neu") == "99.0.0", 20), s("JSON.stringify(stand.update)")); s("$('auf').click();$('w_update').click()"); time.sleep(1); bild("13_update")
    # Teilen nach außen, Zurück, Drehen, Größe
    # Gedrückt halten und weiterziehen, mit echten Fingern
    s = start(); s("for(let i=0;i<4;i++)zurueck();auswahlAus();bereich='neu';baue();$('meldungen').replaceChildren();$('liste').scrollTop=0"); time.sleep(.6); pruef("Kein Blatt mehr im Weg", s("$('vorhang').hidden"))
    lage = lambda i: s(f"(()=>{{const r=document.querySelectorAll('.eintrag')[{i}].getBoundingClientRect(),p=devicePixelRatio;return [(r.left+40)*p,(r.top+r.height/2)*p]}})()")
    f_ = re.search(r"WebView\{[^}]*\s(\d+),(\d+)-", sh(f"dumpsys activity {PA}")); dy = int(f_[2]) if f_ else 0; (x, y0), (_, y2) = lage(0), lage(2)
    sh(f"input motionevent DOWN {int(x)} {int(y0) + dy}"); time.sleep(.9)
    for i in range(1, 7): sh(f"input motionevent MOVE {int(x)} {int(y0 + (y2 - y0) * i / 6) + dy}")
    time.sleep(.4); bild("8b_gezogen"); sh(f"input motionevent UP {int(x)} {int(y2) + dy}"); time.sleep(.5); pruef("Halten und ziehen wählt mehrere", s("gewaehlt.size>=3&&$('b_aufnahme').hidden"), s("[gewaehlt.size,sichtbar().length]")); s("auswahlAus()")
    # QR-Scanner: öffnet die Kamera, und der Leser versteht den Code des Rechners
    sh(f"pm grant {PA} android.permission.CAMERA"); s("rufe('scannen')"); time.sleep(4); bild("8c_scanner"); w_ = sh("dumpsys activity activities"); pruef("Scanner geht auf", re.search(r"(topResumedActivity|ResumedActivity).*\.Scanner", w_)); sh("input keyevent KEYCODE_BACK"); time.sleep(1.5)
    s = start(); import segno, io, base64 as b64_; adresse = api("handy", {"koppeln": True})["wert"]["koppeln"]["adresse"]
    zeilen = list(segno.make(adresse, error="m").matrix_iter(scale=6, border=4)); w, hoch = len(zeilen[0]), len(zeilen)
    grau = bytes(20 if px else 235 for z in zeilen for px in z)
    gelesen = s(f"rufe('qrtest',{{bild:'{b64_.b64encode(grau).decode()}',w:{w},h:{hoch}}})"); pruef("Liest den Verbindungscode", gelesen == adresse, (gelesen, adresse)); api("handy", {"koppeln": False})
    s("$('titel').value='Teilen';rufe('trennen');$('rec').click()"); warte(lambda: s("stand.aufnahme&&stand.aufnahme.zeit>3"), 15); s("$('rec').click()"); m = warte(lambda: s("stand.aufnahme?null:liste.find(m=>m.titel==='Teilen')"), 10); s(f"rufe('teilen',{{id:'{m['id']}'}})"); time.sleep(3); bild("9_teilen"); w_ = sh("dumpsys activity activities"); pruef("Teilen-Auswahl erscheint", "Chooser" in w_ or "Resolver" in w_); sh("input keyevent KEYCODE_BACK"); time.sleep(1)
    s = start(); s("$('auf').click()"); time.sleep(1); bild("10_wahl"); sh("input keyevent KEYCODE_BACK"); time.sleep(1); pruef("Zurück schließt das Blatt", s("$('b_wahl').hidden")); s("setzeGroesse(150)"); time.sleep(.8); bild("11_gross"); s("setzeGroesse(100)")
    s("$('titel').value='Drehen';$('rec').click()"); time.sleep(2); sh("settings put system accelerometer_rotation 0; settings put system user_rotation 1"); time.sleep(3); bild("12_quer"); pruef("Drehen stört die Aufnahme nicht", s("stand.aufnahme&&stand.aufnahme.zeit>3")); s("$('rec').click()"); sh("settings put system user_rotation 0"); time.sleep(2)
    n = len(handys()); pruef("Nichts doppelt am Rechner", len({m["handy"] for m in handys()}) == n == 5, n)
    # Wirklich einspielen, Android fragt nach
    sh(f"appops set {PA} REQUEST_INSTALL_PACKAGES allow"); s = start(); warte(lambda: s("!!stand.update.neu&&!stand.update.lauf"), 30); s("rufe('update')"); knopf_ = None
    for _ in range(25):
        time.sleep(1); sh("uiautomator dump /sdcard/u.xml"); x_ = sh("cat /sdcard/u.xml"); knopf_ = re.search(r'text="(?:Update|UPDATE|Install|INSTALL)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x_)
        if knopf_: break
    bild("14_android_fragt"); pruef("Android fragt vor dem Installieren", knopf_, x_[:1500])
    if knopf_: a_, b_, c_, d_ = map(int, knopf_.groups()); sh(f"input tap {(a_ + c_) // 2} {(b_ + d_) // 2}")
    pruef("Update ist eingespielt", warte(lambda: "versionCode=990000" in sh(f"dumpsys package {PA} | grep versionCode"), 40), sh(f"dumpsys package {PA} | grep versionCode")); pruef("Nirgends ein Schlüssel", all(k_ is None for _, k_ in anf), anf[-5:])
    s = start(); pruef("Aufnahmen und Kopplung sind nach dem Update noch da", s("liste.length") > 3 and s("stand.version") == "99.0.0", s("JSON.stringify(stand)"))
    l_ = adb("logcat", "-d", "-b", "crash"); pruef("Kein Absturz protokolliert", l_.count(PA) == 0, l_[:3000])
try:
    ablauf()
except Exception:
    pruef("Ablauf", False, traceback.format_exc()); bild("fehler")
open(P + "/logcat.txt", "w").write("\n".join(x for x in adb("logcat", "-d").splitlines() if re.search(r"nokta|AndroidRuntime|MediaRecorder|chromium|ForegroundService", x, re.I))[-300000:])
for x in ("import.log", "quellen.log"):
    if os.path.exists(D + "/d/" + x): shutil.copy(D + "/d/" + x, P)
try: p.kill()
except NameError: pass
print("Fehler:", f); z_.write(f"Fehler: {f}\n"); z_.close(); sys.exit(f > 0)
