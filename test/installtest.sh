#!/bin/bash
# Installiert das fertige Paket auf einem frischen Mac und prüft, ob Programm und Fenster laufen
mkdir -p protokoll aus; P="$PWD/protokoll"; F=0
pruef() { if [ "$2" = 0 ]; then echo "OK     $1" | tee -a "$P/ergebnis.txt"; else echo "FEHLER $1 $3" | tee -a "$P/ergebnis.txt"; F=$((F+1)); fi; }
ditto -xk pakete/yumosh-Nokta-Mac.zip aus
bash "aus/yumosh Nokta Mac/Installieren.command" > "$P/installer.txt" 2>&1; pruef Installer $?
sw_vers > "$P/system.txt"; sleep 25
D="$HOME/Library/Application Support/yumosh Nokta"; PY="$D/programm/umgebung/bin/python"
[ -f "$D/offen.json" ]; pruef "Programm läuft" $?
"$PY" -c "
import Quartz
n=[w.get('kCGWindowOwnerName','')+'|'+str(w.get('kCGWindowBounds')) for w in Quartz.CGWindowListCopyWindowInfo(1,0) if w.get('kCGWindowLayer')==0]
print(n)" > "$P/fensterliste.txt" 2>&1
screencapture -x "$P/fenster.png"
pkill -f programm/app/main.py; cp "$D"/*.log "$P/" 2>/dev/null
"$PY" -c "import cryptography, segno, sounddevice, catap, mlx_whisper, sherpa_onnx, webview, av; print('Module da')" > "$P/module.txt" 2>&1; pruef "Module laden" $?
"$PY" test/alle.py "$P"; F=$((F+$?))
pkill -9 -f programm/app/main.py; sleep 1   # das Fenster hängt in der Cocoa-Schleife und hört nicht auf TERM
python3 test/t_update_echt.py pakete/yumosh-Nokta-Mac.zip > "$P/update.txt" 2>&1; pruef "Update wie von GitHub" $?
pkill -9 -f programm/app/main.py; sleep 1
python3 test/t_studio.py > "$P/studio.txt" 2>&1; pruef Studio-Modul $?
exit $F
