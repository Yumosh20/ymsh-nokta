"""Bereich „Diktat“: liest und ändert die Einstellungen von ymshTalk. Diktiert wird weiter dort, als eigener Dienst."""
import json, os, re, shutil, subprocess, sys, time

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
# nur diese Schlüssel ändert ymshNokta, alles andere in der Datei bleibt, wie ymshTalk es geschrieben hat
SCHLUESSEL = {"mode": str, "copy": bool, "insert": bool, "autostart": bool, "history": bool, "fillers": bool, "mic": str, "lang": str, "words": str,
              "hotkey": str, "hotLabel": str, "model": str, "theme": str, "accent": str, "uiScale": int, "stripes": int, "frost": int, "tint": int,
              "mailHotkey": str, "mailHotLabel": str, "linger": int, "fade": int,
              "cancelHotkey": str, "cancelHotLabel": str, "holdCancel": bool,
              "warn": str, "warnMonitors": list}
ERLAUBT = {"mode": ("toggle", "hold"), "lang": ("auto", "de", "tr", "en"), "theme": ("dunkel", "glas", "schwarz", "hell"), "warn": ("aus", "haupt", "alle", "auswahl")}
BEREICH = {"uiScale": (70, 250), "stripes": (0, 100), "frost": (0, 100), "tint": (0, 100), "linger": (0, 5000), "fade": (0, 1000)}


def modelle():
    """Die Modelle, die ymshTalk auf diesem Rechner hat."""
    basis = os.path.expanduser("~/Library/Application Support") if MAC else os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    o = os.environ.get("YUMOSH_TALK_MODELLE") or os.path.join(basis, "YumoshTalk", "models")
    try:
        n = [f[5:-4] for f in os.listdir(o) if f.startswith("ggml-") and f.endswith(".bin") and not f.startswith("ggml-silero")]
    except OSError:
        return []
    return sorted(n, key=lambda x: ("turbo" not in x, x))


def ordner():
    if os.environ.get("YUMOSH_TALK_DATEN"):
        return os.environ["YUMOSH_TALK_DATEN"]
    basis = os.environ.get("APPDATA") if WIN else os.path.expanduser("~/Library/Application Support")
    return os.path.join(basis or os.path.expanduser("~"), "yumosh Talk")


def programm():
    """Die installierte Fassung aus dem Studio-Modul talk, am Mac die App."""
    if MAC:
        p = os.environ.get("YUMOSH_TALK_PROGRAMM") or os.path.expanduser("~/Applications/ymshTalk.app/Contents/MacOS/yumoshTalk")
        return p if os.path.isfile(p) else None
    p = os.environ.get("YUMOSH_TALK_PROGRAMM") or os.path.join(os.path.expanduser("~"), "Developer", "yumosh Talk", "yumoshTalk.exe")
    return p if WIN and os.path.isfile(p) else None


def laeuft():
    if MAC:
        try:
            return subprocess.run(["pgrep", "-x", "yumoshTalk"], capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    if not WIN:
        return False
    try:
        a = subprocess.run(["tasklist", "/nh", "/fi", "imagename eq yumoshTalk.exe"], capture_output=True, timeout=5, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return b"yumoshtalk.exe" in a.lower()


def _lies():
    """None: Datei fehlt. Unlesbares wird nie überschrieben."""
    try:
        with open(os.path.join(ordner(), "einstellungen-v2.json"), encoding="utf-8-sig") as f:
            d = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ValueError("Die Einstellungen von ymshTalk sind gerade nicht lesbar")
    if not isinstance(d, dict):
        raise ValueError("Die Einstellungen von ymshTalk sind unbrauchbar")
    return d


def monitore():
    """Die Bildschirme, wie ymshTalk sie zuletzt gesehen hat."""
    try:
        with open(os.path.join(ordner(), "monitore.json"), encoding="utf-8-sig") as f:
            return [{"name": str(m["name"]), "label": str(m.get("label") or m["name"]), "primary": bool(m.get("primary"))} for m in json.load(f)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def regeln(bausteine):
    """Für Transkripte: Schreibweisen immer, Textbausteine nur, wenn sie für Aufnahmen freigegeben sind."""
    try:
        zeilen = str((_lies() or {}).get("words") or "").split("\n")
    except ValueError:
        return []
    aus = []
    for z in zeilen:
        a, gleich, b = (x.strip() for x in z.partition("="))
        if a and not gleich:
            aus.append([a, a])
        elif a and b and a in bausteine:
            aus.append([a, b.replace("\\n", "\n")])
    return aus


def mailstil():
    try:
        with open(os.path.join(ordner(), "stil-mail.md"), encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return ""


def _schreibe_stil(text):
    if type(text) is not str or len(text) > 20000:
        raise ValueError("Die Stilvorgabe ist zu lang")
    os.makedirs(ordner(), exist_ok=True)
    ziel = os.path.join(ordner(), "stil-mail.md")
    if os.path.exists(ziel):      # die vorige Fassung bleibt liegen
        shutil.copy2(ziel, ziel + ".alt")
    with open(ziel + ".nokta", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(ziel + ".nokta", ziel)


def setze(neu):
    neu = dict(neu)
    if "mailStil" in neu:      # steht in einer eigenen Datei
        _schreibe_stil(neu.pop("mailStil"))
        if not neu:
            return
    for k, v in neu.items():
        if (k not in SCHLUESSEL or type(v) is not SCHLUESSEL[k] or (k in ERLAUBT and v not in ERLAUBT[k])
                or (k in BEREICH and not BEREICH[k][0] <= v <= BEREICH[k][1]) or (k == "accent" and not re.fullmatch("#[0-9a-fA-F]{6}", v))
                or (k == "warnMonitors" and not (len(v) <= 16 and all(type(x) is str and len(x) <= 80 for x in v)))
                or (k in ("hotkey", "hotLabel", "model") and not 0 < len(v) <= 80) or (k in ("mailHotkey", "mailHotLabel", "cancelHotkey", "cancelHotLabel") and len(v) > 80)):      # leer: Taste aus
            raise ValueError(f"Unbekannte Einstellung: {k}")
    d = {**(_lies() or {}), **neu}
    os.makedirs(ordner(), exist_ok=True)
    ziel = os.path.join(ordner(), "einstellungen-v2.json")
    with open(ziel + ".nokta", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    for i in range(20):
        try:
            return os.replace(ziel + ".nokta", ziel)
        except PermissionError:      # ymshTalk oder ein Virenscanner liest gerade
            if i == 19:
                raise
            time.sleep(0.05)


def verlauf(anzahl=30):
    """Die neuesten zuerst, kaputte Zeilen werden übergangen."""
    try:
        with open(os.path.join(ordner(), "verlauf.jsonl"), "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - 200_000))
            zeilen = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    aus = []
    for z in reversed(zeilen):
        try:
            e = json.loads(z)
            aus.append({"zeit": int(e.get("zeit") or 0), "text": str(e["text"]), "abgebrochen": e.get("abgebrochen") is True})
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if len(aus) >= anzahl:
            break
    return aus


def verlauf_leeren():
    """Nichts wird gelöscht: die Datei bekommt nur einen Archivnamen, ymshTalk legt beim nächsten Diktat eine neue an."""
    d = os.path.join(ordner(), "verlauf.jsonl")
    if not os.path.exists(d):
        return None
    stempel = time.strftime("%Y%m%d-%H%M%S")
    name, i = f"verlauf.{stempel}.alt.jsonl", 1
    while os.path.exists(os.path.join(ordner(), name)):
        name, i = f"verlauf.{stempel}-{i}.alt.jsonl", i + 1
    os.replace(d, os.path.join(ordner(), name))
    return name


def verlauf_zurueck(name):
    """Das Archivierte wieder vor das seither Diktierte setzen. Die Archivdatei bleibt liegen."""
    if not re.fullmatch(r"verlauf\.[0-9-]+\.alt\.jsonl", str(name)):
        raise ValueError("Unbekanntes Archiv")
    d = os.path.join(ordner(), "verlauf.jsonl")
    with open(os.path.join(ordner(), name), "rb") as f:
        alt = f.read()
    if alt and not alt.endswith(b"\n"):
        alt += b"\n"
    try:
        with open(d, "rb") as f:
            neu = f.read()
    except FileNotFoundError:
        neu = b""
    with open(d + ".nokta", "wb") as f:
        f.write(alt + neu)
    os.replace(d + ".nokta", d)


def stand():
    try:
        d, fehler = _lies() or {}, None
    except ValueError as e:
        d, fehler = {}, str(e)
    return {"windows": WIN or MAC, "programm": bool(programm()), "laeuft": laeuft(), "fehler": fehler,
            "einstellungen": {k: d[k] for k in SCHLUESSEL if k in d}, "verlauf": verlauf(), "modelle": modelle(), "monitore": monitore(), "mailStil": mailstil()}


def starte(versteckt, umschalten=False, mail=False, warntest=False):
    """versteckt: nur den Dienst im Hintergrund, umschalten: Aufnahme starten oder stoppen, sonst das eigene Fenster."""
    p = programm()
    if not p:
        raise ValueError("ymshTalk fehlt noch. Du findest es auf github.com/Yumosh20/ymsh-talk.")
    args = ["--warn-test"] if warntest else ["--toggle-mail"] if mail else ["--toggle"] if umschalten else ["--hidden"] if versteckt else []
    if MAC and not laeuft() and p.endswith("/Contents/MacOS/yumoshTalk"):
        # Über das System öffnen, sonst gehören Mikrofon und Bedienungshilfen zu ymshNokta statt zu ymshTalk.
        subprocess.Popen(["open", p.rsplit("/Contents/", 1)[0], "--args", *args])
    else:
        subprocess.Popen([p, *args], cwd=os.path.dirname(p))


def sicherstellen():
    """Beim Start von ymshNokta: Das Diktat läuft im Hintergrund mit."""
    if programm() and not laeuft():
        starte(True)
