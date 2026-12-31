"""Macht fertige Aufnahmen klein: FLAC wird zu Opus, sobald das Transkript steht. Rund ein Zehntel des Platzes."""
import os, threading, time

RUHE = float(os.environ.get("MITSCHRIFT_SPARTAKT", 20))


class Sparer:
    def __init__(self, rek):
        self.rek, self.gehoert, self.pech = rek, {}, {}
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        while True:
            time.sleep(RUHE)
            try:
                if self.rek.cfg["sparen"] and not self.rek.lauf:
                    self._runde()
            except Exception as e:
                self.rek.melden(f"Verkleinern hat nicht geklappt: {e}")
                time.sleep(600)

    def _dran(self, m):
        if m["status"] != "fertig" or m.get("rechner") != self.rek.cfg["rechner"] or not any(s.get("datei", "").endswith(".flac") for s in m["spuren"]):
            return False
        # Erst transkribieren, dann verkleinern. Ohne automatisches Transkript einen Tag warten.
        t = m.get("transkript")
        alt = time.time() - os.path.getmtime(os.path.join(self.rek.pfad(m["id"]), "aufnahme.json"))
        if (t or {}).get("zustand") != "fertig" and (t or alt < 86400):
            return False
        return time.monotonic() - self.gehoert.get(m["id"], -1e9) > min(300, RUHE * 15) and self.pech.get(m["id"], 0) < 3

    def _runde(self):
        import opus
        from spur import spurdatei
        for m in self.rek.liste():
            if not self._dran(m):
                continue
            o = self.rek.pfad(m["id"])
            for s in m["spuren"]:
                if self.rek.lauf:
                    return
                p = os.path.join(o, s["rolle"] + ".flac")
                if not os.path.exists(p):
                    continue
                try:
                    with self.rek.arbeit:
                        if os.path.exists(p):
                            opus.verkleinern(p)
                except OSError as e:
                    self.pech[m["id"]] = self.pech.get(m["id"], 0) + 1
                    if self.pech[m["id"]] == 3:
                        self.rek.melden(f"„{m['titel'] or m['kurs'] or m['id']}“ bleibt groß gespeichert: {e}")
                    break
            else:
                if time.monotonic() - self.gehoert.get(m["id"], -1e9) < 60:      # wird gerade doch angehört
                    continue
                with self.rek.arbeit:
                    spuren = [{**s, "datei": s["rolle"] + ".opus"} for s in m["spuren"]]
                    if not all(os.path.exists(os.path.join(o, s["datei"])) for s in spuren if spurdatei(o, s["rolle"])):
                        continue
                    self.rek.meta(m["id"], spuren=spuren)
                    for s in m["spuren"]:
                        try:
                            os.remove(os.path.join(o, s["rolle"] + ".flac"))
                        except FileNotFoundError:
                            pass
                        except PermissionError:      # noch offen: Rest räumt die nächste Runde weg
                            self.rek.meta(m["id"], spuren=[{**x, "datei": x["rolle"] + ".flac"} if x["rolle"] == s["rolle"] else x for x in spuren])
