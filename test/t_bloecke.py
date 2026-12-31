"""Lange Aufnahmen: Personen müssen über Blockgrenzen hinweg dieselben bleiben. Blöcke hier 70 s statt 15 min."""
import json, os, shutil, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, H + "/../app"]
import numpy as np, soundfile as sf, sprachtest as P, transkript as T
TM = "/home/test/tm"; T.BLOCK = 70 * T.SR
class Stumm:      # Wörter aus der Lösung, damit nur Schnitt und Sprecher geprüft werden
    def __init__(s, a): pass
    def sprache(s, x): return {"de": 1.0}
    def text(s, x, st, l): return [(t, t + .3, f" w{int(t * 3)}") for a, b in st for t in np.arange(a / 16000, b / 16000, .35)]
if __name__ == "__main__":
    os.environ["MITSCHRIFT_TESTWHISPER"] = "1"; T.Test = Stumm; ok = True
    for namen, zahl in ((["de_DE-thorsten-medium", "de_DE-kerstin-low", "de_DE-ramona-low"], 0), (["de_DE-karlsson-low"], 0), (["de_DE-thorsten-medium", "de_DE-kerstin-low"], 2)):
        D = tempfile.mkdtemp(); M = D + "/m"; os.makedirs(M); [shutil.copy(f"{TM}/{f}", M) for f in ("sherpa-onnx-pyannote-segmentation-3-0.tar.bz2", "wespeaker_en_voxceleb_resnet34_LM.onnx")]
        x, l = P.gespraech(namen, 230, 11); sf.write(D + "/mikrofon.flac", x, 16000); json.dump({"modus": "vorlesung", "spuren": [{"rolle": "mikrofon"}]}, open(D + "/aufnahme.json", "w"))
        T.main({"ordner": D, "modelle": M, "modell": "genau", "sprache": "auto", "trennen": True, "anzahl": zahl})
        t = json.load(open(D + "/transkript.json")); f, k = P.fehlerrate(l, [(a, b, z["sprecher"]) for z in t["abschnitte"] for a, b, _ in z["w"]], len(x) / 16000 + 1)
        A = [w[0] for z in t["abschnitte"] for w in z["w"]]; gut = k == len(namen) and f < .22 and A == sorted(A); ok &= gut     # 0,05 s Lücke je Wort zählen als Fehler
        print("OK  " if gut else "FEHL", len(namen), "Personen, erkannt:", list(t["sprecher"].values()), f"Abweichung {f:.3f}", file=sys.stderr); shutil.rmtree(D, ignore_errors=True)
    sys.exit(not ok)
