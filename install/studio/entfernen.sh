#!/bin/bash
# Entfernt Umgebung und App-Hülle. Aufnahmen und Einstellungen bleiben.
Z="$(cd "$(dirname "$0")/.." && pwd)"; [ "$(basename "$Z")" = programm ] || exit 1
pgrep -f "$Z/app/main.py" >/dev/null && { echo "ymshNokta ist noch offen."; exit 1; }
rm -rf "$Z/umgebung" "$Z/python" "$Z/uv" "$Z/pakete-mac.txt" "$HOME/Applications/ymshNokta.app" "$HOME/Applications/yumosh Nokta.app"
