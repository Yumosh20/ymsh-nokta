"""Zeitausgleich im Zeitraffer: simulierte Uhr, Klicks jede 10 s, Lage der Klicks muss stimmen."""
import os, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from spur import RATE, Spur, Uhr, umwandeln
import soundfile as sf, random
random.seed(1)
os.fsync = lambda f: None

def lauf(name, dauer, ppm=0, luecke=None, stau=None, standby=None, grenze=0.06):
    T = [0.0]
    uhr = Uhr(lambda: T[0])
    d = tempfile.mkdtemp(); w = d + "/a.wav"
    s = Spur(w, uhr)
    echt = RATE * (1 + ppm / 1e6); B = 960; n = 0; weg = 0
    halt = []
    tk = 0
    schritt = B / echt
    while T[0] < dauer:
        T[0] += schritt
        if standby and standby[0] < T[0] - 0 and not weg:
            weg = standby[1]; T[0] += weg; 
        t = T[0] - weg            # Tonzeit
        x = np.zeros(B, np.float32)
        k = round(t / 10) * 10
        if 0 < k and 0 <= (t - k) < schritt: x[int(B - (t - k) * echt) - 1 if (t-k)*echt < B else 0] = 0.9
        inl = luecke and luecke[0] < t < luecke[1]
        if not inl:
            if stau and stau[0] < t < stau[0] + stau[1]: halt.append(x)
            else:
                for h in halt: s.rein(h)
                halt = []
                s.rein(x)
        if t - tk > 0.25: tk = t; s.takt()
    s.schluss(uhr.jetzt()); 
    L = umwandeln(w, d + "/a.flac")
    assert not os.path.exists(w)
    p = np.concatenate([np.flatnonzero(np.abs(b) > 0.4) + i * RATE * 60
        for i, b in enumerate(sf.blocks(d + "/a.flac", RATE * 60, dtype="float32"))]) / RATE
    os.remove(d + "/a.flac")
    soll = [k for k in range(10, int(dauer - weg) , 10) if not (luecke and luecke[0]-1 < k < luecke[1]+1)]
    ab = [np.abs(p - k).min() for k in soll]
    ok = max(ab) < grenze and abs(L - (dauer - weg)) < 0.1
    print(("OK  " if ok else "FEHL"), name, f"max. Versatz {max(ab)*1000:.0f} ms, Länge {L:.2f} s, Stille {s.eingefuegt/RATE:.2f} s")
    return ok

ALLE = "kurz" not in sys.argv
r = [lauf("ideal 10 min", 600),
     not ALLE or lauf("3 h, Uhr 100 ppm zu schnell", 10800, 100),
     not ALLE or lauf("3 h, Uhr 100 ppm zu langsam", 10800, -100),
     lauf("Lücke 65 s", 300, luecke=(95, 160)),
     lauf("Lücke 0,4 s", 100, luecke=(33, 33.4)),
     lauf("Rechner stockt 2 s, Daten kommen nach", 200, stau=(52, 2)),
     lauf("Standby 1 h", 3800, standby=(75, 3600), grenze=0.12)]
sys.exit(not all(r))
