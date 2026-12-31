# Entfernt Umgebung und Verknuepfungen. Liegt am Ziel neben app; Aufnahmen und Einstellungen liegen woanders und bleiben.
$ziel = Split-Path $PSScriptRoot
if ((Split-Path $ziel -Leaf) -notin "yumosh Nokta", "yumosh Mitschrift") { exit 1 }
if (Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($ziel, "OrdinalIgnoreCase") }) { Write-Host "ymshNokta ist noch offen."; exit 1 }
foreach ($n in "umgebung", "python", "uv.exe", "pakete-windows.txt") { if (Test-Path "$ziel\$n") { Remove-Item -Recurse -Force "$ziel\$n" } }
foreach ($o in "Desktop", "Programs") { foreach ($n in "ymshNokta", "yumosh Nokta", "yumosh Mitschrift") { Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath($o)) "$n.lnk") } }
exit 0
