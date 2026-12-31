"""Startet die Tests nacheinander mit Zeitgrenze, Ausgaben landen im angegebenen Ordner."""
import os, signal, subprocess, sys
H, P, f = os.path.dirname(os.path.abspath(__file__)), sys.argv[1], 0
for t, *a in (("t_spur", "kurz"), ("t_app",), ("t_import",), ("t_handy",), ("t_termine",), ("t_notion",), ("t_fensterton",), ("t_anzeige",), ("t_diktat",)):
    with open(f"{P}/{t}.txt", "wb") as aus:
        p = subprocess.Popen([sys.executable, f"{H}/{t}.py", *a], stdout=aus, stderr=aus, env=dict(os.environ, PYTHONUTF8="1"), start_new_session=os.name != "nt")
        try: ok = p.wait(240) == 0
        except subprocess.TimeoutExpired:
            ok = False
            if os.name == "nt": subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            else: os.killpg(p.pid, signal.SIGKILL)
    z = f"{'OK    ' if ok else 'FEHLER'} {t}"; print(z, flush=True); f += not ok
    with open(f"{P}/ergebnis.txt", "a", encoding="utf-8") as e: e.write(z + "\n")
sys.exit(f)
