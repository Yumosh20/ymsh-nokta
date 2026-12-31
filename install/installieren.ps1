param([switch]$Studio, [switch]$Update, [switch]$Leise)   # -Studio: app liegt schon am Ziel. -Update: aus Nokta selbst. -Leise: ohne Fenster nach vorn
$ErrorActionPreference = "Stop"
if ($Studio -or $Update) { try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {} }
$quelle = Split-Path $PSScriptRoot
$ziel = Join-Path $env:LOCALAPPDATA "yumosh Mitschrift"   # frueherer Name, vorhandene Installation weiter benutzen
if (-not (Test-Path $ziel)) { $ziel = Join-Path $env:LOCALAPPDATA "yumosh Nokta" }
function Lauf($text, [scriptblock]$b) { Write-Host $text; & $b; if ($LASTEXITCODE -ne 0) { throw "$text fehlgeschlagen (Code $LASTEXITCODE)" } }
$tausch = $false
function Belegt { Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($ziel, "OrdinalIgnoreCase") } }
function Starte { $a = "`"$ziel\app\main.py`""; if ($Leise) { $a += " --leise" }; Start-Process "$ziel\umgebung\Scripts\pythonw.exe" $a -WorkingDirectory "$ziel\app" }
function Gleiche { & "$ziel\uv.exe" pip sync --python "$ziel\umgebung\Scripts\python.exe" --only-binary :all: --find-links "$PSScriptRoot\pakete" --require-hashes "$ziel\pakete-windows.txt" }
try {
  if ($Update) { for ($i = 0; $i -lt 60 -and (Belegt); $i++) { Start-Sleep 1 }; if (Belegt) { throw "Nokta liess sich nicht schliessen" } }
  while (Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($ziel, "OrdinalIgnoreCase") }) {
    if ($Studio) { throw "ymshNokta ist noch offen. Bitte zuerst schliessen." }
    Read-Host "ymshNokta ist noch offen. Bitte schliessen und Enter druecken" | Out-Null
  }
  New-Item -ItemType Directory -Force $ziel | Out-Null
  if (-not $Studio) {
    Write-Host "Kopiere Programm"
    foreach ($n in "app.alt", "studio") { if ((Test-Path "$ziel\$n") -and -not ($Update -and $n -eq "studio")) { Remove-Item -Recurse -Force "$ziel\$n" } }   # beim Update bleibt, was Studio kennt
    if ($Update -and (Test-Path "$ziel\pakete-windows.txt")) { Copy-Item -Force "$ziel\pakete-windows.txt" "$ziel\pakete-windows.txt.alt" }
    if (Test-Path "$ziel\app") { Rename-Item "$ziel\app" "app.alt"; $tausch = $true }
    Copy-Item -Recurse -Force "$quelle\app" "$ziel\app"
  }
  Copy-Item -Force "$PSScriptRoot\uv.exe", "$PSScriptRoot\pakete-windows.txt" $ziel
  Get-ChildItem -Recurse $ziel -File -Include *.exe, *.py | Unblock-File
  $env:UV_PYTHON_INSTALL_DIR = "$ziel\python"
  $uv = "$ziel\uv.exe"; $py = "$ziel\umgebung\Scripts\python.exe"
  if (-not (Test-Path $py)) { Lauf "Lade Python" { & $uv venv --quiet --python-preference only-managed --python 3.12 "$ziel\umgebung" } }
  Lauf "Lade Pakete (beim ersten Mal rund 1,5 GB, das dauert ein paar Minuten)" { & $uv pip sync --python $py --only-binary :all: --find-links "$PSScriptRoot\pakete" --require-hashes "$ziel\pakete-windows.txt" }
  $sh = New-Object -ComObject WScript.Shell
  foreach ($o in $(if ($env:NOKTA_VERKNUEPFUNGEN) { $env:NOKTA_VERKNUEPFUNGEN } else { [Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs") })) {   # Variable nur fuer Tests
    $neu = Join-Path $o "ymshNokta.lnk"
    foreach ($n in "yumosh Nokta", "yumosh Mitschrift") {   # Verknuepfung unter altem Namen umbenennen
      $alt = Join-Path $o "$n.lnk"
      if ((Test-Path $alt) -and -not (Test-Path $neu)) { Move-Item $alt $neu }
    }
    $l = $sh.CreateShortcut($neu)
    $l.TargetPath = "$ziel\umgebung\Scripts\pythonw.exe"; $l.Arguments = "`"$ziel\app\main.py`""
    $l.WorkingDirectory = "$ziel\app"; $l.IconLocation = "$ziel\app\icon.ico"; $l.Save()
  }
  if ($Studio) { Write-Host "ymshNokta ist eingerichtet"; exit 0 }
  if ($Update) {
    if (Test-Path "$ziel\lebt.txt") { Move-Item -Force "$ziel\lebt.txt" "$ziel\lebt.alt.txt" }
    $v = [regex]::Match((Get-Content -Raw "$ziel\app\version.py"), 'VERSION = "([0-9.]+)"').Groups[1].Value
    Starte
    $warten = 120; if ($env:NOKTA_STARTFRIST) { $warten = [int]$env:NOKTA_STARTFRIST }
    for ($i = 0; $i -lt $warten; $i++) {
      Start-Sleep 1
      if ((Test-Path "$ziel\lebt.txt") -and ((Get-Content -Raw "$ziel\lebt.txt").Trim() -eq $v)) { break }
    }
    if ($i -ge $warten) {
      Write-Host "Version $v startet nicht, die vorige kommt zurueck"
      Belegt | Stop-Process -Force; Start-Sleep 2
      if (-not (Test-Path "$ziel\app.alt")) { throw "Keine vorige Fassung da" }
      Rename-Item "$ziel\app" "app.kaputt-$v-$(Get-Date -Format yyyyMMddHHmmss)"
      Rename-Item "$ziel\app.alt" "app"; $tausch = $false
      if (Test-Path "$ziel\pakete-windows.txt.alt") { Copy-Item -Force "$ziel\pakete-windows.txt.alt" "$ziel\pakete-windows.txt"; Gleiche }
      Starte; exit 1
    }
  }
  if (Test-Path "$ziel\app.alt") { Remove-Item -Recurse -Force "$ziel\app.alt" }
  if ($Update) { Write-Host "Update installiert"; exit 0 }
  Write-Host ""; Write-Host "Gefundene Tonquellen:"
  $env:PYTHONIOENCODING = "utf-8"; [Console]::OutputEncoding = [Text.Encoding]::UTF8
  $g = (& $py "$ziel\app\quelle.py" --liste) | ConvertFrom-Json
  $g.mikrofone | ForEach-Object { Write-Host "  Mikrofon:    $($_.name)" }
  $g.system | ForEach-Object { Write-Host "  Systemsound: $($_.name)" }
  Write-Host ""; Write-Host "Fertig. Das Programm startet jetzt." -ForegroundColor Green
  Starte
} catch {
  $grund = $_
  if ($tausch) { if (Test-Path "$ziel\app") { Remove-Item -Recurse -Force "$ziel\app" }; Rename-Item "$ziel\app.alt" "app" }   # alte Fassung zurueck
  if ($Update) { Write-Host "Fehler: $grund"; if (-not (Belegt)) { Starte }; exit 1 }
  Write-Host ""; Write-Host "Fehler: $grund" -ForegroundColor Red; exit 1
}
