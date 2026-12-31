@echo off
echo Entfernt das Programm. Deine Aufnahmen bleiben erhalten.
pause
powershell -NoProfile -Command "foreach($n in 'yumosh Nokta','yumosh Mitschrift'){ $z=Join-Path $env:LOCALAPPDATA $n; if(Test-Path $z){ Get-Process | ? { $_.Path -and $_.Path.StartsWith($z) } | Stop-Process -Force; Start-Sleep 1; Remove-Item -Recurse -Force $z }; foreach($o in 'Desktop','Programs'){ foreach($k in $n,'ymshNokta'){ Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath($o)) ($k+'.lnk')) } } }"
pause
