"""Aufnahme sofort nach Moduswechsel starten, dann Absturz. Jede Spur muss Ton haben."""
import os, sys
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t_app.py")).read().split("a = App()")[0]
exec(compile(src.replace("__file__", repr(os.path.abspath(__file__))), "x", "exec"))
for i in range(N):
    a = App(); a("/api/einstellen", {"spur_weg": "mikrofon"}); a("/api/stand?pegel=1"); time.sleep([4.05, 4.2, .5, 0][i % 4])
    a("/api/einstellen", {"mikrofon_an": True}); a("/api/start", {"titel": "x"}); time.sleep(5)
    s = a("/api/stand"); n = s["aufnahme"]["id"]; q = {k: (v["zustand"], v["text"]) for k, v in s["quellen"].items()}
    a.p.kill(); a.p.wait(); g = {f: os.path.getsize(f"{O}/{n}/{f}") for f in os.listdir(f"{O}/{n}")}
    pruef(f"Kaltstart {i}", all(v > 200000 for f, v in g.items() if f.endswith("wav")), (q, g))
shutil.rmtree(D, ignore_errors=True); sys.exit(pruef.f > 0)
