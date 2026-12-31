"""Eigener Prozess je Tonquelle. Schickt Ton über stdout an die App.

Nachricht: 1 Byte Art, 4 Byte Länge, Daten.
I = Info (JSON), A = Ton (float32 mono), H = Lebenszeichen, E = Fehler (JSON)
Aufruf: quelle.py --liste   oder   quelle.py '<JSON mit art, id, name, kanal>'
"""
import json, os, struct, sys, threading, time, queue

import numpy as np

WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
SIM = os.environ.get("MITSCHRIFT_SIM") == "1"
_aus = sys.stdout.buffer
_lock = threading.Lock()


def sende(art, daten=b""):
    with _lock:
        _aus.write(struct.pack("<cI", art, len(daten)) + daten)
        _aus.flush()


def info(**k):
    sende(b"I", json.dumps(k).encode())


def fehler(text, code="fehler"):
    print(time.strftime("%d.%m. %H:%M:%S"), sys.argv[1][:200], text, file=sys.stderr, flush=True)
    try:
        sende(b"E", json.dumps({"text": str(text), "code": code}).encode())
    except Exception:
        pass
    os._exit(3)


def mono(x, kanaele, kanal):
    """Mischt auf einen Kanal. kanal 0 = alle, sonst 1, 2, ..."""
    if kanaele == 1:
        return x
    x = x.reshape(-1, kanaele)
    if kanal and kanal <= kanaele:
        return x[:, kanal - 1].copy()
    return x[:, :2].mean(axis=1, dtype=np.float32) if not kanal else x[:, 0].copy()


# ---------- Windows ----------
def _wasapi(p):
    import pyaudiowpatch as pa
    api = p.get_host_api_info_by_type(pa.paWASAPI)
    alle = [p.get_device_info_by_index(i) for i in range(p.get_device_count())]
    return api, [d for d in alle if d["hostApi"] == api["index"]]


def _loop(d):
    return bool(d.get("isLoopbackDevice"))


def _rein(name):
    return name.replace(" [Loopback]", "")


def win_sitzungen():
    """(PID, Programm, spielt gerade) aller Ausgabegeräte, nicht nur des Standardgeräts."""
    from pycaw.pycaw import AudioUtilities, IAudioSessionControl2
    aus = []
    try:
        geraete = AudioUtilities.GetAllDevices(0, 1)     # Wiedergabe, aktiv
    except Exception as f:
        print("Nur Standardgerät:", repr(f), file=sys.stderr)
        geraete = [AudioUtilities.GetSpeakers()]
    for g in geraete:
        try:
            e = g.AudioSessionManager.GetSessionEnumerator()
            for i in range(e.GetCount()):
                c = e.GetSession(i).QueryInterface(IAudioSessionControl2)
                aus.append((c.GetProcessId(), c.GetState()))
        except Exception as f:
            print("Gerät übersprungen:", g, repr(f), file=sys.stderr)
    import psutil
    erg = []
    for pid, zustand in aus:
        if pid and pid != os.getpid() and zustand != 2:
            try:
                erg.append((pid, psutil.Process(pid).name(), zustand == 1))
            except psutil.Error:
                pass
    return erg


def wurzel(pid):
    """Oberster Prozess desselben Programms. Er schließt alle Unterprozesse ein (Browser, Discord)."""
    import psutil
    p = psutil.Process(pid)
    n = p.name().lower()
    while True:
        try:
            v = p.parent()
            if not v or v.name().lower() != n:
                return p.pid
        except psutil.Error:
            return p.pid
        p = v


def win_liste():
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    api, devs = _wasapi(p)
    std_in = std_out = None
    for d in devs:
        if d["index"] == api["defaultInputDevice"]:
            std_in = d["name"]
        if d["index"] == api["defaultOutputDevice"]:
            std_out = d["name"]
    mik = [{"art": "mikrofon", "id": d["name"], "name": d["name"], "kanaele": d["maxInputChannels"]}
           for d in devs if d["maxInputChannels"] > 0 and not _loop(d)]
    aus = [{"art": "ausgabe", "id": _rein(d["name"]), "name": _rein(d["name"])} for d in devs if _loop(d)]
    p.terminate()
    prog = []
    try:
        namen = set()
        for _, n, _ in sorted(win_sitzungen(), key=lambda x: (-x[2], x[1].lower())):
            if n.lower() not in namen and "python" not in n.lower():
                namen.add(n.lower())
                prog.append({"art": "programm", "id": n, "name": os.path.splitext(n)[0]})
    except Exception as e:
        print("Programmliste:", repr(e), file=sys.stderr)
    return {"mikrofone": mik, "system": aus + prog, "std_mikrofon": std_in, "std_ausgabe": std_out}


def _win_standard(eingang):
    from pycaw.pycaw import AudioUtilities
    d = AudioUtilities.GetMicrophone() if eingang else AudioUtilities.GetSpeakers()
    return d.GetId() if eingang else d.id


def win_geraet(spec):
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    api, devs = _wasapi(p)
    eingang = spec["art"] == "mikrofon"
    folgt = not spec.get("id")
    if eingang:
        wahl = [d for d in devs if d["maxInputChannels"] > 0 and not _loop(d)
                and (d["index"] == api["defaultInputDevice"] if folgt else d["name"] == spec["id"])]
    else:
        name = spec.get("id")
        if folgt:
            name = next((d["name"] for d in devs if d["index"] == api["defaultOutputDevice"]), None)
        wahl = [d for d in devs if _loop(d) and _rein(d["name"]) == name]
    if not wahl:
        fehler("Gerät nicht gefunden", "weg")
    d = wahl[0]
    rate, ch = int(d["defaultSampleRate"]), int(d["maxInputChannels"])
    q = queue.Queue()

    def cb(daten, n, zeit, status):
        q.put(daten)
        return None, pa.paContinue

    strom = p.open(format=pa.paFloat32, channels=ch, rate=rate, input=True,
                   input_device_index=d["index"], frames_per_buffer=int(rate * 0.02), stream_callback=cb)
    stumm = None
    if not eingang:
        # Lautloser Gegenstrom: ohne ihn liefert Windows bei Stille gar keine Daten
        try:
            o = next(x for x in devs if not _loop(x) and x["maxOutputChannels"] > 0 and x["name"] == _rein(d["name"]))
            oc = int(o["maxOutputChannels"])
            stumm = p.open(format=pa.paFloat32, channels=oc, rate=int(o["defaultSampleRate"]), output=True,
                           output_device_index=o["index"], frames_per_buffer=int(rate * 0.02),
                           stream_callback=lambda i, n, t, s: (bytes(n * oc * 4), pa.paContinue))
        except Exception:
            stumm = None
    info(rate=rate, name=_rein(d["name"]), stetig=eingang or stumm is not None)
    std = None
    if folgt:
        try:
            std = _win_standard(eingang)
        except Exception:
            pass

    def pruefe():
        if not strom.is_active():
            fehler("Gerät getrennt", "weg")
        if std:
            try:
                neu = _win_standard(eingang)
            except Exception:
                return
            if neu != std:
                fehler("Standardgerät gewechselt", "wechsel")

    pumpe(q, ch, spec, pruefe)


def programm_proctap(spec):
    import psutil
    from proctap._native import ProcessLoopback
    ziel = spec["id"].lower()
    treffer = sorted((x for x in win_sitzungen() if x[1].lower() == ziel), key=lambda x: -x[2])
    if treffer:
        pid = wurzel(treffer[0][0])
    else:       # läuft schon, hat aber noch keinen Ton gemacht: trotzdem anhängen
        pid = next((wurzel(p.pid) for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == ziel), None)
    if not pid:
        fehler("Programm ist nicht geöffnet", "weg")
    t = ProcessLoopback(pid)
    if not t.is_process_specific():     # sonst käme heimlich der gesamte Ton
        fehler("Windows gibt den Ton dieses Programms nicht her: " + (t.get_last_error() or "unbekannt"))
    f = t.get_format()
    rate, ch, bits = f["sample_rate"], f["channels"], f["bits_per_sample"]
    t.start()
    print(f"Programm {spec['id']} PID {pid}, Treffer {treffer}, Format {f}", file=sys.stderr, flush=True)
    q = queue.Queue()

    def lesen():
        while True:
            b = t.read()
            if b:
                q.put(b if bits == 32 else (np.frombuffer(b, "<i2").astype("<f4") / 32768).tobytes())
            else:
                time.sleep(0.005)

    info(rate=rate, name=os.path.splitext(spec["id"])[0], stetig=False)
    leser = threading.Thread(target=lesen, daemon=True)
    leser.start()

    def pruefe():
        if not psutil.pid_exists(pid) or not leser.is_alive():
            fehler("Programm beendet", "weg")

    pumpe(q, ch, spec, pruefe)


# ---------- Mac ----------
def mac_liste():
    import sounddevice as sd
    devs = sd.query_devices()
    i, o = sd.default.device
    mik = [{"art": "mikrofon", "id": d["name"], "name": d["name"], "kanaele": d["max_input_channels"]}
           for d in devs if d["max_input_channels"] > 0]
    aus = [{"art": "ausgabe", "id": d["name"], "name": d["name"]} for d in devs if d["max_output_channels"] > 0]
    prog = []
    try:
        import catap
        namen = set()
        for x in catap.list_audio_processes():
            if x.pid != os.getpid() and x.name not in namen and (x.is_outputting or x.is_running) \
                    and x.name != "Unknown" and "python" not in x.name.lower():      # namenlose nicht anbieten
                namen.add(x.name)
                prog.append({"art": "programm", "id": x.name, "name": x.name})
    except Exception:
        pass
    return {"mikrofone": mik, "system": aus + prog,
            "std_mikrofon": devs[i]["name"] if i is not None and i >= 0 else None,
            "std_ausgabe": devs[o]["name"] if o is not None and o >= 0 else None}


def _mac_standard():
    import catap
    return next((d.uid for d in catap.list_audio_devices() if getattr(d, "is_default_input", False)), None)


def mac_mikrofon(spec):
    import sounddevice as sd
    folgt = not spec.get("id")
    if folgt:
        idx = sd.default.device[0]
        if idx is None or idx < 0:
            fehler("Kein Mikrofon vorhanden", "weg")
    else:
        idx = next((i for i, d in enumerate(sd.query_devices())
                    if d["max_input_channels"] > 0 and d["name"] == spec["id"]), None)
        if idx is None:
            fehler("Gerät nicht gefunden", "weg")
    d = sd.query_devices(idx)
    rate, ch = int(d["default_samplerate"]), int(d["max_input_channels"])
    q = queue.Queue()
    strom = sd.RawInputStream(device=idx, samplerate=rate, channels=ch, dtype="float32",
                              blocksize=int(rate * 0.02), callback=lambda b, n, t, s: q.put(bytes(b)))
    strom.start()
    info(rate=rate, name=d["name"], stetig=True)
    std = None
    if folgt:
        try:
            std = _mac_standard()
        except Exception:
            pass

    def pruefe():
        if not strom.active:
            fehler("Gerät getrennt", "weg")
        if std:
            try:
                neu = _mac_standard()
            except Exception:
                return
            if neu and neu != std:
                fehler("Standardgerät gewechselt", "wechsel")

    pumpe(q, ch, spec, pruefe)


def mac_system(spec):
    import catap
    q = queue.Queue()
    form = {}

    def puffer(b):
        form["f"] = b.format
        q.put(b.data)

    if spec["art"] == "programm":
        ps = [x for x in catap.list_audio_processes() if x.name == spec["id"]]
        if not ps:
            fehler("Programm spielt gerade keinen Ton", "weg")
        s = catap.record_processes(ps, on_buffer=puffer, max_pending_buffers=2048)
        name = spec["id"]
    elif spec.get("id"):
        s = catap.record_device(spec["id"], on_buffer=puffer, max_pending_buffers=2048)
        name = spec["id"]
    else:
        s = catap.record_system_audio(on_buffer=puffer, max_pending_buffers=2048)
        name = "Gesamter Systemsound"
    s.start()
    erster = None
    while erster is None:
        try:
            erster = q.get(timeout=0.5)
        except queue.Empty:
            sende(b"H")
            if s.capture_failed:
                fehler("Systemsound abgebrochen", "weg")
    f = form["f"]
    if not f.is_float:
        fehler("Unbekanntes Tonformat")
    info(rate=int(f.sample_rate), name=name, stetig=False)
    q.put(erster)

    def pruefe():
        g = form["f"]
        if s.capture_failed or g.sample_rate != f.sample_rate or g.num_channels != f.num_channels:
            fehler("Systemsound neu verbinden", "wechsel")
        if spec["art"] == "programm" and not any(x.name == spec["id"] for x in catap.list_audio_processes()):
            fehler("Programm beendet", "weg")

    pumpe(q, f.num_channels, spec, pruefe)


# ---------- Nachbildung für Tests ----------
def sim(spec):
    """Testquelle. spec: rate, drift (ppm), freq, luecke [von,bis], tod (s), haenger (s), leise"""
    rate = spec.get("rate", 48000)
    echt = rate * (1 + spec.get("drift", 0) / 1e6)
    info(rate=rate, name=spec.get("name") or "Testquelle", stetig=spec["art"] == "mikrofon")
    t0, n = time.perf_counter(), 0
    block = int(rate * 0.02)
    f = spec.get("freq", 440)
    letzte = 0
    while True:
        t = time.perf_counter() - t0
        if spec.get("tod") and t > spec["tod"]:
            os._exit(9)
        if spec.get("haenger") and t > spec["haenger"]:
            time.sleep(999)
        while n + block <= t * echt:
            s = np.arange(n, n + block) / rate
            n += block
            l = spec.get("luecke")
            if l and l[0] <= n / rate < l[1]:
                continue
            huelle = 0.25 + 0.2 * np.sin(s * 5) * np.sin(s * 1.3)
            sende(b"A", (spec.get("pegel", 1) * huelle * np.sin(2 * np.pi * f * s)).astype("<f4").tobytes())
        if t - letzte > 0.5:
            sende(b"H")
            letzte = t
        time.sleep(0.005)


def sim_liste():
    return {"mikrofone": [{"art": "mikrofon", "id": "Audient iD2", "name": "Audient iD2", "kanaele": 2},
                          {"art": "mikrofon", "id": "Webcam", "name": "Webcam", "kanaele": 1}],
            "system": [{"art": "ausgabe", "id": "Kopfhörer", "name": "Kopfhörer"},
                       {"art": "programm", "id": "Zoom.exe", "name": "Zoom"}],
            "std_mikrofon": "Audient iD2", "std_ausgabe": "Kopfhörer"}


def pumpe(q, kanaele, spec, pruefe):
    kanal = int(spec.get("kanal") or 0)
    letzte = 0
    while True:
        try:
            b = q.get(timeout=0.25)
            while not q.empty():
                b += q.get_nowait()
            sende(b"A", mono(np.frombuffer(b, "<f4"), kanaele, kanal).tobytes())
        except queue.Empty:
            pass
        t = time.perf_counter()
        if t - letzte > 1:
            letzte = t
            sende(b"H")
            pruefe()


def waechter():
    # Schließt die App die Leitung, endet auch dieser Prozess
    try:
        while sys.stdin.buffer.read(1):
            pass
    finally:
        os._exit(0)


def main():
    if sys.argv[1] == "--liste":
        l = sim_liste() if SIM else win_liste() if WIN else mac_liste()
        _aus.write(json.dumps(l).encode())
        _aus.flush()
        os._exit(0)
    if not SIM:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    threading.Thread(target=waechter, daemon=True).start()
    spec = json.loads(sys.argv[1])
    try:
        if SIM:
            sim(spec)
        elif WIN:
            programm_proctap(spec) if spec["art"] == "programm" else win_geraet(spec)
        else:
            mac_mikrofon(spec) if spec["art"] == "mikrofon" else mac_system(spec)
    except (BrokenPipeError, OSError) as e:
        fehler(e)
    except Exception as e:
        fehler(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
