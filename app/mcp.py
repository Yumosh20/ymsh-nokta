"""Weitere Notiz-Apps über MCP (Model Context Protocol, stdio): Nokta startet den Server der App und ruft ein Werkzeug auf.

Welche Server es gibt, steht nur in daten/integrationen.json auf diesem Rechner, nie in einer Anfrage aus der Oberfläche,
weil dort ein Befehl ausgeführt wird. Gesendet wird nur Text, nie Ton.
"""
import json, os, queue, shutil, subprocess, threading

VORLAGE = [{"name": "Beispiel (umbenennen und an ausschalten)", "aus": True, "befehl": ["npx", "-y", "<paketname-des-mcp-servers>"],
            "umgebung": {}, "werkzeug": "<name-des-werkzeugs>", "argumente": {"title": "{titel}", "content": "{text}"}}]


class McpFehler(ValueError):
    pass


def pfad(daten):
    p = os.path.join(daten, "integrationen.json")
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            json.dump(VORLAGE, f, ensure_ascii=False, indent=1)
    return p


def liste(daten):
    """Die eingeschalteten Einträge. Eine kaputte Datei soll man sehen, nicht still verschlucken."""
    try:
        with open(pfad(daten), encoding="utf-8-sig") as f:
            l = json.load(f)
        return [x for x in l if not x.get("aus") and x["name"] and x["befehl"] and x["werkzeug"]]
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise McpFehler("integrationen.json ist nicht lesbar") from e


def _fuelle(v, werte):
    if isinstance(v, str):
        for k, w in werte.items():
            v = v.replace("{" + k + "}", w)
        return v
    if isinstance(v, dict):
        return {k: _fuelle(x, werte) for k, x in v.items()}
    if isinstance(v, list):
        return [_fuelle(x, werte) for x in v]
    return v


def rufe(eintrag, werte, frist=120):
    """Startet den Server, meldet sich an, ruft das Werkzeug einmal und beendet ihn wieder."""
    befehl = [str(x) for x in eintrag["befehl"]]
    befehl[0] = shutil.which(befehl[0]) or befehl[0]
    try:
        p = subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                             env={**os.environ, **{k: str(v) for k, v in (eintrag.get("umgebung") or {}).items()}},
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        raise McpFehler(f"„{eintrag['name']}“ ließ sich nicht starten: {befehl[0]}") from e
    zeilen = queue.Queue()
    threading.Thread(target=lambda: ([zeilen.put(z) for z in p.stdout], zeilen.put(None)), daemon=True).start()

    def sende(d):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", **d}) + "\n")
        p.stdin.flush()

    def frage(nr, art, d):
        sende({"id": nr, "method": art, "params": d})
        while True:
            z = zeilen.get(timeout=frist)
            if z is None:
                raise McpFehler(f"„{eintrag['name']}“ hat sich beendet, ohne zu antworten")
            try:
                a = json.loads(z)
            except ValueError:
                continue        # manche Server schreiben Meldungen dazwischen
            if isinstance(a, dict) and a.get("id") == nr and "method" not in a:
                if "error" in a:
                    raise McpFehler(f"„{eintrag['name']}“ meldet: {str(a['error'].get('message', ''))[:200]}")
                return a.get("result") or {}

    try:
        frage(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "ymshNokta", "version": "1"}})
        sende({"method": "notifications/initialized"})
        a = frage(2, "tools/call", {"name": eintrag["werkzeug"], "arguments": _fuelle(eintrag.get("argumente") or {}, werte)})
        text = " ".join(x.get("text", "") for x in a.get("content") or [] if isinstance(x, dict)).strip()
        if a.get("isError"):
            raise McpFehler(f"„{eintrag['name']}“ meldet: {text[:200] or 'Fehler'}")
        return text[:200]
    except queue.Empty as e:
        raise McpFehler(f"„{eintrag['name']}“ antwortet nicht") from e
    except OSError as e:
        raise McpFehler(f"„{eintrag['name']}“ hat die Verbindung geschlossen") from e
    finally:
        try:
            p.stdin.close()
            p.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            p.kill()
