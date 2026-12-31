"""macOS-Freigaben: was fehlt und wofür, mit einem Knopf je Freigabe. Der Stand wird ohne Systemdialog
abgefragt, gefragt wird nur auf Knopfdruck. Außerhalb des Macs ist die Liste leer.

stand: ok, fehlt, offen (noch nie gefragt) oder unbekannt (macOS verrät ihn nicht)."""
import ctypes, os, shlex, subprocess, sys

MAC = sys.platform == "darwin"
SEITE = "x-apple.systempreferences:com.apple.preference.security?"
ANKER = {"mikrofon": "Privacy_Microphone", "systemton": "Privacy_AudioCapture",
         "ordner": "Privacy_FilesAndFolders", "netz": "Privacy_LocalNetwork"}
# Öffnet die Quelle eine Sekunde lang, damit macOS fragt
PROBE = {"mikrofon": "import time, sounddevice as sd\ns = sd.RawInputStream(); s.start(); time.sleep(1)",
         "systemton": "import time, catap\ns = catap.record_system_audio(on_buffer=lambda b: None); s.start(); time.sleep(1); s.stop()"}


def mikrofon():
    try:
        import objc
        objc.loadBundle("AVFoundation", {}, bundle_path="/System/Library/Frameworks/AVFoundation.framework")
        s = objc.lookUpClass("AVCaptureDevice").authorizationStatusForMediaType_("soun")
        return {0: "offen", 3: "ok"}.get(s, "fehlt")
    except Exception:
        return "unbekannt"


def systemton():
    """Dafür gibt es keine öffentliche Abfrage. Die private fragt nur ab und zeigt nichts."""
    try:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        tcc = ctypes.CDLL("/System/Library/PrivateFrameworks/TCC.framework/TCC")
        tcc.TCCAccessPreflight.argtypes, tcc.TCCAccessPreflight.restype = [ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int
        s = cf.CFStringCreateWithCString(None, b"kTCCServiceAudioCapture", 0x08000100)      # bleibt für die Laufzeit
        return {0: "ok", 1: "fehlt", 2: "offen"}.get(tcc.TCCAccessPreflight(s, None), "unbekannt")
    except Exception:
        return "unbekannt"


def geschuetzt(pfade, heim=None):
    """Die Ordner darunter, für die macOS eigens fragt."""
    heim = heim or os.path.expanduser("~")
    wurzeln = [os.path.join(heim, n) for n in ("Documents", "Downloads", "Desktop")]
    return [p for p in dict.fromkeys(pfade) if any(p == w or p.startswith(w + os.sep) for w in wurzeln)]


def lesbar(pfad):
    try:
        with os.scandir(pfad):
            return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def liste(ordner=()):
    if not MAC:
        return []
    z = lambda i, name, wofuer, stand, hinweis="": {"id": i, "name": name, "wofuer": wofuer, "stand": stand, "hinweis": hinweis}
    aus = [z("mikrofon", "Mikrofon", "Deine Stimme aufnehmen.", mikrofon()),
           z("systemton", "Systemaudio-Aufnahme", "Den Ton von Online-Vorlesungen und Meetings aufnehmen.", systemton())]
    for p in geschuetzt(ordner):
        aus.append(z("ordner", "Ordner " + os.path.basename(p), "Aufnahmen dort lesen und speichern.", "ok" if lesbar(p) else "fehlt"))
    aus.append(z("netz", "Lokales Netzwerk", "Nur für „Handy verbinden“: das Handy im selben WLAN finden.", "unbekannt",
                 "Den Stand verrät macOS nicht; dort muss ymshNokta an sein."))
    return aus


def anfordern(kennung, stand_vorher=None):
    """Noch nie gefragt: macOS fragen lassen. Sonst die passende Einstellungsseite öffnen."""
    if kennung not in ANKER:
        raise ValueError("Unbekannte Freigabe")
    if not MAC:
        return
    if kennung in PROBE:
        stand = stand_vorher or {"mikrofon": mikrofon, "systemton": systemton}[kennung]()
        if stand == "offen":
            subprocess.Popen([sys.executable, "-c", PROBE[kennung]])
            return
    subprocess.Popen(["open", SEITE + ANKER[kennung]])


def neustart(app=None):
    """Öffnet ymshNokta wieder, sobald dieser Prozess zu Ende ist."""
    app = app or os.path.expanduser("~/Applications/ymshNokta.app")
    subprocess.Popen(["/bin/sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.5; done; open {shlex.quote(app)}"],
                     start_new_session=True)
