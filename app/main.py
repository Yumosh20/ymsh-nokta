"""ymshNokta: Fenster öffnen und alles starten."""
import json, os, signal, sys, threading, time, traceback, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
from rekorder import Rekorder, datenordner, lies_json, schreibe_json
from server import starten

NAME = "ymshNokta"


def schon_offen(datei):
    d = lies_json(datei)
    if not d:
        return False
    try:
        r = urllib.request.Request(f"http://127.0.0.1:{d['port']}/api/zeigen", b"{}",
                                   {"Content-Type": "application/json", "X-Mitschrift": d["k"]})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=2).read()
        return True
    except Exception:
        return False


def lebt():
    """Zeichen für den Installer: Diese Fassung ist sauber gestartet. Sonst holt er die vorige zurück."""
    from version import VERSION
    try:
        with open(os.path.join(os.path.dirname(HIER), "lebt.txt"), "w", encoding="utf-8") as f:
            f.write(VERSION)
    except OSError:
        pass


def main():
    leise = "--leise" in sys.argv      # nach einem stillen Update: nicht nach vorn, kein Fokus
    datei = os.path.join(datenordner(), "offen.json")
    if schon_offen(datei):
        return
    rek = Rekorder()
    fenster, anzeige = [], []

    def zeigen():
        if fenster:
            import fenster as fensterlage
            fensterlage.zeige(fenster[0])

    def waehlen():
        if fenster:
            import webview
            o = fenster[0].create_file_dialog(webview.FileDialog.FOLDER, directory=rek.cfg["ordner"])
            return o[0] if o else None

    def dateien():
        if fenster:
            import webview
            from eingang import ENDUNGEN
            return fenster[0].create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=(
                "Audio und Video (" + ";".join("*" + e for e in ENDUNGEN) + ")", "Alle Dateien (*.*)"))

    port, k = starten(rek, zeigen, waehlen, dateien, lambda: anzeige and anzeige[0].abgleichen(),
                      lambda: fenster and threading.Timer(0.5, fenster[0].destroy).start())
    schreibe_json(datei, {"port": port, "k": k})
    url = f"http://127.0.0.1:{port}/?k={k}"
    signal.signal(signal.SIGTERM, lambda *a: (rek.stopp(), os._exit(0)))
    if os.environ.get("MITSCHRIFT_OHNE_FENSTER"):
        print(url, flush=True)
        lebt()
        while True:
            time.sleep(1)
    import webview
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("yumosh.mitschrift")
    f = webview.create_window(NAME, url, width=1180, height=780, min_size=(820, 600), background_color="#17181b",
                              minimized=leise)
    fenster.append(f)

    def schliessen():
        if rek.lauf:
            rek.melden("Aufnahme läuft noch. Erst stoppen, dann schließen.", merken=False)
            return False

    f.events.closing += schliessen
    from anzeige import Anzeige
    anzeige.append(Anzeige(rek, f"http://127.0.0.1:{port}/anzeige?k={k}", os.path.join(datenordner(), "anzeige.json"), f))
    f.events.closed += anzeige[0].ende      # sonst hält die Anzeige das Programm offen
    import fenster as fensterlage
    fensterlage.merken(f, os.path.join(datenordner(), "fenster.json"), leise)
    rek.aktuell.vorne = lambda: fensterlage.vorne(f)
    f.events.loaded += lebt
    # erst jetzt: ein vor dem Start angelegtes zweites Fenster bricht bei langsamem Start das Programm ab
    f.events.loaded += anzeige[0].abgleichen
    if not leise:
        f.events.loaded += zeigen      # beim Start nach vorn
    if not os.environ.get("MITSCHRIFT_SIM"):
        import diktat
        threading.Thread(target=diktat.sicherstellen, daemon=True).start()
        rek.schreiber.vorladen()
    webview.start(private_mode=False, storage_path=os.path.join(datenordner(), "fenster"))
    for q in list(rek.quellen.values()):
        q.stopp()
    rek.schreiber.ende()
    # Läuft noch eine Umwandlung, kurz abwarten. Sonst holt der nächste Start sie nach.
    if rek.arbeit.acquire(timeout=120):
        rek.arbeit.release()
    os.remove(datei)
    os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        with open(os.path.join(datenordner(), "fehler.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
        raise
