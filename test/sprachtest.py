"""Baut Gespräche aus Computerstimmen mit bekannter Lösung."""
import os, pickle, random, subprocess, sys, tempfile
import numpy as np, soxr
def gespraech(*a, **k):
    """In eigenem Prozess, weil die Stimmen eine ältere sherpa-Fassung brauchen (/tmp/sh1)."""
    import hashlib
    c = "/tmp/gespraech-" + hashlib.md5(repr((a, k)).encode()).hexdigest() + ".pkl"
    if os.path.exists(c): return pickle.load(open(c, "rb"))
    f = tempfile.mktemp(); subprocess.run([sys.executable, __file__, f], input=pickle.dumps((a, k)), check=True, env=dict(os.environ, PYTHONPATH="/tmp/sh1"), stderr=subprocess.DEVNULL); d = pickle.load(open(f, "rb")); os.replace(f, c); return d
TM = "/home/test/tm"
SAETZE = {"de": ["Die Blende bestimmt, wie viel Licht auf den Sensor fällt.", "Je lichtempfindlicher der Film ist, desto mehr Korn sieht man später im Bild.", "Haben Sie dazu noch Fragen, bevor wir weitermachen?", "Roland Barthes beschreibt das Punctum als das, was mich in einer Fotografie trifft.", "Ich würde gern wissen, ob das in der Klausur vorkommt.", "Das war beim analogen Film ganz anders als bei der digitalen Kamera heute.", "Bitte lesen Sie bis nächste Woche den Text von Walter Benjamin.", "Können Sie das Beispiel mit der Belichtungszeit noch einmal erklären?", "Eine gute Blende hat viele Lamellen und ist fast rund.", "Genau, und deshalb brauchen wir eine längere Belichtungszeit."],
 "tr": ["Bugün hava çok güzel ve herkes dışarıda yürüyor.", "Fotoğrafçılık tarihini birlikte inceleyeceğiz.", "Bu konuda başka sorunuz var mı acaba?", "Işık, fotoğrafın en önemli unsurudur."]}
def stimme(n):
    import sherpa_onnx
    d = f"{TM}/vits-piper-{n}"
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=f"{d}/{n}.onnx", tokens=f"{d}/tokens.txt", data_dir=f"{d}/espeak-ng-data"), num_threads=2)))
def _gespraech(namen, sek, seed=1, sprache="de", gewicht=None):
    """Gibt Ton (16 kHz) und Lösung [(von, bis, wer, text)] zurück."""
    r = random.Random(seed); S = {n: stimme(n) for n in namen}; x, l, t = [], [], 0; cache = {}
    while t < sek * 16000:
        n = r.choices(namen, gewicht)[0]
        for _ in range(r.choice([1, 1, 2, 3])):
            s = r.choice(SAETZE[sprache])
            if (n, s) not in cache:
                a = S[n].generate(s); y = np.array(a.samples, np.float32); y = soxr.resample(y, a.sample_rate, 16000) if a.sample_rate != 16000 else y; cache[n, s] = y / np.abs(y).max() * .4
            y = cache[n, s]; p = np.zeros(int(16000 * r.uniform(.25, 1.1)), np.float32)
            l.append((t / 16000, (t + len(y)) / 16000, n, s)); x += [y, p]; t += len(y) + len(p)
    x = np.concatenate(x); return x + np.random.default_rng(0).normal(0, .003, len(x)).astype(np.float32), l
def fehlerrate(l, r, dauer):
    """Anteil falsch zugeordneter Redezeit bei bester Zuordnung."""
    from scipy.optimize import linear_sum_assignment
    n = int(dauer * 50); A = np.full(n, -1); B = np.full(n, -1); na = sorted({x[2] for x in l}); nb = sorted({x[2] for x in r}, key=str)
    for a, b, k, *_ in l: A[int(a*50):int(b*50)] = na.index(k)
    for a, b, k, *_ in r: B[int(a*50):int(b*50)] = nb.index(k)
    m = A >= 0; C = np.array([[((A == i) & (B == j)).sum() for j in range(len(nb))] for i in range(len(na))]); i, j = linear_sum_assignment(-C)
    return 1 - C[i, j].sum() / m.sum(), len(nb)
if __name__ == "__main__":
    a, k = pickle.loads(sys.stdin.buffer.read()); pickle.dump(_gespraech(*a, **k), open(sys.argv[1], "wb"))
