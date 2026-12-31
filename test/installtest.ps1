# Installiert das fertige Paket auf einem frischen Windows und prüft, ob Programm und Fenster laufen
$ErrorActionPreference = "Continue"; $P = New-Item -ItemType Directory -Force protokoll; $script:schlecht = 0
function Pruef($t, $ok, $info) { $z = "$(if ($ok) {'OK    '} else {'FEHLER'}) $t $info"; Write-Host $z; $z | Out-File -Append -Encoding utf8 "$P\ergebnis.txt"; if (-not $ok) { $script:schlecht++ } }
Expand-Archive pakete\yumosh-Nokta-Windows.zip aus
$q = Resolve-Path "aus\yumosh Nokta Windows"
powershell -NoProfile -ExecutionPolicy Bypass -File "$q\dateien\installieren.ps1" *>&1 | Tee-Object "$P\installer.txt"
Pruef "Installer" ($LASTEXITCODE -eq 0) $LASTEXITCODE
$z = "$env:LOCALAPPDATA\yumosh Nokta"; $py = "$z\umgebung\Scripts\python.exe"
Start-Sleep 25
$d = "$env:APPDATA\yumosh Nokta"
Pruef "Programm läuft" (Test-Path "$d\offen.json")
Pruef "Fenster offen" ([bool](Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -like "*Nokta*")) ((Get-Process pythonw -ErrorAction SilentlyContinue).MainWindowTitle -join "|")
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $i = New-Object Drawing.Bitmap $b.Width, $b.Height
[Drawing.Graphics]::FromImage($i).CopyFromScreen(0, 0, 0, 0, $i.Size); $i.Save("$P\fenster.png")
Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force
Copy-Item "$d\*.log" $P -ErrorAction SilentlyContinue
$env:PYTHONUTF8 = "1"
& $py -c "import cryptography, segno, pyaudiowpatch, proctap, faster_whisper, sherpa_onnx, webview, av; print('Module da')" *>&1 | Tee-Object "$P\module.txt"; Pruef "Module laden" ($LASTEXITCODE -eq 0)
& $py test\alle.py $P; if ($LASTEXITCODE) { $script:schlecht += $LASTEXITCODE }
$sys = (Get-Command python).Source
& $sys test\t_update_echt.py pakete\yumosh-Nokta-Windows.zip *>&1 | Tee-Object "$P\update.txt"; Pruef "Update wie von GitHub" ($LASTEXITCODE -eq 0)
Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 2
& $sys test\t_studio.py *>&1 | Tee-Object "$P\studio.txt"; Pruef "Studio-Modul" ($LASTEXITCODE -eq 0)
exit $script:schlecht
