"""Kleine Anzeige über allen Fenstern: Aufnahmestatus und Pegel, ein- und ausschaltbar."""
import json, os, sys, threading, time

from fenster import _notiz

BREITE, KOPF, ZEILE = 280, 46, 40      # bei 100 %, Windows rechnet die Skalierung selbst dazu
NAME = "ymshNokta Anzeige"


def masse(spuren, groesse):
    return round(BREITE * groesse / 100), round((KOPF + ZEILE * max(1, spuren)) * groesse / 100)


def noetig(auto, laeuft, weg):
    """Ohne Automatik immer, sonst nur während einer Aufnahme, deren Pegel man im Hauptfenster nicht sieht."""
    return not auto or bool(laeuft and weg)


def verdeckt(u, dwm, h):
    """Hauptfenster minimiert, versteckt, auf einem anderen Desktop oder ganz von anderen Fenstern bedeckt."""
    import ctypes
    from ctypes import wintypes as w
    if u.IsIconic(h) or not u.IsWindowVisible(h):
        return True
    weg = ctypes.c_int()
    dwm.DwmGetWindowAttribute(w.HWND(h), 14, ctypes.byref(weg), 4)
    if weg.value:
        return True
    r = w.RECT()
    u.GetWindowRect(w.HWND(h), ctypes.byref(r))
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], w.HWND
    u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, ctypes.c_uint], w.HWND
    for a in (.05, .3, .5, .7, .95):
        for b in (.08, .3, .5, .7, .92):
            oben = u.WindowFromPoint(w.POINT(int(r.left + (r.right - r.left) * a), int(r.top + (r.bottom - r.top) * b)))
            if oben and u.GetAncestor(oben, 2) == h:
                return False
    return True


def platz(gemerkt, breite, sichtbar, arbeit):
    """Gemerkte Stelle, solange dort ein Bildschirm ist, sonst oben rechts auf dem Hauptbildschirm."""
    if gemerkt and sichtbar(*gemerkt):
        return tuple(gemerkt)
    links, oben, rechts, unten = arbeit
    return rechts - breite - 24, oben + 24


class Anzeige:
    def __init__(self, rek, url, pfad, haupt=None):
        self.rek, self.url, self.pfad, self.haupt = rek, url, pfad, haupt
        self.f = self.mass = self.win = None      # win: Größe setzen unter Windows
        self.l = threading.RLock()
        self.schluss = False

    def abgleichen(self):
        """Fenster passend zu den Einstellungen öffnen, schließen oder in der Größe ändern."""
        with self.l:
            if self.schluss:
                return
            an, mass = self.rek.cfg["anzeige"], masse(len(self.rek.aktiv()), self.rek.cfg["anzeige_groesse"] or self.rek.cfg["groesse"])
            if an and not self.f:
                self._auf(mass)
            elif not an and self.f:
                f, self.f = self.f, None
                f.destroy()
            elif an and mass != self.mass:
                self.mass = mass
                (self.win or self.f.resize)(*mass)

    def ende(self):
        with self.l:
            self.schluss = True
            f, self.f = self.f, None
        if f:
            f.destroy()

    def _auf(self, mass):
        import webview
        self.mass, self.win = mass, None
        # Mit Automatik unter Windows außerhalb aller Bildschirme anlegen, sonst blitzt sie beim Start auf
        fern = {"x": -32000, "y": -32000} if sys.platform == "win32" and self.rek.cfg["anzeige_auto"] else {}
        f = self.f = webview.create_window(NAME, self.url, width=mass[0], height=mass[1], min_size=(100, 40), resizable=False,
                                           frameless=True, easy_drag=True, on_top=True, focus=False, background_color="#1b1715", **fern)

        def zu():      # von Hand geschlossen (Alt+F4, Cmd+W) zählt wie Ausschalten
            with self.l:
                if self.f is f and not self.schluss:
                    self.f = None
                    self.rek.einstellen({"anzeige": False})

        f.events.closed += zu
        threading.Thread(target=self._lage, args=(f,), daemon=True).start()

    def _lage(self, f):
        try:
            if not f.events.shown.wait(30):
                return
            if sys.platform == "darwin":
                self._mac(f)
            elif sys.platform == "win32":
                self._windows(f)
        except Exception as e:
            _notiz(self.pfad, e)

    def _mac(self, f):
        from PyObjCTools import AppHelper

        def los():      # macOS merkt sich die Stelle selbst
            import AppKit
            w = f.native
            w.setFrameUsingName_(NAME)
            w.setFrameAutosaveName_(NAME)
            w.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
            if w.screen() is None:
                w.center()
            f.resize(*self.mass)
        AppHelper.callAfter(los)
        zuletzt = [True]

        def pruefe():      # NSWindowOcclusionStateVisible fehlt: minimiert, ausgeblendet oder ganz verdeckt
            if self.f is not f:
                return
            h = self.haupt.native
            weg = bool(h.isMiniaturized()) or not h.isVisible() or not h.occlusionState() & 2
            soll = noetig(self.rek.cfg["anzeige_auto"], self.rek.lauf, weg)
            if soll != zuletzt[0]:
                zuletzt[0] = self.rek.anzeige_sichtbar = soll
                f.native.orderFrontRegardless() if soll else f.native.orderOut_(None)
        while self.f is f:
            AppHelper.callAfter(pruefe)
            time.sleep(.4)

    def _windows(self, f):
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.WinDLL("user32")
        u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
        u.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_long]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.MonitorFromRect.argtypes, u.MonitorFromRect.restype = [ctypes.POINTER(w.RECT), w.DWORD], w.HMONITOR
        u.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        h = f.native.Handle.ToInt64()
        u.ShowWindow(h, 0)      # nicht in Taskleiste und Alt+Tab, nimmt nie den Fokus
        u.SetWindowLongW(h, -20, (u.GetWindowLongW(h, -20) | 0x80 | 0x8000000) & ~0x40000)
        dwm = ctypes.WinDLL("dwmapi")
        u.IsIconic.argtypes = u.IsWindowVisible.argtypes = [w.HWND]
        haupt = self.haupt.native.Handle.ToInt64() if self.haupt else None

        def soll():
            auto = self.rek.cfg["anzeige_auto"]
            return noetig(auto, self.rek.lauf, auto and haupt and self.rek.lauf and verdeckt(u, dwm, haupt))
        sichtbar = self.rek.anzeige_sichtbar = soll()
        if sichtbar:
            u.ShowWindow(h, 4)
        u.GetForegroundWindow.restype = w.HWND
        u.SetForegroundWindow.argtypes = [w.HWND]
        import webview
        if u.GetForegroundWindow() == h:      # das Öffnen selbst darf dem Hauptfenster den Fokus nicht nehmen
            u.SetForegroundWindow(webview.windows[0].native.Handle.ToInt64())
        rund = ctypes.c_int(2)
        d = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
        d.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
        d(h, 33, ctypes.byref(rund), 4)
        try:
            with open(self.pfad) as z:
                gemerkt = [int(x) for x in json.load(z)["stelle"]][:2]
        except (OSError, ValueError, KeyError, TypeError):
            gemerkt = None
        r, arbeit = w.RECT(), w.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        u.SystemParametersInfoW(0x30, 0, ctypes.byref(arbeit), 0)
        breite, hoehe = r.right - r.left, r.bottom - r.top
        x, y = platz(gemerkt, breite, lambda x, y: bool(u.MonitorFromRect(ctypes.byref(w.RECT(x, y, x + breite, y + hoehe)), 0)),
                     (arbeit.left, arbeit.top, arbeit.right, arbeit.bottom))
        u.GetDpiForWindow.argtypes = [w.HWND]

        def setze(b, ho):      # nicht f.resize: das aktiviert das Fenster und es verliert den Vordergrund
            s = u.GetDpiForWindow(h) / 96
            u.SetWindowPos(h, -1, 0, 0, round(b * s), round(ho * s), 0x12)

        u.SetWindowPos(h, -1, x, y, 0, 0, 0x11)
        with self.l:
            self.win = setze
            setze(*self.mass)      # auf dem Zielbildschirm kann eine andere Skalierung gelten
        def rahmen():
            # Die Seite im Fenster rechnet Höhe und Breite auf und lag dadurch unten einen Pixel außerhalb:
            # sie bekommt die echte Innenfläche, und den äußersten Rand färbt Windows selbst in der Akzentfarbe.
            i = w.RECT()
            u.GetClientRect(h, ctypes.byref(i))
            self.rek.anzeige_px = [i.right, i.bottom]
            a = self.rek.cfg["akzent"]
            farbe = ctypes.c_uint(int(a[5:7] + a[3:5] + a[1:3], 16))      # Windows will Blau, Grün, Rot
            d(h, 34, ctypes.byref(farbe), 4)

        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        rahmen()
        zuletzt = None
        while self.f is f:
            time.sleep(.3)
            neu = soll()
            if neu != sichtbar and self.f is f:      # nur ein- und ausblenden, nimmt nie den Fokus
                sichtbar = self.rek.anzeige_sichtbar = neu
                u.ShowWindow(h, 4 if neu else 0)
            rahmen()
            u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x13)      # auch über Fenstern, die sich selbst nach vorn setzen
            if self.f is f and u.GetWindowRect(h, ctypes.byref(r)) and r.left > -30000 and [r.left, r.top] != zuletzt:
                zuletzt = [r.left, r.top]
                with open(self.pfad + ".teil", "w") as z:
                    json.dump({"stelle": zuletzt}, z)
                os.replace(self.pfad + ".teil", self.pfad)
