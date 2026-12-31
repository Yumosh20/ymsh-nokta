"""Eigener Prozess: holt den Ton aus Audio- und Videodateien.

importieren.py AUFTRAG.json   {"quelle": ..., "ziel": Ordner}: je Tonspur spurN.opus und .pegel, meldet {"p"} und {"fertig"}
importieren.py --blick LISTE.json   [Pfade]: meldet je Datei Dauer, Zeit und Tonspuren, ohne sie zu lesen
"""
import json, os, pathlib, re, sys

import av
import numpy as np

import opus
from spur import RATE

MIK = re.compile(r"(?<![a-z])(mic|mikro|mikrofon|microphone|headset|voice|stimme)(?![a-z])", re.I)


def sag(**k):
    print(json.dumps(k, ensure_ascii=False), flush=True)


def name(s):
    n = (s.metadata.get("title") or s.metadata.get("handler_name") or "").strip()
    return "" if re.fullmatch(r"(sound ?handler|core media audio|.*audio handler|track\s*\d*|spur\s*\d*|)", n, re.I) else n[:60]


def erstellt(c, s=None):
    m = {k.lower(): v for k, v in c.metadata.items()}
    return m.get("com.apple.quicktime.creationdate") or m.get("creation_time") or m.get("date") or (s and s.metadata.get("creation_time"))


def blick(pfade):
    for i, p in enumerate(pfade):
        try:
            with av.open(pathlib.Path(p)) as c:
                a = c.streams.audio
                sag(i=i, dauer=(c.duration or 0) / 1e6, erstellt=erstellt(c, a[0] if a else None), spuren=len(a),
                    video=any(not (v.disposition & av.stream.Disposition.attached_pic) for v in c.streams.video))
        except Exception as e:
            print(p, repr(e), file=sys.stderr)
            sag(i=i, fehler="nicht lesbar")


class Tonspur:
    def __init__(self, s, ziel, nr):
        self.index, self.name, self.nr = s.index, name(s), nr
        self.w = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        self.o = opus.Schreiber(os.path.join(ziel, f"spur{nr}.opus"))
        self.proben, self.spitze, self.rest = [], 0, np.zeros(0, np.int16)

    def rein(self, x):
        if not len(x):
            return
        self.spitze = max(self.spitze, int(np.abs(x[::3].astype(np.int32)).max()))
        # Je 30 s eine Sekunde behalten, um doppelte und gemischte Spuren zu erkennen
        self.rest = np.concatenate([self.rest, x])
        while len(self.rest) >= 30 * RATE:
            self.proben.append(self.rest[10 * RATE:11 * RATE].copy())
            self.rest = self.rest[30 * RATE:]
        self.o.rein(x)

    def bild(self, r, soll):
        """soll: Zeitpunkt laut Datei. Fehlt davor etwas, kommt Stille hinein, damit alle Spuren zusammenpassen."""
        x = [y.to_ndarray().reshape(-1).astype(np.int16) for y in self.w.resample(r)]
        fehlt = int(soll * RATE) - self.o.n if soll is not None else 0
        if .15 * RATE < fehlt < 12 * 3600 * RATE:
            while fehlt > 0:
                k = min(fehlt, RATE * 10)
                self.rein(np.zeros(k, np.int16))
                fehlt -= k
        for y in x:
            self.rein(y)


def ueberfluessig(sp):
    """Spuren, die nichts Eigenes enthalten: stumm, doppelt oder die Mischung der anderen (typisch für OBS Spur 1)."""
    aus = {}
    laut = [s for s in sp if s.spitze > 33]
    if not laut:
        return {}
    for s in sp:
        if s.spitze <= 33:
            aus[s.nr] = "stumm"

    def probe(s):
        p = s.proben or [s.rest[:RATE * 5]]
        return np.concatenate(p).astype(np.float32)

    n = min(len(probe(s)) for s in laut)
    if n < RATE // 2 or len(laut) < 2:
        return aus
    P = {s.nr: probe(s)[:n] for s in laut}
    E = {k: float(v @ v) + 1e-6 for k, v in P.items()}
    da = [s.nr for s in laut]
    for i in list(da):
        for j in da:
            if j < i and j not in aus and float(P[i] @ P[j]) / (E[i] * E[j]) ** .5 > .985:
                aus[i] = "doppelt"
                break
    da = [k for k in da if k not in aus]
    if len(da) >= 3:
        for i in da:
            A = np.stack([P[k] for k in da if k != i], 1)
            g = np.linalg.lstsq(A.T @ A, A.T @ P[i], rcond=None)[0]
            r = P[i] - A @ g
            if float(r @ r) / E[i] < .06 and (g > -.05).all() and (g > .2).sum() >= 2:
                aus[i] = "Mischung der anderen Spuren"
                break
    return aus


def main(quelle, ziel):
    kaputt = 0
    with av.open(pathlib.Path(quelle)) as c:
        if not c.streams.audio:
            raise ValueError("Die Datei enthält keinen Ton")
        sp = {s.index: Tonspur(s, ziel, k) for k, s in enumerate(c.streams.audio[:8])}
        gesamt = (c.duration or 0) / 1e6
        null, letzte = None, 0
        for paket in c.demux([s for s in c.streams.audio if s.index in sp]):
            t = sp[paket.stream.index]
            try:
                for b in paket.decode():
                    if b.time is not None and null is None:
                        # Anfang der Datei ist der gemeinsame Nullpunkt, außer die Angabe ist unsinnig
                        s0 = (c.start_time or 0) / 1e6
                        null = s0 if 0 <= b.time - s0 < 30 else b.time
                    t.bild(b, b.time - null if b.time is not None else None)
            except av.error.InvalidDataError:      # einzelne beschädigte Stellen überspringen
                kaputt += 1
                if kaputt > 500 and not any(x.o.n for x in sp.values()):
                    raise
            n = t.o.n / RATE
            if gesamt and n / gesamt > letzte + .02:
                letzte = n / gesamt
                sag(p=min(.99, letzte))
        for t in sp.values():
            try:
                t.bild(None, None)
            except (av.error.FFmpegError, ValueError):
                pass
        art, s = erstellt(c, c.streams.audio[0]), c.streams.audio[0]
        original = len(sp) == 1 and c.format.name == "ogg" and s.codec_context.name == "opus" and s.codec_context.channels == 1
    sp = [t for t in sp.values()]
    if max(t.o.n for t in sp) < RATE // 2:
        raise ValueError("Die Datei enthält keinen lesbaren Ton")
    weg = ueberfluessig(sp)
    aus = []
    for t in sp:
        if t.nr in weg or not t.o.n:
            t.o.weg()
            continue
        d = t.o.schluss()
        aus.append({"nr": t.nr, "datei": os.path.basename(t.o.pfad), "name": t.name, "mik": bool(MIK.search(t.name)), "dauer": round(d, 3)})
    if original and not kaputt:      # ist schon Opus: unverändert übernehmen statt neu kodieren
        with av.open(pathlib.Path(quelle)) as c:
            lang = {p.duration for p in c.demux(audio=0) if p.size}
        o = os.path.join(ziel, aus[0]["datei"])
        if lang <= {opus.PAKET} and abs(opus.anzahl(quelle) - opus.anzahl(o)) < 10:
            opus.fuege([(str(quelle), 0, opus.anzahl(quelle))], o)
    sag(fertig=max(a["dauer"] for a in aus), erstellt=art, kaputt=kaputt, spuren=aus, weg=sorted(set(weg.values())))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        with open(sys.argv[-1], encoding="utf-8") as f:
            a = json.load(f)
        blick(a) if sys.argv[1] == "--blick" else main(a["quelle"], a["ziel"])
    except Exception as e:
        import traceback
        traceback.print_exc()
        sag(fehler=str(e) if isinstance(e, ValueError) and not isinstance(e, av.error.FFmpegError) else "Die Datei lässt sich nicht lesen")
        sys.stdout.flush()
        os._exit(1)
