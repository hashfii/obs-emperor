@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $startup = [Environment]::GetFolderPath('Startup'); $lnkPath = Join-Path $startup 'OBS Now Playing Bridge.lnk'; $s = $ws.CreateShortcut($lnkPath); $s.TargetPath = 'wscript.exe'; $s.Arguments = '\"' + (Join-Path (Get-Location) 'start-now-playing.vbs') + '\"'; $s.WorkingDirectory = (Get-Location).Path; $s.Description = 'Auto-start OBS Now Playing SMTC Bridge'; $s.Save(); Write-Host ('Installed autostart shortcut: ' + $lnkPath)"
pause
