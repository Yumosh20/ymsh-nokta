"""Pegelabschaltung und Aufnahmestart im selben Moment; dazu: verschwundene Quelle kommt von selbst zurück."""
import os, sys, tempfile, time
D = tempfile.mkdtemp(); os.environ.update(MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", HOME=D)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import rekorder
r = rekorder.Rekorder(); f = 0
r.stand(True); time.sleep(1)
with r.l:
    r.zuletzt = time.monotonic() - 60; time.sleep(.6); r.start()   # Taktgeber wartet jetzt an der Sperre
time.sleep(2); ok = set(r.quellen) == {"mikrofon", "system"}; f += not ok; print("OK  " if ok else "FEHL", "Start trifft Abschaltung", list(r.quellen))
for q in list(r.quellen.values()): q.stopp()
r.quellen.clear(); time.sleep(3)
ok = set(r.quellen) == {"mikrofon", "system"} and all(q.spur for q in r.quellen.values()); f += not ok; print("OK  " if ok else "FEHL", "Selbstheilung", list(r.quellen))
r.stopp(); time.sleep(1.5); m = r.liste()[0]; ok = m["status"] == "fertig" and all(s["anteil"] > .5 for s in m["spuren"]); f += not ok; print("OK  " if ok else "FEHL", "Ton vorhanden", [s["anteil"] for s in m["spuren"]])
os._exit(f > 0)
