"""Uhr, Tonspur mit Zeitausgleich und Umwandlung nach FLAC."""
import os, struct, threading, time

import numpy as np
import soundfile as sf

RATE = 48000
KOPF = 44


class Uhr:
    """Aufnahmezeit. Pausen und Standby zählen nicht mit."""

    def __init__(self, roh=time.perf_counter, sprung=5.0):
        self.roh, self.sprung = roh, sprung
        self._l = threading.Lock()
        self._start = self._letzte = roh()
        self._abzug, self._pause = 0.0, None
        self.standby = []

    def jetzt(self):
        with self._l:
            r = self.roh()
            if r - self._letzte > self.sprung and self._pause is None:
                weg = r - self._letzte
                self._abzug += weg
                self.standby.append((self._letzte - self._start - self._abzug + weg, weg))
            self._letzte = max(r, self._letzte)
            ende = self._pause if self._pause is not None else r
            return ende - self._start - self._abzug

    @property
    def pausiert(self):
        return self._pause is not None

    def pause(self):
        self.jetzt()
        with self._l:
            if self._pause is None:
                self._pause = self.roh()

    def weiter(self):
        with self._l:
            if self._pause is not None:
                r = self.roh()
                self._abzug += r - self._pause
                self._pause, self._letzte = None, r


def wav_kopf(bytes_):
    n = min(bytes_, 0xFFFFFFFF - 36)
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, 1,
                       RATE, RATE * 2, 2, 16, b"data", n)


class Spur:
    """Schreibt laufend auf die Platte und hält die Spur an der Aufnahmezeit.

    Blöcke werden gut eine halbe Sekunde gesammelt. Der kleinste Rückstand in diesem Fenster
    zeigt, ob wirklich Ton fehlt (dann Stille) oder nur verspätet kam. Kleine Abweichungen
    durch ungenaue Geräteuhren werden unhörbar über die Abspielgeschwindigkeit ausgeglichen.
    """
    LUECKE, TOTZONE, MAX = 0.12, 0.03, 0.005

    def __init__(self, pfad, uhr):
        self.pfad, self.uhr = pfad, uhr
        self.f = open(pfad, "wb")
        self.f.write(wav_kopf(0))
        self.pos = 0
        self._l = threading.Lock()
        self._fenster, self._erste, self._letzte = [], 0.0, 0.0
        self._regelt = False
        self._sicher = self._sync = 0.0
        self.eingefuegt = 0
        self.spitze = 0.0
        self.zu = False

    def rein(self, x):
        with self._l:
            if self.zu or self.uhr.pausiert or not len(x):
                return
            t = self.uhr.jetzt()
            if self._fenster and (t - self._erste > 0.5 or t - self._letzte > 0.15):
                self._leeren()
            if not self._fenster:
                self._erste = t
            self._fenster.append((t, x))
            self._letzte = t

    def takt(self):
        """Regelmäßig aufrufen, auch wenn kein Ton kommt."""
        with self._l:
            if self.zu:
                return
            t = self.uhr.jetzt()
            if self._fenster and t - self._erste > 0.7:
                self._leeren()
            if not self._fenster and t * RATE - self.pos > 10 * RATE:
                self._stille(int((t - 5) * RATE) - self.pos)
            if t - self._sicher > 1:
                self._sicher = t
                self._kopf(t - self._sync > 5)
                if t - self._sync > 5:
                    self._sync = t

    def _leeren(self):
        fenster, self._fenster = self._fenster, []
        ende, rueck = self.pos, None
        for t, x in fenster:
            ende += len(x)
            r = t * RATE - ende
            rueck = r if rueck is None else min(rueck, r)
        if rueck > self.LUECKE * RATE:
            self._stille(int(rueck))
            rueck = 0
        x = np.concatenate([x for _, x in fenster])
        if self.pos == 0 and rueck < 0:      # Ton von kurz vor dem Start
            x, rueck = x[int(-rueck):], 0
            if not len(x):
                return
        if abs(rueck) > self.TOTZONE * RATE:
            self._regelt = True
        elif abs(rueck) < 0.005 * RATE:
            self._regelt = False
        if self._regelt and len(x) > 100:
            n = len(x) + int(np.clip(rueck, -self.MAX * len(x), self.MAX * len(x)))
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
        self._schreiben(x)

    def _stille(self, n):
        self.eingefuegt += n
        while n > 0:
            k = min(n, RATE * 10)
            self.f.write(bytes(k * 2))
            self.pos += k
            n -= k

    def _schreiben(self, x):
        self.spitze = max(self.spitze, float(np.abs(x).max()))
        self.f.write((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
        self.pos += len(x)

    def _kopf(self, sync):
        self.f.seek(0)
        self.f.write(wav_kopf(self.pos * 2))
        self.f.seek(0, 2)
        self.f.flush()
        if sync:
            os.fsync(self.f.fileno())

    def spuelen(self):
        with self._l:
            if self._fenster:
                self._leeren()

    def schluss(self, dauer):
        with self._l:
            if self.zu:
                return
            self.zu = True
            try:
                if self._fenster:
                    self._leeren()
                fehlt = int(dauer * RATE) - self.pos
                if fehlt > 0:
                    self._stille(fehlt)
                elif fehlt < 0:
                    self.pos += fehlt
                    self.f.flush()
                    self.f.truncate(KOPF + self.pos * 2)
                self._kopf(True)
            finally:
                self.f.close()


def _bloecke(wav, n=RATE * 10):
    with open(wav, "rb") as f:
        f.seek(KOPF)
        while True:
            b = f.read(n * 2)
            b = b[:len(b) // 2 * 2]
            if not b:
                return
            yield np.frombuffer(b, "<i2")


def umwandeln(wav, flac):
    """WAV nach FLAC, verlustfrei geprüft. Erst danach wird die WAV gelöscht.
    Liest nach Dateigröße statt Kopf, darum klappt es auch nach einem Absturz."""
    tmp, spitzen, rest, n = flac + ".teil", [], np.zeros(0, "<i2"), 0
    with sf.SoundFile(tmp, "w", RATE, 1, "PCM_16", format="FLAC") as z:
        for x in _bloecke(wav):
            z.write(x)
            n += len(x)
            rest = np.concatenate([rest, x])
            k = len(rest) // 4800
            if k:
                spitzen.append(np.abs(rest[:k * 4800].astype(np.int32)).reshape(k, 4800).max(1) >> 7)
                rest = rest[k * 4800:]
        if not n:      # leere FLAC-Dateien kann kein Player öffnen
            z.write(np.zeros(4800, "<i2"))
    if n:
        with sf.SoundFile(tmp) as p:
            if len(p) != n:
                raise IOError("FLAC unvollständig")
            for x in _bloecke(wav):
                if not np.array_equal(p.read(len(x), dtype="int16"), x):
                    raise IOError("FLAC weicht vom Original ab")
    os.replace(tmp, flac)
    s = np.concatenate(spitzen) if spitzen else np.zeros(1, int)
    with open(flac[:-5] + ".pegel", "wb") as f:
        f.write(np.clip(s, 0, 255).astype(np.uint8).tobytes())
    os.remove(wav)
    return n / RATE


def spurdatei(ordner, rolle):
    """Pfad der Tonspur: Opus, solange noch nicht verkleinert FLAC. None, wenn es sie nicht gibt."""
    for e in (".opus", ".flac"):
        if os.path.exists(os.path.join(ordner, rolle + e)):
            return os.path.join(ordner, rolle + e)
