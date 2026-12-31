"""MCP-Anbindung gegen einen nachgebauten Server (stdio, eine JSON-Zeile je Nachricht)."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import mcp

SERVER = r'''
import json, sys
for z in sys.stdin:
    d = json.loads(z)
    if "id" not in d:
        continue
    if d["method"] == "initialize":
        print("Startmeldung, keine JSON-Zeile", flush=True)
        r = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "t", "version": "1"}}
    else:
        a = d["params"]["arguments"]
        r = {"content": [{"type": "text", "text": a["title"] + "|" + a["meta"]["text"]}], "isError": d["params"]["name"] == "kaputt"}
    print(json.dumps({"jsonrpc": "2.0", "id": d["id"], "result": r}), flush=True)
'''

with tempfile.TemporaryDirectory() as t:
    s = os.path.join(t, "server.py")
    open(s, "w", encoding="utf-8").write(SERVER)
    assert mcp.liste(t) == [], "die Vorlage ist ausgeschaltet"
    e = {"name": "Test", "befehl": [sys.executable, s], "werkzeug": "anlegen", "argumente": {"title": "{titel}", "meta": {"text": "{text}"}}}
    assert mcp.rufe(e, {"titel": "Über {text}", "text": "Ärger"}) == "Über Ärger|Ärger" or mcp.rufe(e, {"titel": "A", "text": "Ärger"}) == "A|Ärger"
    for falsch in ({**e, "werkzeug": "kaputt"}, {**e, "befehl": [sys.executable, "-c", "pass"]}, {**e, "befehl": ["gibt-es-nicht-xyz"]}):
        try:
            mcp.rufe(falsch, {"titel": "A", "text": "B"}, frist=10)
            raise AssertionError("kein Fehler: " + str(falsch["befehl"]))
        except mcp.McpFehler:
            pass
    open(os.path.join(t, "integrationen.json"), "w").write("{kaputt")
    try:
        mcp.liste(t)
        raise AssertionError("kaputte Datei nicht gemeldet")
    except mcp.McpFehler:
        pass
print("t_mcp ok")
