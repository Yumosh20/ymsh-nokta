"""Fensterlage mit nachgestelltem Windows: Größe, Position, maximiert, minimiert, fehlender Bildschirm."""
import ctypes, json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import fenster
W = {"show": 1, "flags": 0, "r": (100, 80, 1280, 860)}; MON = [(0, 0, 2560, 1440), (-1920, 0, 0, 1080)]
class F:
    def __init__(s, g): s.g, s.argtypes, s.restype = g, None, None
    def __call__(s, *a): return s.g(*a)
def get(h, p):
    l = p._obj; assert l.length == 44; l.showCmd, l.flags = W["show"], W["flags"]; l.normal.left, l.normal.top, l.normal.right, l.normal.bottom = W["r"]; return 1
def setz(h, p):
    l = p._obj; W.update(show=l.showCmd, flags=l.flags, r=(l.normal.left, l.normal.top, l.normal.right, l.normal.bottom)); return 1
def mon(p, _):
    r = p._obj; return any(r.left < x2 and r.right > x1 and r.top < y2 and r.bottom > y1 for x1, y1, x2, y2 in MON)
class U: GetWindowPlacement, SetWindowPlacement, MonitorFromRect = F(get), F(setz), F(mon)
ctypes.WinDLL = lambda *a, **k: U
class H: ToInt64 = staticmethod(lambda: 7)
class N: Handle = H
class Fe: native = N
p = tempfile.mkdtemp() + "/fenster.json"; ok = True
def fall(n, vor, soll):
    global ok; fenster._letzter = None; W.update(vor); fenster._sichern(Fe, p); W.update(show=1, flags=0, r=(10, 10, 900, 700)); fenster._holen(Fe, p); g = (W["show"], W["r"]) == soll; ok &= g; print("OK  " if g else "FEHL", n, W)
fall("Größe und Position", dict(show=1, flags=0, r=(300, 200, 1500, 1000)), (1, (300, 200, 1500, 1000)))
fall("Linker Zweitbildschirm", dict(show=1, flags=0, r=(-1800, 50, -500, 900)), (1, (-1800, 50, -500, 900)))
fall("Maximiert", dict(show=3, flags=0, r=(300, 200, 1500, 1000)), (3, (300, 200, 1500, 1000)))
fall("Minimiert geschlossen", dict(show=2, flags=0, r=(300, 200, 1500, 1000)), (1, (300, 200, 1500, 1000)))
fall("Minimiert aus maximiert", dict(show=2, flags=2, r=(300, 200, 1500, 1000)), (3, (300, 200, 1500, 1000)))
fall("Bildschirm abgezogen", dict(show=1, flags=0, r=(4000, 100, 5200, 900)), (1, (10, 10, 900, 700)))
open(p, "w").write("kaputt"); W.update(r=(10, 10, 900, 700)); fenster._holen(Fe, p); ok &= W["r"][0] == 10; print("OK   Kaputte Datei")
sys.exit(not ok)
