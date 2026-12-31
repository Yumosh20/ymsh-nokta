"""Klickt die Oberfläche durch und macht Bilder."""
import json, os, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright
A = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"); D = tempfile.mkdtemp(); os.makedirs(D + "/d")
json.dump({"ordner": D + "/yumosh Mitschrift", "hinweis_gelesen": True}, open(D + "/d/einstellungen.json", "w"))
p = subprocess.Popen([sys.executable, A + "/main.py"], env=dict(os.environ, MITSCHRIFT_DATEN=D + "/d", MITSCHRIFT_SIM="1", MITSCHRIFT_OHNE_FENSTER="1"), stdout=subprocess.PIPE, text=True)
url = p.stdout.readline().strip(); fehler = []
with sync_playwright() as w:
    b = w.chromium.launch(executable_path="/opt/pw-browsers/chromium" if os.path.isfile("/opt/pw-browsers/chromium") else None, args=["--autoplay-policy=no-user-gesture-required"])
    s = b.new_page(viewport={"width": 1180, "height": 780}); s.on("pageerror", lambda e: fehler.append(str(e))); s.on("console", lambda m: m.type == "error" and fehler.append(m.text))
    s.goto(url); s.fill("#kurs", "Kurs A (Beispiel)"); s.fill("#titel", "Filmkorn und ISO")
    s.wait_for_timeout(4000); assert s.locator(".urteil.gut").count() == 2, s.locator(".urteil").all_inner_texts()
    s.click("#testton"); s.wait_for_function("document.getElementById('testtext').textContent.startsWith('Systemsound kommt')")
    s.click("#rec"); s.wait_for_timeout(6000); s.screenshot(path="/tmp/ui1.png")
    s.click("#mehr"); s.wait_for_timeout(2500); assert s.locator("#spuren .spur").count() == 3 and "auch in der Spur" in s.inner_text("#doppelt"); s.screenshot(path="/tmp/ui4.png")
    s.select_option(".spur:nth-child(1) select", label="Webcam"); s.wait_for_timeout(1500)
    s.click("#pause"); s.wait_for_timeout(700); t = s.inner_text("#zeit"); s.wait_for_timeout(1500); assert s.inner_text("#zeit") == t; s.click("#pause"); s.wait_for_timeout(1500)
    s.click("#rec"); s.wait_for_selector("#play", state="visible"); s.wait_for_timeout(700)
    s.click("#play"); s.wait_for_timeout(2500); s.click(".mute >> nth=1"); s.screenshot(path="/tmp/ui2.png")
    k = s.evaluate("Object.values(ton).map(a=>[a.currentTime,a.muted,a.error&&a.error.code])"); print("Wiedergabe", k); assert len(k) == 3 and abs(k[2][0] - k[0][0]) < .15; assert k[0][0] > 1.5 and abs(k[0][0] - k[1][0]) < .15 and k[1][1]
    s.locator(".welle canvas").first.click(position={"x": 600, "y": 40}); s.wait_for_timeout(400); print("Sprung", s.inner_text("#stelle"))
    s.fill("#atitel", "Neuer Titel"); s.press("#atitel", "Enter"); s.wait_for_timeout(500); assert "Neuer Titel" in s.inner_text("#liste")
    for g, k in ((150, "#groesser"), (70, "#kleiner")):
        s.eval_on_selector("#gwert", "e => e.click()")
        for _ in range(abs(g - 100) // 10): s.eval_on_selector(k, "e => e.click()")
        s.wait_for_timeout(300); s.screenshot(path=f"/tmp/g{g}.png")
        h = s.evaluate("document.querySelector('#unten').getBoundingClientRect().bottom / innerHeight * (window.x||1)"); print("Größe", s.text_content("#gwert"), round(h, 2))
        c = s.locator(".welle canvas").first; b_ = c.bounding_box(); s.mouse.click(b_["x"] + b_["width"] / 2, b_["y"] + 20); s.wait_for_timeout(300)
        q = s.evaluate("haupt().currentTime / offen.dauer"); assert .45 < q < .55, q
    s.reload(); s.wait_for_timeout(800); assert s.text_content("#gwert") == "70 %"; s.eval_on_selector("#gwert", "e => e.click()"); s.click(".eintrag")
    s.set_viewport_size({"width": 820, "height": 600}); s.click("#neu"); s.wait_for_timeout(1500); s.click(".weg >> nth=2"); s.wait_for_timeout(600); assert s.locator("#spuren .spur").count() == 2; s.click(".weg >> nth=0"); s.wait_for_timeout(1200); assert s.locator("#spuren .spur").count() == 1; s.click("#mikrein"); s.wait_for_timeout(1200); assert s.locator("#spuren .spur").count() == 2 and not s.is_visible("#mikrein"); s.screenshot(path="/tmp/ui3.png")
    s.click(".eintrag"); s.click("#loeschen"); s.wait_for_timeout(200); s.click("#frage .gefahr"); s.wait_for_timeout(800); print("Nach Löschen:", s.inner_text("#liste"))
    b.close()
p.kill(); print("Fehler:", fehler); sys.exit(bool(fehler))
