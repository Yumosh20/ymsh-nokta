"""Merkt sich Größe, Position und Vollbild des Fensters, auch über mehrere Bildschirme."""
import json, os, sys, threading, time


def vorne(f):
    """Wird gerade in diesem Fenster gearbeitet?"""
    try:
        if sys.platform == "win32":
            import ctypes
            u = ctypes.WinDLL("user32")
            u.GetForegroundWindow.restype = ctypes.c_void_p
            return u.GetForegroundWindow() == f.native.Handle.ToInt64()
        if sys.platform == "darwin":
            from AppKit import NSApp
            return bool(NSApp.isActive())
    except Exception:
        pass
    return False


def merken(f, pfad, leise=False):
    f.events.shown += lambda: _start(f, pfad, leise)
    if sys.platform == "win32":
        f.events.closing += lambda: _sichern(f, pfad)


def zeige(f):
    """Nach vorn holen, ohne ein maximiertes Fenster zu verkleinern."""
    if sys.platform != "win32":
        f.restore()
        return f.show()
    ctypes, u, _ = _win()
    h = f.native.Handle.ToInt64()
    u.IsIconic.argtypes = u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x43)      # kurz ganz nach oben, Windows verweigert sonst oft den Vordergrund
    u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x43)
    u.SetForegroundWindow(h)


def _start(f, pfad, leise=False):
    try:
        if sys.platform == "darwin":
            from PyObjCTools import AppHelper
            name = "yumosh Mitschrift"

            def mac():      # macOS sichert ab hier selbst und holt das Fenster auf einen sichtbaren Bildschirm
                f.native.setFrameUsingName_(name)
                f.native.setFrameAutosaveName_(name)
            AppHelper.callAfter(mac)
        elif sys.platform == "win32":
            try:
                _aussehen(f)
            except Exception as e:
                _notiz(pfad, e)
            _holen(f, pfad, leise)

            def lauf():     # auch zwischendurch, falls das Programm hart beendet wird
                while True:
                    time.sleep(3)
                    _sichern(f, pfad)
            threading.Thread(target=lauf, daemon=True).start()
    except Exception as e:
        _notiz(pfad, e)


def _notiz(pfad, e):
    try:
        with open(os.path.join(os.path.dirname(pfad), "fehler.log"), "a", encoding="utf-8") as d:
            d.write(f"Fenster: {e!r}\n")
    except OSError:
        pass


def _aussehen(f):
    """Eigenes Symbol in Titel- und Taskleiste statt des allgemeinen, dazu eine dunkle Titelleiste."""
    import ctypes
    u, h = ctypes.WinDLL("user32"), f.native.Handle.ToInt64()
    u.LoadImageW.argtypes, u.LoadImageW.restype = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint], ctypes.c_void_p
    u.SendMessageW.argtypes, u.SendMessageW.restype = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p], ctypes.c_ssize_t
    bild = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
    for art, breite in ((0, 32), (1, 64)):
        i = u.LoadImageW(None, bild, 1, breite, breite, 0x10)
        if i:
            u.SendMessageW(h, 0x80, art, i)
    an = ctypes.c_int(1)
    d = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    d.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    d(h, 20, ctypes.byref(an), 4)


def _win():
    import ctypes
    from ctypes import wintypes as w

    class Rechteck(ctypes.Structure):
        _fields_ = [(n, ctypes.c_int32) for n in ("left", "top", "right", "bottom")]

    class Lage(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("showCmd", ctypes.c_uint32),
                    ("ecken", ctypes.c_int32 * 4), ("normal", Rechteck)]
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetWindowPlacement.argtypes = u.SetWindowPlacement.argtypes = [w.HWND, ctypes.POINTER(Lage)]
    u.MonitorFromRect.argtypes, u.MonitorFromRect.restype = [ctypes.POINTER(Rechteck), w.DWORD], w.HMONITOR
    l = Lage()
    l.length = ctypes.sizeof(Lage)
    return ctypes, u, l


def zustand(show, flags, links, oben, rechts, unten):
    """Aus der Windows-Angabe wird das, was gespeichert wird. Minimiert zählt nie."""
    voll = show == 3 or (show == 2 and bool(flags & 2))
    return {"rechteck": [links, oben, rechts, unten], "voll": voll}


def brauchbar(d):
    try:
        l, o, r, u = (int(x) for x in d["rechteck"])
    except (KeyError, TypeError, ValueError):
        return False
    return r - l >= 300 and u - o >= 200


_letzter = None


def _sichern(f, pfad):
    global _letzter
    try:
        ctypes, u, l = _win()
        if not u.GetWindowPlacement(f.native.Handle.ToInt64(), ctypes.byref(l)):
            return
        n = l.normal
        d = zustand(l.showCmd, l.flags, n.left, n.top, n.right, n.bottom)
        if d != _letzter and brauchbar(d):
            with open(pfad + ".teil", "w") as z:
                json.dump(d, z)
            os.replace(pfad + ".teil", pfad)
            _letzter = d
    except Exception as e:
        _notiz(pfad, e) if _letzter is None else None


def _holen(f, pfad, leise=False):
    try:
        with open(pfad) as z:
            d = json.load(z)
    except (OSError, ValueError):
        return
    if not brauchbar(d):
        return
    ctypes, u, l = _win()
    h = f.native.Handle.ToInt64()
    u.GetWindowPlacement(h, ctypes.byref(l))
    l.normal.left, l.normal.top, l.normal.right, l.normal.bottom = d["rechteck"]
    if not u.MonitorFromRect(ctypes.byref(l.normal), 0):
        return      # der Bildschirm ist nicht mehr da, dann mittig auf dem Hauptbildschirm bleiben
    l.flags, l.showCmd = 0, 3 if d.get("voll") else 1
    if leise:      # minimiert lassen, ohne zu aktivieren; beim Öffnen kommt die gemerkte Lage
        l.flags, l.showCmd = 2 if d.get("voll") else 0, 7
    u.SetWindowPlacement(h, ctypes.byref(l))
