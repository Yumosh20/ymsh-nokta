#!/bin/bash
set -e
TAUSCH=
trap 'fehler $LINENO' ERR
fehler() {
  trap - ERR; set +e
  if [ -n "$TAUSCH" ]; then rm -rf "$Z/app"; mv "$Z/app.alt" "$Z/app"; fi      # alte Fassung zurück
  if [ "$ART" = update ]; then echo "Fehler in Zeile $1"; pgrep -f "$Z/app/main.py" >/dev/null || starte; exit 1; fi
  echo; echo "Fehler in Zeile $1. Schick mir bitte die Ausgabe."; exit 1
}
starte() {      # macOS hält die App nach dem Schließen manchmal noch kurz für offen, dann tut open nichts
  for n in "" "" -n -n; do
    if [ "$LEISE" = leise ]; then open -g $n "$A" --args --leise; else open $n "$A"; fi
    for i in 1 2 3 4 5 6 7 8; do sleep 1; if pgrep -f "$Z/app/main.py" >/dev/null; then echo "Gestartet"; return 0; fi; done
    echo "Start ohne Wirkung, noch einmal"
  done
}
ART="$1"   # "studio": Aufruf aus yumosh Studio, app liegt schon am Ziel, kein Programmstart. "update": aus Nokta selbst. Beide ohne Rückfragen
LEISE="$2"   # "leise": nach stillem Update nicht nach vorn
Q="$(cd "$(dirname "$0")" && pwd)"
S="$HOME/Library/Application Support"
D="$S/yumosh Mitschrift"; [ -d "$D" ] || D="$S/yumosh Nokta"   # früherer Name, vorhandene Daten weiter benutzen
Z="$D/programm"
A="$HOME/Applications/ymshNokta.app"
[ "$(uname -m)" = arm64 ] || { echo "Nur für Macs mit Apple-Chip."; exit 1; }
[ "$(printf '14.4\n%s\n' "$(sw_vers -productVersion)" | sort -V | head -1)" = 14.4 ] || { echo "Braucht macOS 14.4 oder neuer."; exit 1; }
if [ "$ART" = update ]; then for i in $(seq 60); do pgrep -f "$Z/app/main.py" >/dev/null || break; sleep 1; done; fi
while pgrep -f "$Z/app/main.py" >/dev/null; do
  [ -n "$ART" ] && { echo "ymshNokta ist noch offen. Bitte zuerst schließen."; exit 1; }
  read -rp "ymshNokta ist noch offen. Bitte schließen und Enter drücken "
done
mkdir -p "$Z" "$HOME/Applications"
if [ "$ART" != studio ]; then
  echo "Kopiere Programm"
  rm -rf "$Z/app.alt"
  if [ "$ART" != update ]; then rm -rf "$Z/studio"; else cp "$Z/pakete-mac.txt" "$Z/pakete-mac.txt.alt" 2>/dev/null || true; fi      # beim Update bleibt, was Studio kennt
  if [ -d "$Z/app" ]; then mv "$Z/app" "$Z/app.alt"; TAUSCH=1; fi
  cp -R "$Q/app" "$Z/app"
fi
cp "$Q/dateien/uv" "$Q/dateien/pakete-mac.txt" "$Z/"
xattr -dr com.apple.quarantine "$Z" 2>/dev/null || true
chmod +x "$Z/uv"
export UV_PYTHON_INSTALL_DIR="$Z/python"
PY="$Z/umgebung/bin/python"
if [ ! -x "$PY" ]; then echo "Lade Python"; "$Z/uv" venv --quiet --python-preference only-managed --python 3.12 "$Z/umgebung"; fi
echo "Lade Pakete (beim ersten Mal rund 400 MB)"
"$Z/uv" pip sync --python "$PY" --only-binary :all: --find-links "$Q/dateien/pakete" --require-hashes "$Z/pakete-mac.txt"
# Hülle unter altem Namen nur umbenennen: ihr Inhalt bleibt, damit macOS die Freigaben behält
for n in "yumosh Nokta" "yumosh Mitschrift"; do
  if [ -d "$HOME/Applications/$n.app" ] && [ ! -e "$A" ]; then mv "$HOME/Applications/$n.app" "$A"; fi
done
# Die App-Hülle nur einmal anlegen, sonst vergisst macOS die Freigaben
if [ ! -f "$A/Contents/Info.plist" ]; then
  mkdir -p "$A/Contents/MacOS" "$A/Contents/Resources"
  cp "$Z/app/icon.icns" "$A/Contents/Resources/icon.icns"
  cat > "$A/Contents/Info.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>ymshNokta</string>
<key>CFBundleDisplayName</key><string>ymshNokta</string>
<key>CFBundleIdentifier</key><string>de.yumosh.mitschrift</string>
<key>CFBundleExecutable</key><string>start</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSMinimumSystemVersion</key><string>14.4</string>
<key>LSArchitecturePriority</key><array><string>arm64</string></array>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>Nimmt deine Vorlesungen und Meetings über das Mikrofon auf.</string>
<key>NSAudioCaptureUsageDescription</key><string>Nimmt den Ton von Online-Vorlesungen und Meetings auf.</string>
</dict></plist>
P
  cat > "$A/Contents/MacOS/start" <<'S'
#!/bin/bash
S="$HOME/Library/Application Support"
Z="$S/yumosh Mitschrift/programm"; [ -d "$Z" ] || Z="$S/yumosh Nokta/programm"
exec "$Z/umgebung/bin/python" "$Z/app/main.py" "$@"
S
  chmod +x "$A/Contents/MacOS/start"
  codesign --force -s - "$A"
fi
if [ "$ART" = studio ]; then echo "ymshNokta ist eingerichtet"; exit 0; fi
if [ "$ART" = update ]; then
  mv -f "$Z/lebt.txt" "$Z/lebt.alt.txt" 2>/dev/null || true
  V="$(sed -n 's/.*VERSION = "\([0-9.]*\)".*/\1/p' "$Z/app/version.py")"
  starte || true
  i=0; while [ $i -lt "${NOKTA_STARTFRIST:-120}" ] && [ "$(cat "$Z/lebt.txt" 2>/dev/null)" != "$V" ]; do sleep 1; i=$((i+1)); done
  if [ "$(cat "$Z/lebt.txt" 2>/dev/null)" != "$V" ]; then
    trap - ERR; set +e
    echo "Version $V startet nicht, die vorige kommt zurück"
    pkill -f "$Z/app/main.py"; sleep 2
    [ -d "$Z/app.alt" ] || exit 1
    mv "$Z/app" "$Z/app.kaputt-$V-$(date +%Y%m%d%H%M%S)"; mv "$Z/app.alt" "$Z/app"
    if [ -f "$Z/pakete-mac.txt.alt" ]; then cp "$Z/pakete-mac.txt.alt" "$Z/pakete-mac.txt"; "$Z/uv" pip sync --python "$PY" --only-binary :all: --find-links "$Q/dateien/pakete" --require-hashes "$Z/pakete-mac.txt"; fi
    starte; exit 1
  fi
  TAUSCH=; rm -rf "$Z/app.alt"; echo "Update installiert"; exit 0
fi
TAUSCH=; rm -rf "$Z/app.alt"
echo "Fertig. Das Programm startet jetzt."
open "$A"
