"""Eigener Prozess: vergleicht, ob am Ende der einen und am Anfang der nächsten Datei dieselbe Person spricht.

stimmen.py AUFTRAG.json   {"modelle": Ordner, "paare": [[{"pfad", "dauer"}, {"pfad", "dauer"}], ...]}
"""
import json, os, pathlib, sys

import av
import numpy as np

from transkript import SR, Trenner, laut, sprechermodelle

LANG = 7 * 60


def hoere(pfad, von, bis):
    """Alle Tonspuren gemischt, 16 kHz."""
    with av.open(pathlib.Path(pfad)) as c:
        sp = {s.index: (av.AudioResampler(format="s16", layout="mono", rate=SR), np.zeros(int((bis - von) * SR) + SR, np.float32)) for s in c.streams.audio[:8]}
        s0 = (c.start_time or 0) / 1e6
        if von > 5:
            c.seek(int((von + s0) * 1e6))
        zu = set()
        for p in c.demux([s for s in c.streams.audio if s.index in sp]):
            try:
                bilder = p.decode()
            except av.error.InvalidDataError:
                continue
            for b in bilder:
                t = (b.time or 0) - s0 - von
                if t > bis - von:
                    zu.add(p.stream.index)
                    break
                w, x = sp[p.stream.index]
                a = int(t * SR)
                for r in w.resample(b):
                    y = r.to_ndarray().reshape(-1)
                    if 0 <= a and a + len(y) <= len(x):
                        x[a:a + len(y)] = y
                    a += len(y)
            if len(zu) == len(sp):
                break
    m = sum(x for _, x in sp.values())
    return laut((np.clip(m, -32767, 32767)).astype(np.int16))


def main(a):
    os.makedirs(a["modelle"], exist_ok=True)
    t = Trenner(*sprechermodelle(a["modelle"]))
    da = {}

    def abdruck(d, ende):
        k = (d["pfad"], ende)
        if k not in da:
            l, rand = d["dauer"], min(90, d["dauer"] * .1)      # Begrüßung und Aufbruch auslassen
            von, bis = (max(0, l - rand - LANG), l - rand) if ende else (rand, min(l, rand + LANG))
            _, ab = t.block(hoere(d["pfad"], von, bis))
            da[k] = sorted(ab.values(), key=lambda x: -x[1])
        return da[k]

    for i, (x, y) in enumerate(a["paare"]):
        try:
            p, q = abdruck(x, True), abdruck(y, False)
            if not p or not q:
                w = None
            else:      # Hauptstimme der einen Seite gegen alle nennenswerten der anderen
                v = lambda e, l: max(float(e[0] @ z[0]) for z in l if z[1] > .1 * l[0][1])
                w = round(max(v(p[0], q), v(q[0], p)), 3)
            print(json.dumps({"i": i, "gleich": w}), flush=True)
        except Exception as e:
            print(repr(e), file=sys.stderr)
            print(json.dumps({"i": i, "gleich": None}), flush=True)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        auftrag = json.load(f)
    main(auftrag)
    sys.stdout.flush()
    os._exit(0)
