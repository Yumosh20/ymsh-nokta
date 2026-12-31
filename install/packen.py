"""Baut die Pakete für Windows und Mac und das Modul für eine Programmverwaltung: python3 install/packen.py [Zielordner]

Bei jeder neuen Fassung VERSION in app/version.py erhöhen, sonst bieten weder eine Programmverwaltung noch Nokta ein Update an.

Holt uv aus den offiziellen Wheels auf PyPI (Prüfsumme festgeschrieben), sonst kommt alles aus diesem Repository.
"""
import hashlib, json, os, subprocess, sys, tempfile, zipfile

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(W, "app"))
from version import VERSION
UV = "0.14.0"
PRUEF = {"uv.exe": "6f6a56ca3972fb9cee588969bb47ae8578c8a19e484eb3cb6bea3aeaca8f4646", "uv": "3442c0f9e86bdf9bbbe8f8d4cabf52162716644c322886ef75235bc216882f6a"}
PLATTFORM = {"uv.exe": "win_amd64", "uv": "macosx_11_0_arm64"}
STAND = (2026, 1, 1, 0, 0, 0)       # feste Zeit, damit gleicher Inhalt gleiche Pakete ergibt


def hole_uv(name):
    if os.environ.get("NOKTA_UV_ORDNER"):      # schon geladene uv-Programme, Prüfsumme gilt genauso
        with open(os.path.join(os.environ["NOKTA_UV_ORDNER"], name), "rb") as f:
            return pruefe(name, f.read())
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary", ":all:",
                        "--platform", PLATTFORM[name], "-d", t, f"uv=={UV}"], check=True)
        with zipfile.ZipFile(os.path.join(t, os.listdir(t)[0])) as z:
            b = z.read(next(n for n in z.namelist() if n.endswith("/scripts/" + name)))
    return pruefe(name, b)


def pruefe(name, b):
    h = hashlib.sha256(b).hexdigest()
    if h != PRUEF[name]:
        raise SystemExit(f"{name}: Prüfsumme passt nicht ({h})")
    return b


def version_json(ziel):
    """Darüber finden installierte Fassungen ihr Update. Eine vorhandene APK im selben Ordner zählt mit."""
    d = {}
    for n in ("yumosh-Nokta-Windows.zip", "yumosh-Nokta-Mac.zip", "yumosh-Nokta.apk"):
        if os.path.exists(os.path.join(ziel, n)):
            with open(os.path.join(ziel, n), "rb") as f:
                b = f.read()
            d[n] = {"groesse": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    with open(os.path.join(W, "NEUES.md"), encoding="utf-8") as f:
        text = f.read().strip()
    with open(os.path.join(ziel, "version.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": VERSION, "text": text, "dateien": d}, f, ensure_ascii=False, indent=1)


def modul_json():
    def seite(menge, einrichten, ende):
        return {"ziele": [{"von": "app", "nach": "{NOKTA}/app"}, {"von": "studio", "nach": "{NOKTA}/studio"}],
                "schliessen": ["yumosh Nokta"], "einrichten": einrichten, "austragen": ["{NOKTA}/studio/" + ende],
                "hinweis": f"Lädt beim ersten Mal Python-Pakete aus dem Internet (rund {menge})."}
    w = seite("1,5 GB", ["dateien/installieren.ps1", "-Studio"], "entfernen.ps1")
    m = seite("400 MB", ["Installieren.command", "studio"], "entfernen.sh")
    return json.dumps({"id": "nokta", "name": "ymshNokta", "gruppe": "Aufnahme", "version": VERSION,
                       "text": "Nimmt Vorlesungen und Meetings lokal auf und schreibt das Transkript mit Sprechern. Aufnahmen und Einstellungen bleiben beim Aktualisieren erhalten.",
                       "windows": w, "macos": m}, ensure_ascii=False, indent=1).encode()


def packe(system, uv, dateien, ziel):
    kopf, n = f"yumosh Nokta {system}/" if system != "Studio" else "", 0
    with zipfile.ZipFile(ziel, "w") as z:
        def rein(name, b, ausfuehrbar=False):
            nonlocal n
            i = zipfile.ZipInfo(kopf + name, STAND)
            i.compress_type, i.create_system = zipfile.ZIP_DEFLATED, 3
            i.external_attr = (0o100755 if ausfuehrbar else 0o100644) << 16
            z.writestr(i, b, compresslevel=9)
            n += 1
        for r, d, fs in os.walk(os.path.join(W, "app")):
            d[:] = sorted(x for x in d if x != "__pycache__")
            for f in sorted(fs):
                p = os.path.join(r, f)
                rein(os.path.relpath(p, W).replace(os.sep, "/"), open(p, "rb").read())
        for quelle, name in dateien.items():
            rein(name, open(os.path.join(W, quelle), "rb").read(), name.endswith((".command", ".sh")))
        for u in uv:
            rein("dateien/" + u, hole_uv(u), True)
        if system == "Studio":
            rein("modul.json", modul_json())
    print(os.path.basename(ziel), f"{os.path.getsize(ziel) / 1e6:.1f} MB,", n, "Dateien")


if __name__ == "__main__":
    ziel = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(W, "fertig"))
    os.makedirs(ziel, exist_ok=True)
    rad = {"install/pakete/proxy_tools-0.1.0-py3-none-any.whl": "dateien/pakete/proxy_tools-0.1.0-py3-none-any.whl",
           "LIZENZEN.md": "LIZENZEN.md"}
    win = {"install/Installieren.bat": "Installieren.bat", "install/Deinstallieren.bat": "Deinstallieren.bat",
          "install/installieren.ps1": "dateien/installieren.ps1", "install/pakete-windows.txt": "dateien/pakete-windows.txt", **rad}
    mac = {"install/Installieren.command": "Installieren.command", "install/pakete-mac.txt": "dateien/pakete-mac.txt", **rad}
    packe("Windows", ["uv.exe"], win, os.path.join(ziel, "yumosh-Nokta-Windows.zip"))
    packe("Mac", ["uv"], mac, os.path.join(ziel, "yumosh-Nokta-Mac.zip"))
    bat = {"install/Installieren.bat", "install/Deinstallieren.bat"}
    packe("Studio", ["uv.exe", "uv"], {**{k: v for k, v in win.items() if k not in bat}, **mac,
          "install/studio/entfernen.ps1": "studio/entfernen.ps1", "install/studio/entfernen.sh": "studio/entfernen.sh"}, os.path.join(ziel, "nokta.ymod"))
    version_json(ziel)
