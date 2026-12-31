"""Kleine Tonspuren: Opus in Ogg, mono, rund 14 MB je Stunde. Schreiben, prüfen, aneinanderhängen, teilen."""
import os
from fractions import Fraction

import av
import numpy as np
import soundfile as sf

from spur import KOPF, RATE, wav_kopf

BITRATE = 32000
PAKET = RATE // 50                       # 20 ms
STILLE = bytes((0xF8, 0xFF, 0xFE))       # Opus-Paket mit 20 ms Stille
EINHEIT = Fraction(1, RATE)


class Schreiber:
    """Nimmt int16-Stücke entgegen, schreibt Opus und nebenbei die Pegeldatei."""

    def __init__(self, pfad):
        self.pfad, self.n, self.gepackt = pfad, 0, 0
        self.c = av.open(pfad + ".teil", "w", format="ogg")
        self.s = self.c.add_stream("libopus", rate=RATE)
        k = self.s.codec_context
        k.layout, k.format, k.bit_rate = "mono", "s16", BITRATE
        self.s.codec_context.options = {"application": "voip", "vbr": "on", "frame_duration": "20"}
        self.rest = np.zeros(0, np.int16)
        self.pr, self.spitzen = np.zeros(0, np.int16), []

    def _pakete(self, x):
        f = av.AudioFrame.from_ndarray(x[None], format="s16", layout="mono")
        f.sample_rate, f.pts, f.time_base = RATE, self.gepackt, EINHEIT
        self.gepackt += len(x)
        for p in self.s.encode(f):
            self.c.mux(p)

    def rein(self, x):
        self.n += len(x)
        self.pr = np.concatenate([self.pr, x])
        k = len(self.pr) // 4800
        if k:
            self.spitzen.append(np.abs(self.pr[:k * 4800].astype(np.int32)).reshape(k, 4800).max(1) >> 7)
            self.pr = self.pr[k * 4800:]
        x = np.concatenate([self.rest, x])
        k = len(x) // PAKET * PAKET
        for i in range(0, k, PAKET):
            self._pakete(x[i:i + PAKET])
        self.rest = x[k:]

    def schluss(self):
        if len(self.rest) or not self.gepackt:
            self._pakete(np.pad(self.rest, (0, PAKET - len(self.rest))).astype(np.int16))
        for p in self.s.encode(None):
            self.c.mux(p)
        self.c.close()
        with open(self.pfad + ".teil", "rb+") as f:
            os.fsync(f.fileno())
        os.replace(self.pfad + ".teil", self.pfad)
        s = np.concatenate(self.spitzen) if self.spitzen else np.zeros(1, int)
        with open(os.path.splitext(self.pfad)[0] + ".pegel", "wb") as f:
            f.write(np.clip(s, 0, 255).astype(np.uint8).tobytes())
        return self.n / RATE

    def weg(self):
        try:
            self.c.close()
        except (av.error.FFmpegError, ValueError):
            pass
        if os.path.exists(self.pfad + ".teil"):
            os.remove(self.pfad + ".teil")


def _huelle(f, block):
    """Lautstärkeverlauf in 0,1-s-Schritten, für den Vergleich vor dem Löschen des Originals."""
    aus = []
    for x in f.blocks(block, dtype="float32"):
        k = len(x) // 4800
        if k:
            aus.append(np.sqrt(np.square(x[:k * 4800]).reshape(k, 4800).mean(1)))
    return np.concatenate(aus) if aus else np.zeros(1)


def verkleinern(flac):
    """FLAC nach Opus. Prüft Länge und Verlauf, erst dann darf der Aufrufer das Original löschen."""
    ziel = os.path.splitext(flac)[0] + ".opus"
    with sf.SoundFile(flac) as f:
        n = len(f)
        s = Schreiber(ziel)
        try:
            for x in f.blocks(RATE * 10, dtype="int16"):
                s.rein(x)
            s.schluss()
        except BaseException:
            s.weg()
            raise
    with sf.SoundFile(flac) as a, sf.SoundFile(ziel) as b:
        if abs(len(b) - n) > RATE // 10:
            os.remove(ziel)
            raise IOError("Verkleinerte Spur ist unvollständig")
        x, y = _huelle(a, RATE * 30), _huelle(b, RATE * 30)
    k = min(len(x), len(y))
    x, y = x[:k], y[:k]
    if x.max() > .002 and k > 20 and np.corrcoef(x, y)[0, 1] < .9:
        os.remove(ziel)
        raise IOError("Verkleinerte Spur weicht vom Original ab")
    return ziel


def wav_laenge(pfad):
    with sf.SoundFile(pfad) as f:
        return KOPF + len(f) * 2


def wav_stuecke(pfad, a, b):
    """Bytes a bis b (einschließlich) der Datei, als wäre sie eine WAV. WebKit schätzt bei Ogg Länge und Stelle nur."""
    with sf.SoundFile(pfad) as f:
        if a < KOPF:
            yield wav_kopf(len(f) * 2)[a:b + 1]
            a = KOPF
        if a > b:
            return
        von, bis = (a - KOPF) // 2, (b - KOPF) // 2 + 1
        f.seek(von)
        weg = (a - KOPF) % 2
        rest = b - a + 1
        while von < bis:
            x = f.read(min(RATE, bis - von), dtype="int16")
            if not len(x):
                yield bytes(rest)
                return
            von += len(x)
            d = x.astype("<i2").tobytes()[weg:][:rest]
            weg = 0
            rest -= len(d)
            yield d


def _pakete(pfad, von=0, anzahl=None):
    """Rohe 20-ms-Pakete einer Opus-Datei."""
    with av.open(pfad) as c:
        s = c.streams.audio[0]
        for i, p in enumerate(p for p in c.demux(s) if p.size):
            if i < von:
                continue
            if anzahl is not None and i >= von + anzahl:
                return
            yield bytes(p)


def anzahl(pfad):
    return sum(1 for _ in _pakete(pfad))


def fuege(teile, ziel):
    """Hängt Ausschnitte aneinander, ohne neu zu kodieren. teile: [(Pfad oder None, von, Anzahl)] in 20-ms-Paketen."""
    muster = next(p for p, _, _ in teile if p)
    n, tmp = 0, ziel + ".teil"
    with av.open(muster) as m, av.open(tmp, "w", format="ogg") as c:
        s = c.add_stream_from_template(m.streams.audio[0])

        def rein(b):
            nonlocal n
            p = av.Packet(b)
            p.stream, p.time_base, p.pts, p.dts, p.duration = s, EINHEIT, n * PAKET, n * PAKET, PAKET
            c.mux(p)
            n += 1

        for pfad, von, wieviel in teile:
            da = 0
            if pfad:
                for b in _pakete(pfad, von, wieviel):
                    rein(b)
                    da += 1
            for _ in range(wieviel - da):
                rein(STILLE)
    os.replace(tmp, ziel)
    return n * PAKET / RATE
