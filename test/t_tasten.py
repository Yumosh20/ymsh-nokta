"""W/E/1 und Umbelegen im echten Dienst, unsichtbarer Chrome über das DevTools-Protokoll (ohne Playwright)."""
import json, os, subprocess, sys, tempfile, time
A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"); D = tempfile.mkdtemp(); os.makedirs(D + "/d")
json.dump({"ordner": D + "/n", "hinweis_gelesen": True}, open(D + "/d/einstellungen.json", "w"))
JS = r"""
import {spawn} from 'node:child_process'; import {mkdtempSync, readFileSync, writeFileSync, existsSync} from 'node:fs'; import {tmpdir} from 'node:os';
const [url, foto] = process.argv.slice(2), profil = mkdtempSync(tmpdir() + '/nk-');
const b = spawn('C:/Program Files/Google/Chrome/Application/chrome.exe', ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profil}`, '--window-size=1180,900', 'about:blank']);
const warte = ms => new Promise(r => setTimeout(r, ms));
while (!existsSync(profil + '/DevToolsActivePort')) await warte(100); await warte(300);
const port = readFileSync(profil + '/DevToolsActivePort', 'utf8').split('\n')[0];
const seite = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === 'page');
const ws = new WebSocket(seite.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let nr = 0, fehler = 0; const offen = new Map(), meldungen = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id) offen.get(m.id)?.(m.result); if (m.method === 'Runtime.exceptionThrown') meldungen.push(m.params.exceptionDetails.exception?.description) };
const ruf = (method, params = {}) => new Promise(r => { offen.set(++nr, r); ws.send(JSON.stringify({id: nr, method, params})) });
const js = async a => (await ruf('Runtime.evaluate', {expression: a, returnByValue: true, awaitPromise: true})).result.value;
const wahr = (n, x) => { console.log((x ? 'ok    ' : 'FEHLT ') + n); if (!x) fehler++ };
const taste = async (key, code) => { for (const type of ['keyDown', 'keyUp']) await ruf('Input.dispatchKeyEvent', {type, key, code}); await warte(500) };
try {
  await ruf('Runtime.enable'); await ruf('Page.navigate', {url}); await warte(2500);
  await js("aendereDar('streifen', 80)"); await warte(400);
  await js("document.activeElement.blur()"); await taste('w', 'KeyW'); wahr('W macht rückgängig', await js("dar.streifen === 45"));
  await taste('e', 'KeyE'); wahr('E wiederholt', await js("dar.streifen === 80"));
  wahr('gespeichert', await js("fetch('/api/stand').then(r=>r.json()).then(s=>s.streifen===80)") === true);
  await js("einstellungen(true); document.querySelector('#tasten').closest('details').open = true"); await warte(700);
  await js("document.querySelector('#tasten .taste button').click()"); await taste('q', 'KeyQ'); wahr('umbelegt', await js("dar.tasten.rueck === 'Q'"));
  wahr('Belegung gespeichert', await js("fetch('/api/stand').then(r=>r.json()).then(s=>s.tasten.rueck==='Q')") === true);
  await js("document.querySelector('#tasten').scrollIntoView()"); await warte(300);
  if (foto) writeFileSync(foto, Buffer.from((await ruf('Page.captureScreenshot')).data, 'base64'));
  await js("document.activeElement.blur()"); await taste('q', 'KeyQ'); wahr('neue Taste macht rückgängig', await js("!dar.tasten.rueck"));
  await js("window.__entf = 0; addEventListener('keydown', e => { if (e.key === 'Delete') window.__entf++ })"); await taste('1', 'Digit1'); wahr('1 wirkt wie Entf', await js("window.__entf === 1"));
  await js("einstellungen(false)"); await warte(800);
  const h = () => js("document.querySelector('#spuren canvas').offsetHeight"), h0 = await h();
  const r = await js("(()=>{const r=document.querySelector('#spuren + .teiler').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()");
  const maus = (type, x, y) => ruf('Input.dispatchMouseEvent', {type, x, y, button: 'left', buttons: type === 'mouseReleased' ? 0 : 1, clickCount: 1});
  await maus('mousePressed', r[0], r[1]); await maus('mouseMoved', r[0], r[1] + 60); await maus('mouseReleased', r[0], r[1] + 60); await warte(600);
  wahr(`Kasten höher ${h0} -> ${await h()}`, await h() > h0 + 40);
  wahr('Höhe gespeichert', await js("fetch('/api/stand').then(r=>r.json()).then(s=>s.hoehen.spur>100)") === true);
  await js("document.activeElement.blur()"); await taste('w', 'KeyW'); wahr('Höhe rückgängig', await h() === h0);
  if (foto) writeFileSync(foto, Buffer.from((await ruf('Page.captureScreenshot')).data, 'base64'));
  wahr('keine Fehler ' + meldungen.join(' | '), !meldungen.length);
} catch (e) { console.log('FEHLT Ablauf: ' + e.message); fehler++ } finally { b.kill() }
process.exit(fehler ? 1 : 0);
"""
open(D + "/t.mjs", "w", encoding="utf-8").write(JS)
p = subprocess.Popen([sys.executable, A + "/main.py"], env=dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1"), stdout=subprocess.PIPE, text=True)
try:
    url = p.stdout.readline().strip()
    code = subprocess.run(["node", D + "/t.mjs", url, *sys.argv[1:2]]).returncode
finally:
    p.kill()
sys.exit(code)
