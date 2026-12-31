"""Dauerlauf: Aufnahme über N Minuten, misst Speicher und Prozessorlast."""
import sys, os, time, json
sys.argv, N = [sys.argv[0]], float(sys.argv[1])
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py")).read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
import psutil
a = App(); P = psutil.Process(a.p.pid)
a("/api/einstellen", {"modus": "meeting", "mikrofon": {"art": "mikrofon", "id": "", "rate": 44100, "drift": 120}, "system": {"rolle": "system", "quelle": {"art": "ausgabe", "id": "", "drift": -80, "freq": 1000, "luecke": [60, 200]}}})
a("/api/start", {}); t = time.time(); r0 = None
while time.time() - t < N * 60:
    a("/api/stand?pegel=1"); time.sleep(.5)
    if r0 is None and time.time() - t > 60: r0 = P.memory_info().rss
i = a("/api/stopp", {})["wert"]; r1 = P.memory_info().rss; c = P.cpu_times()
while (m := next(x for x in a("/api/liste") if x["id"] == i))["status"] == "verarbeitung": time.sleep(1)
print("Dauer", m["dauer"], "Status", m["status"], "Speicher MB", r0 >> 20, "->", r1 >> 20, "CPU %", round((c.user + c.system) / (N * 60) * 100, 1), "Ereignisse", m["ereignisse"], [s["dauer"] for s in m["spuren"]])
a.p.kill(); shutil.rmtree(D, ignore_errors=True)
