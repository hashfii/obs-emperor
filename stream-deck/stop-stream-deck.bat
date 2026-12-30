@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:4457/shutdown' -TimeoutSec 2 | Out-Null; Write-Host 'Stream Deck stopped.' } catch { if (Test-Path 'bridge.pid') { $p = (Get-Content 'bridge.pid' -Raw).Trim(); if ($p -match '^\d+$') { Stop-Process -Id ([int]$p) -Force -ErrorAction SilentlyContinue; Remove-Item 'bridge.pid' -Force -ErrorAction SilentlyContinue; Write-Host ('Stopped PID ' + $p) } } else { Write-Host 'Stream Deck is not running.' } }"
