@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:4456/shutdown' -TimeoutSec 2 | Out-Null; Write-Host 'Now Playing bridge stopped.' } catch { if (Test-Path 'bridge.pid') { $p = Get-Content 'bridge.pid' -Raw; $p = $p.Trim(); if ($p -match '^\d+$') { Stop-Process -Id ([int]$p) -Force -ErrorAction SilentlyContinue; Remove-Item 'bridge.pid' -Force -ErrorAction SilentlyContinue; Write-Host ('Stopped PID ' + $p) } } else { Write-Host 'Bridge is not running.' } }"
