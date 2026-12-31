"""Eigener Prozess: macht aus den Spuren einer Aufnahme ein Transkript mit Sprechern.

Aufruf: transkript.py '<JSON>' mit ordner, modelle, modell, sprache, trennen, anzahl
Meldet auf stdout je Zeile {"p": Anteil 0..1, "text": ...} und zuletzt {"fertig": true} oder {"fehler": ...}
"""
import difflib, hashlib, json, os, re, sys, tarfile, threading, time, urllib.request

import numpy as np
import soundfile as sf
import soxr

from spur import spurdatei

MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
SR = 16000
BLOCK = 15 * 60 * SR
GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
SPRECHER = [
    ("speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
     "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"),
    ("speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
     "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b")]
MODELLE = {"genau": ("Systran/faster-whisper-large-v3", "mlx-community/whisper-large-v3-mlx"),
           "schnell": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "mlx-community/whisper-large-v3-turbo")}


def melde(p=None, text=None, **k):
    d = dict(k)
    if p is not None:
        d["p"] = round(p, 4)
    if text:
        d["text"] = text
    print(json.dumps(d, ensure_ascii=False), flush=True)


GERAEUSCHMODELL = ("audio-tagging-models/sherpa-onnx-ced-tiny-audio-tagging-2024-04-19.tar.bz2",
                   "84baf315b57d61aa69480c4fee878dab54cbc7be3e877db334e65d8b087e23c3")
# AudioSet-Namen, die im Transkript erscheinen dürfen, mit Mindestsicherheit
GERAEUSCHE = {"Meow": ("miau", .3), "Cat": ("miau", .5), "Caterwaul": ("miau", .35), "Purr": ("schnurr", .35), "Bark": ("wuff", .35), "Dog": ("wuff", .5),
              "Bird": ("Vogelzwitschern", .5), "Laughter": ("Lachen", .35), "Snicker": ("Lachen", .45), "Chuckle, chortle": ("Lachen", .4),
              "Applause": ("Applaus", .4), "Clapping": ("Applaus", .5), "Cough": ("Husten", .4), "Sneeze": ("Niesen", .4), "Sigh": ("Seufzen", .5),
              "Knock": ("Klopfen", .4), "Door": ("Tür", .55), "Doorbell": ("Türklingel", .45), "Telephone bell ringing": ("Telefon klingelt", .4),
              "Ringtone": ("Handy klingelt", .45), "Music": ("Musik", .65), "Singing": ("Gesang", .55), "Whistling": ("Pfeifen", .45),
              "Baby cry, infant cry": ("Babyweinen", .45), "Siren": ("Sirene", .5), "Smoke detector, smoke alarm": ("Alarm", .5), "Finger snapping": ("Schnipsen", .5)}
BEI_SPRACHE = ("Lachen", "Husten", "Applaus")      # dürfen auch gemeldet werden, während jemand spricht


# ---------- Modelle holen ----------
def oeffne(url, ab=0):
    import certifi, ssl
    k = {"User-Agent": "Nokta", **({"Range": f"bytes={ab}-"} if ab else {})}
    return urllib.request.urlopen(urllib.request.Request(url, headers=k), timeout=60,
                                  context=ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where()))


def zahl(x, stellen=1):
    return f"{x:.{stellen}f}".replace(".", ",")


def fortschritt(name):
    """Meldet höchstens viermal je Sekunde Stand, Menge und Tempo eines Downloads."""
    z = {"zeit": 0.0, "alt": None, "tempo": None}

    def zeige(da, gesamt):
        t = time.monotonic()
        if t - z["zeit"] < .25 and da < gesamt:
            return
        if z["alt"] is not None and t > z["zeit"]:
            v = (da - z["alt"]) / (t - z["zeit"])
            z["tempo"] = v if z["tempo"] is None else .8 * z["tempo"] + .2 * v
        z["zeit"], z["alt"] = t, da
        m, n, e = (1e9, 2, "GB") if gesamt >= 1e9 else (1e6, 1, "MB")
        tempo = f", {zahl(z['tempo'] / 1e6)} MB/s" if z["tempo"] is not None else ""
        melde(min(da / max(1, gesamt), .999), f"{name} (nur beim ersten Mal): {zahl(da / m, n)} von {zahl(gesamt / m, n)} {e}{tempo}")
    return zeige


def hole(url, ziel, summe, name="Lade Sprechermodell"):
    if os.path.exists(ziel):
        return ziel
    h, tmp, zeige, da = hashlib.sha256(), ziel + ".teil", fortschritt(name), 0
    with oeffne(url) as r, open(tmp, "wb") as f:
        gesamt = int(r.headers.get("Content-Length") or 0)
        while b := r.read(1 << 16):
            f.write(b)
            h.update(b)
            da += len(b)
            if gesamt:
                zeige(da, gesamt)
    if h.hexdigest() != summe:
        os.remove(tmp)
        raise RuntimeError("Download beschädigt, bitte noch einmal versuchen")
    os.replace(tmp, ziel)
    return ziel


def auspacken(ordner, pfad, summe, datei, name):
    z = os.path.join(ordner, os.path.basename(pfad))
    d = os.path.join(z[:-8], datei)
    if not os.path.exists(d):
        hole(GH + pfad, z, summe, name)
        with tarfile.open(z) as t:
            t.extractall(ordner, filter="data")
    return d


def sprechermodelle(ordner):
    seg = auspacken(ordner, *SPRECHER[0], "model.onnx", "Lade Sprechermodell")
    emb = os.path.join(ordner, os.path.basename(SPRECHER[1][0]))
    hole(GH + SPRECHER[1][0], emb, SPRECHER[1][1])
    return seg, emb


def geraeuschmodell(ordner):
    m = auspacken(ordner, *GERAEUSCHMODELL, "model.int8.onnx", "Lade Geräuschmodell")
    return m, os.path.join(os.path.dirname(m), "class_labels_indices.csv")


def lade_datei(url, ziel, groesse, schon, gesamt, zeige):
    """Lädt eine Datei mit Fortsetzen nach Abbrüchen."""
    teil = ziel + ".teil"
    for versuch in range(4):
        ab = os.path.getsize(teil) if os.path.exists(teil) else 0
        if ab > groesse:
            os.remove(teil)
            ab = 0
        if ab == groesse:
            break
        try:
            with oeffne(url, ab) as r:
                if ab and r.status != 206:
                    ab = 0
                with open(teil, "ab" if ab else "wb") as f:
                    while b := r.read(1 << 18):
                        f.write(b)
                        ab += len(b)
                        zeige(schon + ab, gesamt)
        except OSError:
            if versuch == 3:
                raise
            time.sleep(2 * (versuch + 1))
    if os.path.getsize(teil) != groesse:
        raise RuntimeError("Download unvollständig, bitte noch einmal versuchen (timed out)")
    os.replace(teil, ziel)


def whisper_holen(repo, ordner):
    from huggingface_hub import HfApi, hf_hub_url
    ziel = os.path.join(ordner, repo.split("/")[1])
    if os.path.exists(os.path.join(ziel, "vollständig")):
        return ziel
    melde(0, "Lade Sprachmodell")
    enden = (".json", ".bin", ".txt", ".safetensors", ".npz")
    dateien = [(s.rfilename, s.size or 0) for s in HfApi().model_info(repo, files_metadata=True).siblings if s.rfilename.endswith(enden)]
    gesamt, schon, zeige = sum(g for _, g in dateien), 0, fortschritt("Lade Sprachmodell")
    for name, groesse in dateien:
        z = os.path.join(ziel, name)
        os.makedirs(os.path.dirname(z), exist_ok=True)
        if not (os.path.exists(z) and os.path.getsize(z) == groesse):
            lade_datei(hf_hub_url(repo, name), z, groesse, schon, gesamt, zeige)
        schon += groesse
        zeige(schon, gesamt)
    open(os.path.join(ziel, "vollständig"), "w").close()
    return ziel


# ---------- Spracherkennung ----------
def stuecke(x, laengste=28):
    """Sprachabschnitte laut Silero VAD, zu Stücken von höchstens 28 s zusammengefasst."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    t = get_speech_timestamps(x, VadOptions(max_speech_duration_s=laengste, min_silence_duration_ms=400, speech_pad_ms=250))
    aus = []
    for s in t:
        a, b = s["start"], s["end"]
        if aus and b - aus[-1][0] <= laengste * SR and a - aus[-1][1] < 2 * SR:
            aus[-1][1] = b
        else:
            aus.append([a, b])
    return aus


class Faster:
    """Windows: CTranslate2 auf der Grafikkarte, sonst Prozessor."""

    def __init__(self, a):
        if WIN:
            import importlib.util
            for p in importlib.util.find_spec("nvidia").submodule_search_locations:
                for n in os.listdir(p):
                    b = os.path.join(p, n, "bin")
                    if os.path.isdir(b):
                        os.add_dll_directory(b)
                        os.environ["PATH"] = b + os.pathsep + os.environ["PATH"]
        import ctranslate2
        self.pfad = whisper_holen(MODELLE[a["modell"]][0], a["modelle"])
        melde(0, "Starte Sprachmodell")
        self.gpu = ctranslate2.get_cuda_device_count() > 0
        self.stapel = 8
        self._lade()

    def _lade(self):
        from faster_whisper import BatchedInferencePipeline, WhisperModel
        # float16: die RTX-50-Karten können int8 in CUDA 12 nicht
        self.m = WhisperModel(self.pfad, device="cuda" if self.gpu else "cpu",
                              compute_type="float16" if self.gpu else "int8", cpu_threads=0 if self.gpu else os.cpu_count() // 2)
        self.b = BatchedInferencePipeline(self.m)

    def sprache(self, x):
        l, p, alle = self.m.detect_language(x)
        return dict(alle) if alle else {l: p}

    def text(self, x, st, sprache):
        while True:
            try:
                s, _ = self.b.transcribe(x, language=sprache, multilingual=sprache is None, batch_size=self.stapel, beam_size=5,
                                         word_timestamps=True, vad_filter=False,
                                         clip_timestamps=[{"start": a / SR, "end": b / SR} for a, b in st])
                return [(w.start, w.end, w.word) for t in s if t.no_speech_prob < .9 or t.avg_logprob > -.7 for w in t.words or []]
            except RuntimeError as e:
                if not self.gpu:
                    raise
                if "memory" in str(e).lower() and self.stapel > 1:
                    self.stapel //= 2
                    continue
                melde(text="Grafikkarte nicht nutzbar, rechne mit dem Prozessor weiter", hinweis=str(e)[:300])
                self.gpu = False
                self._lade()


class Mlx:
    """Mac: Whisper auf der Grafikeinheit des Apple-Chips."""

    def __init__(self, a):
        self.pfad = whisper_holen(MODELLE[a["modell"]][1], a["modelle"])
        melde(0, "Starte Sprachmodell")
        import mlx_whisper
        self.t = mlx_whisper.transcribe

    def sprache(self, x):
        return {self.t(x[:30 * SR], path_or_hf_repo=self.pfad)["language"]: 1.0}

    def text(self, x, st, sprache):
        aus = []
        for a, b in st:
            r = self.t(x[a:b], path_or_hf_repo=self.pfad, language=sprache, word_timestamps=True, condition_on_previous_text=False)
            aus += [(w["start"] + a / SR, min(w["end"], (b - a) / SR) + a / SR, w["word"]) for s in r["segments"]
                    if s["no_speech_prob"] < .9 or s["avg_logprob"] > -.7 for w in s["words"]]
        return aus


class Test:
    """Kleines Whisper über sherpa-onnx, nur für Tests. Verteilt die Wörter gleichmäßig."""

    def __init__(self, a):
        import sherpa_onnx
        d = os.environ["MITSCHRIFT_TESTWHISPER"]
        self.m = {}
        self.neu = lambda l: sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=f"{d}/base-encoder.int8.onnx", decoder=f"{d}/base-decoder.int8.onnx", tokens=f"{d}/base-tokens.txt",
            language=l or "", num_threads=2)

    def _eine(self, x, l):
        m = self.m.setdefault(l, None) or self.neu(l)
        self.m[l] = m
        s = m.create_stream()
        s.accept_waveform(SR, x)
        m.decode_stream(s)
        return s.result

    def sprache(self, x):
        return {self._eine(x[:28 * SR], None).lang.strip("<|>") or "de": 1.0}

    def text(self, x, st, sprache):
        aus = []
        for a, b in stuecke_fein(x, st):
            w = self._eine(x[a:b], sprache).text.split()
            g = np.cumsum([0] + [len(v) + 1 for v in w]) / max(1, sum(len(v) + 1 for v in w))
            aus += [((a + (b - a) * g[i]) / SR, (a + (b - a) * g[i + 1]) / SR, " " + v) for i, v in enumerate(w)]
        return aus


def stuecke_fein(x, st):
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    for t in get_speech_timestamps(x, VadOptions(max_speech_duration_s=28, min_silence_duration_ms=250, speech_pad_ms=100)):
        yield t["start"], t["end"]


def erkenne(engine, x, st):
    """Sprache einer Spur: die fünf längsten Sprachstücke, gewichtet nach Sicherheit und Länge. Im Zweifel Deutsch,
    denn eine falsch geratene Sprache lässt Whisper den Text übersetzen."""
    wahl = {}
    for a, b in sorted(st, key=lambda s: s[0] - s[1])[:5]:
        for l, p in engine.sprache(x[a:b]).items():
            wahl[l] = wahl.get(l, 0) + p * (b - a) / SR
    if not wahl:
        return None
    best = max(wahl, key=wahl.get)
    return "de" if wahl.get("de", 0) >= .6 * wahl[best] else best


# ---------- Sprecher ----------
_trenner = _horcher = None


def _trenner_start(sprecher, geraeusche):
    global _trenner, _horcher
    if not WIN:
        os.nice(5)
    if sprecher:
        _trenner = Trenner(*sprecher)
    if geraeusche:
        _horcher = Horcher(*geraeusche)


def _trenner_block(x):
    return _trenner.block(x.astype(np.float32))[0]


def _abdruck_block(x, zeiten):
    return _trenner.abdruecke(x.astype(np.float32), zeiten)


def _horcher_block(x, woerter):
    return _horcher.block(x.astype(np.float32), woerter)


class Horcher:
    """Geräuscherkennung (CED, trainiert auf AudioSet) in Fenstern von 2 s."""

    def __init__(self, modell, namen):
        import sherpa_onnx as s
        self.t = s.AudioTagging(s.AudioTaggingConfig(model=s.AudioTaggingModelConfig(ced=modell, num_threads=max(1, min(4, (os.cpu_count() or 4) // 2))), labels=namen, top_k=6))

    def block(self, x, woerter):
        """x: ein Block, woerter: [(von, bis)] der gesprochenen Wörter darin. Liefert [(von, bis, Name)]."""
        aus = []
        for a in range(0, max(1, len(x) - SR // 2), SR):
            stueck = x[a:a + 2 * SR]
            if len(stueck) < SR // 2 or np.sqrt(np.mean(stueck ** 2)) < .006:
                continue
            von, bis = a / SR, (a + len(stueck)) / SR
            st = self.t.create_stream()
            st.accept_waveform(SR, stueck)
            gefunden = self.t.compute(st)
            geredet = sum(max(0, min(bis, q) - max(von, p)) for p, q in woerter) / (bis - von)
            for e in gefunden:
                name, ab = GERAEUSCHE.get(e.name, (None, 1))
                if name and e.prob >= ab and (geredet < .35 or name in BEI_SPRACHE or e.prob >= .7):
                    if aus and aus[-1][2] == name and von - aus[-1][1] < 1.5:
                        aus[-1][1] = bis
                    else:
                        aus.append([von, bis, name])
                    break
        return aus


class Trenner:
    """Läuft in eigenem Prozess: sherpa und faster-whisper bringen verschiedene onnxruntime.dll mit."""

    def __init__(self, seg, emb):
        import sherpa_onnx as s
        n = max(1, min(8, (os.cpu_count() or 4) // 2))
        ec = s.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=n)
        self.d = s.OfflineSpeakerDiarization(s.OfflineSpeakerDiarizationConfig(
            segmentation=s.OfflineSpeakerSegmentationModelConfig(
                pyannote=s.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg), num_threads=n),
            embedding=ec, clustering=s.FastClusteringConfig(num_clusters=-1, threshold=0.65),
            min_duration_on=0.25, min_duration_off=0.4))
        self.e = s.SpeakerEmbeddingExtractor(ec)

    def block(self, x):
        """Liste (von, bis, Nummer) und je Nummer Stimmabdruck und Redezeit."""
        r = [(t.start, t.end, t.speaker) for t in self.d.process(x).sort_by_start_time()]
        ab = {}
        for n in {t[2] for t in r}:
            teile = sorted((t for t in r if t[2] == n), key=lambda t: t[0] - t[1])
            st, l = self.e.create_stream(), 0.0
            for a, b, _ in teile:
                if l > 60:
                    break
                b = min(b, a + 20)
                st.accept_waveform(SR, x[int(a * SR):int(b * SR)])
                l += b - a
            st.input_finished()
            if l < .5 or not self.e.is_ready(st):
                continue
            v = np.array(self.e.compute(st))
            ab[n] = (v / np.linalg.norm(v), sum(t[1] - t[0] for t in teile))
        return r, ab

    def abdruecke(self, x, zeiten):
        """Ein Stimmabdruck je Äußerung. Kurze werden um ihre Mitte auf 1,5 s verbreitert."""
        V = np.zeros((len(zeiten), self.e.dim), np.float32)
        for i, (a, b) in enumerate(zeiten):
            if b - a < 1.5:
                a, b = max(0, (a + b) / 2 - .75), (a + b) / 2 + .75
            st = self.e.create_stream()
            st.accept_waveform(SR, x[int(a * SR):int(b * SR)])
            st.input_finished()
            if self.e.is_ready(st):
                v = np.array(self.e.compute(st))
                V[i] = v / (np.linalg.norm(v) + 1e-9)
        return V


def einheiten(woerter, reden=()):
    """Teilt die Wörter in Äußerungen: an Sprecherwechseln laut Segmentierung (reden), Pausen, Satzenden und spätestens
    nach 6 s. Liste von Wortnummern (von, bis)."""
    wer = []
    for a, b, _ in woerter:
        u, n = max(((min(b, q) - max(a, p), n) for p, q, n in reden), default=(0, None))
        # Wörter in einer Lücke der Segmentierung zählen zum Vorgänger, der Schnitt folgt beim nächsten erkannten
        wer.append(n if u > 0 else wer[-1] if wer else None)
    aus, a = [], 0
    for k in range(1, len(woerter) + 1):
        if k == len(woerter) or (wer[k] != wer[k - 1] and None not in (wer[k], wer[k - 1])) \
                or woerter[k][0] - woerter[k - 1][1] > .35 or woerter[k][1] - woerter[a][0] > 6 \
                or re.search(r"[.?!…]$", woerter[k - 1][2].strip()):
            aus.append((a, k))
            a = k
    return aus


def _gruppen(X, k):
    """Spektrales Clustern normierter Stimmabdrücke in k Gruppen."""
    S = X @ X.T
    np.fill_diagonal(S, -2)
    nah = max(2, min(10, len(X) // 3), len(X) // 12)      # je Zeile nur die ähnlichsten Nachbarn
    A = np.zeros_like(S)
    np.put_along_axis(A, np.argsort(S, axis=1)[:, -nah:], 1, axis=1)
    A = (A + A.T) / 2
    d = A.sum(1)
    E = np.linalg.eigh(np.eye(len(X)) - A / np.sqrt(np.outer(d, d)))[1][:, :k]
    E = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)
    m = [E[0]]
    while len(m) < k:
        m.append(E[np.argmin(np.max(E @ np.stack(m).T, axis=1))])
    m = np.stack(m)
    for _ in range(30):
        l = np.argmax(E @ m.T, axis=1)
        m = np.stack([E[l == c].mean(0) if (l == c).any() else m[c] for c in range(k)])
        m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-9
    return l


def personen(V, dauer, anzahl=0, gleich=.81):
    """Ordnet jede Äußerung einer Person zu. V: Stimmabdrücke (normiert, Nullzeile = unbrauchbar), dauer: Sekunden.
    Ohne Vorgabe zählt die größte Gruppenzahl, bei der sich alle Gruppen noch deutlich unterscheiden. Gemessen an einem
    Gespräch Vater/Sohn/Tante: verschiedene Stimmen höchstens 0,80, eine zerteilte Stimme meist ab 0,82."""
    V, dauer = np.asarray(V), np.asarray(dauer)
    brauchbar = np.flatnonzero(np.linalg.norm(V, axis=1) > .5)
    lang = brauchbar[dauer[brauchbar] >= 1.5]
    if len(lang) < 4:
        lang = brauchbar
    if len(lang) < 2 or anzahl == 1:
        return np.zeros(len(V), int)
    if len(lang) > 2000:      # sehr lange Aufnahmen: Gruppen aus einer Stichprobe
        lang = lang[np.linspace(0, len(lang) - 1, 2000).astype(int)]
    mitten = lambda l, k: np.stack([v / (np.linalg.norm(v) + 1e-9) for v in (V[lang][l == c].sum(0) for c in range(k))])
    beste = None
    for k in ([min(anzahl, len(lang))] if anzahl else range(2, min(8, len(lang)) + 1)):
        l = _gruppen(V[lang], k)
        C = mitten(l, k)
        if not anzahl:
            reden = [dauer[lang][l == c].sum() for c in range(k)]
            S = C @ C.T
            np.fill_diagonal(S, -1)
            M = V[lang] @ C.T      # Trennschärfe: wie viel näher liegt jede Äußerung an der eigenen Gruppe als an der nächsten
            eigen = M[np.arange(len(lang)), l]
            M[np.arange(len(lang)), l] = -9
            scharf = np.mean((eigen - M.max(1)) / np.maximum(np.maximum(eigen, M.max(1)), 1e-9))
            if S.max() >= gleich or (S.max() > .5 and scharf < .195) or min(reden) < min(10, .2 * dauer[lang].sum()):
                continue
        beste = C
    return np.zeros(len(V), int) if beste is None else np.argmax(V @ beste.T, axis=1)


# ---------- Zusammensetzen ----------
def abschnitte(woerter, sprecher, rolle):
    aus = []
    for (a, b, w), s in zip(woerter, sprecher):
        l = aus[-1] if aus else None
        text = l and l["text"]
        if l and l["sprecher"] == s and a - l["bis"] < 1.5 and not (
                len(text) > 320 and re.search(r"[.!?…]$", text)) and len(text) < 900:
            l["text"] += w
            l["bis"] = b
            l["w"].append([round(a, 2), round(b, 2), w])
        else:
            aus.append({"von": a, "bis": b, "rolle": rolle, "sprecher": s, "text": w, "w": [[round(a, 2), round(b, 2), w]]})
    for l in aus:
        l["von"], l["bis"], l["text"] = round(l["von"], 2), round(l["bis"], 2), l["text"].strip()
    return [l for l in aus if re.search(r"\w", l["text"])]


def ohne_doppelte(alle, rang):
    """Entfernt, was eine nachrangige Spur nur mitgehört hat (Lautsprecher im Mikrofon, Programm im Gesamtsound)."""
    norm = lambda w: re.sub(r"\W", "", w.lower())
    index = {}
    for l in alle:
        index.setdefault(l["rolle"], []).extend((a, norm(w)) for a, _, w in l["w"])
    for v in index.values():
        v.sort()
    zeiten = {r: np.array([a for a, _ in v]) for r, v in index.items()}
    aus = []
    for l in alle:
        eigene = [norm(w) for _, _, w in l["w"] if norm(w)]
        weg = False
        for r, v in index.items():
            if rang[r] >= rang[l["rolle"]] or len(eigene) < 2:
                continue
            i, j = np.searchsorted(zeiten[r], [l["von"] - 1.5, l["bis"] + 1.5])
            fremd = [w for _, w in v[i:j] if w]
            if fremd:
                m = difflib.SequenceMatcher(None, eigene, fremd, autojunk=False)
                if sum(b.size for b in m.get_matching_blocks()) / len(eigene) >= .7:
                    weg = True
        if not weg:
            aus.append(l)
    return aus


def ueber_spuren(alle, stimmen, rang, reden):
    """Dieselbe Stimme auf zwei Spuren ist eine Person. Spricht sie gerade auf der besseren Spur, hat die andere nur mitgehört.
    reden: je Person die Zeiten. Gemessen: Mitgehörtes liegt über 0,9 und ist zu über 90 % gleichzeitig, die eigene Stimme mit
    Lautsprecher im Hintergrund höchstens bei 0,71 und 62 %. Im Raum klingt es verfärbt, darum zählt Gleichzeitigkeit mit."""
    rolle = lambda k: k.rsplit("-", 1)[0]
    gleichzeitig = lambda x, y: sum(max(0, min(b, d) - max(a, c)) for a, b in x for c, d in y)
    ersatz = {}
    for k, v in stimmen.items():
        dauer = sum(b - a for a, b in reden[k]) or 1
        for z, w in stimmen.items():
            if rang[rolle(z)] < rang[rolle(k)]:
                n = float(np.dot(v, w))
                if n >= .8 or (n >= .5 and gleichzeitig(reden[k], reden[z]) / dauer >= .85):
                    ersatz[k] = z
                    break
    aus = []
    for l in alle:
        z = ersatz.get(l["sprecher"])
        if z:
            if gleichzeitig([(l["von"], l["bis"])], reden[z]) > .5 * (l["bis"] - l["von"]):
                continue
            while z in ersatz:
                z = ersatz[z]
            l["sprecher"] = z
        aus.append(l)
    return aus


def ersetze(abschnitte, regeln):
    """Schreibweisen und Bausteine wie in ymshTalk: nur ganze Wörter, längste zuerst, ein Durchgang.
    Die Wortzeiten ziehen mit, sonst zeigt das Mitlaufen wieder den alten Text."""
    if not regeln:
        return
    nach = {a.lower(): b for a, b in regeln}
    muster = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(a) for a in sorted(nach, key=len, reverse=True)) + r")(?!\w)", re.I)
    for l in abschnitte:
        w = l["w"]
        ganz = "".join(x[2] for x in w)
        for m in reversed(list(muster.finditer(ganz))):
            grenzen = [0]
            for x in w:
                grenzen.append(grenzen[-1] + len(x[2]))
            i = next(k for k in range(len(w)) if grenzen[k + 1] > m.start())
            j = next(k for k in range(len(w)) if grenzen[k + 1] >= m.end())
            neu = w[i][2][:m.start() - grenzen[i]] + nach.get(m.group().lower(), m.group()) + w[j][2][m.end() - grenzen[j]:]
            w[i:j + 1] = [[w[i][0], w[j][1], neu]]
        neu = "".join(x[2] for x in w)
        if neu != ganz:
            l["text"] = neu.strip()


def lade_spur(pfad):
    """FLAC blockweise auf 16 kHz, ganze Spur als int16."""
    r, aus = None, []
    with sf.SoundFile(pfad) as f:
        r = soxr.ResampleStream(f.samplerate, SR, 1, "float32")
        for b in f.blocks(f.samplerate * 30, dtype="float32"):
            aus.append((np.clip(r.resample_chunk(b), -1, 1) * 32767).astype(np.int16))
        aus.append((np.clip(r.resample_chunk(np.zeros(0, np.float32), last=True), -1, 1) * 32767).astype(np.int16))
    return np.concatenate(aus)


def bloecke(x):
    """Schneidet an der leisesten Stelle der letzten 40 s jedes 15-Minuten-Blocks."""
    a = 0
    while a < len(x):
        b = min(a + BLOCK, len(x))
        if len(x) - b < 60 * SR:
            b = len(x)
        else:
            f = np.abs(x[b - 40 * SR:b].astype(np.float32)).reshape(-1, SR // 5).mean(1)
            f = np.convolve(f, np.ones(3), "same")
            b = b - 40 * SR + int(f[1:-1].argmin() + 1) * (SR // 5) + SR // 10
        yield a, b
        a = b


def laut(x):
    """Leise Mikrofone anheben, damit die Spracherkennung sie nicht überhört."""
    x = x.astype(np.float32) / 32768
    s = np.percentile(np.abs(x[::7]), 99.7)
    return x * min(30.0, .5 / s) if s > 2e-4 else x


def lade_modelle(a):
    """Beim Start der App: alles holen, was das erste Transkript braucht."""
    os.makedirs(a["modelle"], exist_ok=True)
    whisper_holen(MODELLE[a["modell"]][1 if MAC else 0], a["modelle"])
    if a["trennen"]:
        sprechermodelle(a["modelle"])
    if a.get("geraeusche"):
        geraeuschmodell(a["modelle"])
    melde(1, fertig=True)


def main(a):
    if a.get("nur_laden"):
        return lade_modelle(a)
    m = json.load(open(os.path.join(a["ordner"], "aufnahme.json"), encoding="utf-8"))
    spuren = [s for s in m["spuren"] if spurdatei(a["ordner"], s["rolle"])]
    os.makedirs(a["modelle"], exist_ok=True)
    engine = (Test if os.environ.get("MITSCHRIFT_TESTWHISPER") else Mlx if MAC else Faster)(a)
    trenne = {s["rolle"] for s in spuren} if a["trennen"] else set()
    trenner, sprecher, horch, toene = None, None, None, []
    if trenne:
        sprecher = sprechermodelle(a["modelle"])
    if a.get("geraeusche"):
        try:
            horch = geraeuschmodell(a["modelle"])
        except (OSError, RuntimeError, tarfile.TarError) as e:
            melde(text="Geräuschmodell nicht geladen, das Transkript entsteht ohne Geräusche", hinweis=str(e)[:300])
    if sprecher or horch:
        import multiprocessing
        trenner = multiprocessing.get_context("spawn").Pool(1, _trenner_start, (sprecher, horch))
    gemischt, fest = a["sprache"] == "gemischt", a["sprache"] if a["sprache"] not in ("auto", "gemischt") else None
    gesamt, alle, namen, stimmen, gesprochen = len(spuren), [], {}, {}, {}
    sprachen, vorige = {}, None
    for nr, s in enumerate(spuren):
        rolle = s["rolle"]
        roh = lade_spur(spurdatei(a["ordner"], rolle))
        woerter, teile, abdruck, sprache = [], [], [], fest
        for k, (von, bis) in enumerate(bloecke(roh)):
            basis = (nr + von / max(1, len(roh))) / gesamt
            teil = (bis - von) / max(1, len(roh)) / gesamt
            zeit = lambda p: melde(basis + teil * p, "Transkribiere" if p < .95 else "Erkenne Sprecher")
            zeit(0)
            x = laut(roh[von:bis])
            st = stuecke(x)
            if not st:
                if horch:
                    toene += [(p + von / SR, q + von / SR, n, rolle) for p, q, n in trenner.apply(_horcher_block, (x.astype(np.float16), []))]
                continue
            if not sprache and not gemischt:
                # je Spur bestimmen: Systemton und Mikrofon können verschiedene Sprachen haben
                if sum(q - p for p, q in st) < 4 * SR and vorige:
                    sprache = vorige
                else:
                    sprache = vorige = erkenne(engine, x, st)
            erstes = len(woerter)
            nebenbei = trenner.apply_async(_trenner_block, (x.astype(np.float16),)) if rolle in trenne else None
            for i in range(0, len(st), 16):
                woerter += [(p + von / SR, q + von / SR, w) for p, q, w in engine.text(x, st[i:i + 16], sprache)]
                zeit(min(1, (i + 16) / len(st)) * (.9 if rolle in trenne or horch else .999))
            if horch:
                gesagt = [(p - von / SR, q - von / SR) for p, q, _ in woerter[erstes:]]
                toene += [(p + von / SR, q + von / SR, n, rolle) for p, q, n in trenner.apply(_horcher_block, (x.astype(np.float16), gesagt))]
            if rolle in trenne and len(woerter) > erstes:
                zeit(.96)
                neue = woerter[erstes:] = sorted(woerter[erstes:], key=lambda w: w[0])
                u = einheiten(neue, [(p + von / SR, q + von / SR, n) for p, q, n in nebenbei.get()])
                zeiten = [(neue[p][0] - von / SR, neue[q - 1][1] - von / SR) for p, q in u]
                abdruck.append(trenner.apply(_abdruck_block, (x.astype(np.float16), zeiten)))
                teile += [(erstes + p, erstes + q) for p, q in u]
        if sprache and woerter:
            sprachen[sprache] = sprachen.get(sprache, 0) + len(woerter)
        wer = [0] * len(woerter)
        if rolle in trenne and teile:
            V = np.concatenate(abdruck)
            zeiten = [(woerter[p][0], woerter[q - 1][1]) for p, q in teile]
            dauer = np.array([q - p for p, q in zeiten])
            gruppe = personen(V, dauer, a["anzahl"])
            for (p, q), n in zip(teile, gruppe):
                wer[p:q] = [int(n)] * (q - p)
            for n in {int(n) for n in gruppe}:      # für den Vergleich mit anderen Aufnahmen
                v = (V[gruppe == n] * dauer[gruppe == n, None]).sum(0)
                gesprochen[f"{rolle}-{n}"] = [z for z, g in zip(zeiten, gruppe) if g == n]
                stimmen[f"{rolle}-{n}"] = [round(float(z), 4) for z in v / (np.linalg.norm(v) + 1e-9)]
        else:
            woerter.sort(key=lambda w: w[0])
        alle += abschnitte(woerter, [f"{rolle}-{n}" for n in wer], rolle)
    rang = {s["rolle"]: 2 if s["rolle"] == "mikrofon" else 1 if s.get("art") != "programm" else 0 for s in spuren}
    alle = sorted(ueber_spuren(ohne_doppelte(alle, rang), stimmen, rang, gesprochen), key=lambda l: l["von"])
    # Personen in der Reihenfolge ihres ersten Auftritts benennen
    nr = 0
    mik = {l["sprecher"] for l in alle if l["rolle"] == "mikrofon"}
    # Eigenes Mikrofon neben Systemsound, und nur eine Person spricht hinein: das ist der Besitzer selbst
    ich = len(mik) == 1 and any(l["rolle"] != "mikrofon" for l in alle) and any(s["rolle"] == "mikrofon" and s.get("art", "mikrofon") == "mikrofon" for s in spuren)
    for l in alle:
        k = l["sprecher"]
        if k not in namen:
            if ich and l["rolle"] == "mikrofon":
                namen[k] = "Ich"
            else:
                nr += 1
                namen[k] = f"Person {nr}"
    ersetze(alle, a.get("regeln"))
    geraeusche = []
    for p, q, n, rolle in sorted(toene):      # dasselbe Geräusch auf zwei Spuren nur einmal
        gleich = next((g for g in geraeusche[-6:] if g["text"] == f"*{n}*" and p < g["bis"] + 1.5), None)
        if gleich:
            gleich["bis"] = max(gleich["bis"], round(q, 2))
        else:
            geraeusche.append({"von": round(p, 2), "bis": round(q, 2), "rolle": rolle, "text": f"*{n}*"})
    aus = {"version": 1, "geraeusche": geraeusche, "sprache": fest or (max(sprachen, key=sprachen.get) if sprachen else "gemischt"), "modell": a["modell"], "sprecher": namen, "stimmen": {k: v for k, v in stimmen.items() if k in namen}, "abschnitte": alle}
    z = os.path.join(a["ordner"], "transkript.json")
    with open(z + ".teil", "w", encoding="utf-8") as f:
        json.dump(aus, f, ensure_ascii=False)
    os.replace(z + ".teil", z)
    melde(1, fertig=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        auftrag = json.loads(sys.argv[1])

        def wache():      # endet mit der App. Kein Lesen von stdin: das blockiert unter Windows Unterprozesse
            import psutil
            while psutil.pid_exists(auftrag["app"]):
                time.sleep(2)
            os._exit(0)

        threading.Thread(target=wache, daemon=True).start()
        if WIN:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        else:
            os.nice(5)
        main(auftrag)
        sys.stdout.flush()
        os._exit(0)
    except Exception as e:
        import traceback
        traceback.print_exc()
        t = str(e)
        if any(w in t.lower() for w in ("connection", "resolve", "getaddrinfo", "max retries", "urlopen", "timed out")):
            t = "Kein Internet. Das Sprachmodell muss einmal geladen werden."
        melde(fehler=t[:300] or type(e).__name__)
        os._exit(1)
