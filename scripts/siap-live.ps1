$ErrorActionPreference = 'Continue'
$obsRoot = 'd:\Hashfi\Projects\OBS'

Write-Host ''
Write-Host '================================================' -ForegroundColor Yellow
Write-Host '  EMPEROR PENGUIN CH. — SIAP LIVE CHECKLIST' -ForegroundColor White
Write-Host '================================================' -ForegroundColor Yellow

# 1. Start Now Playing SMTC Bridge (port 4456)
$npUp = $false
try {
  $null = Invoke-RestMethod -Uri 'http://127.0.0.1:4456/health' -TimeoutSec 2
  $npUp = $true
} catch {}

if (-not $npUp) {
  Write-Host '[+] Menyalakan Now Playing bridge (port 4456)...' -ForegroundColor Cyan
  Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$obsRoot\now-playing\start-now-playing.vbs`""
  Start-Sleep -Seconds 2
  try {
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:4456/health' -TimeoutSec 3
    $npUp = $true
  } catch {}
}
Write-Host ($(if ($npUp) { '[OK]' } else { '[!!]' }) + ' Now Playing Bridge (127.0.0.1:4456)') -ForegroundColor $(if ($npUp) { 'Green' } else { 'Red' })

# 2. Start Emperor Stream Deck (port 4457)
$sdHealth = $null
try {
  $sdHealth = Invoke-RestMethod -Uri 'http://127.0.0.1:4457/health' -TimeoutSec 2
} catch {}

if (-not $sdHealth) {
  Write-Host '[+] Menyalakan Emperor Stream Deck (port 4457)...' -ForegroundColor Cyan
  Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$obsRoot\stream-deck\start-stream-deck.vbs`""
  Start-Sleep -Seconds 2
  try {
    $sdHealth = Invoke-RestMethod -Uri 'http://127.0.0.1:4457/health' -TimeoutSec 3
  } catch {}
}
if ($sdHealth) {
  Write-Host ('[OK] Emperor Stream Deck -> HP: ' + $sdHealth.lanUrl) -ForegroundColor Green
} else {
  Write-Host '[!!] Emperor Stream Deck gagal merespons (cek node.exe)' -ForegroundColor Red
}

# 3. Check / Launch OBS Studio
$obsProc = Get-Process obs64 -ErrorAction SilentlyContinue
if (-not $obsProc) {
  $obsExe = 'C:\Program Files\obs-studio\bin\64bit\obs64.exe'
  if (Test-Path $obsExe) {
    Write-Host '[+] Membuka OBS Studio...' -ForegroundColor Cyan
    Start-Process -FilePath $obsExe -WorkingDirectory 'C:\Program Files\obs-studio\bin\64bit'
    Start-Sleep -Seconds 5
  } else {
    Write-Host '[!!] obs64.exe tidak ditemukan di path default.' -ForegroundColor Red
  }
} else {
  Write-Host '[OK] OBS Studio sedang berjalan' -ForegroundColor Green
}

# 4. Safely switch OBS to 01 - Starting Soon & mute mic via Stream Deck API
if ($sdHealth) {
  try {
    $bodyMute = '{"type":"mute","inputName":"Mic","muted":true}'
    $null = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:4457/api/action' -ContentType 'application/json' -Body $bodyMute -TimeoutSec 3
    $bodyScene = '{"type":"scene","sceneName":"01 - Starting Soon"}'
    $null = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:4457/api/action' -ContentType 'application/json' -Body $bodyScene -TimeoutSec 3
    Write-Host '[OK] Scene diset ke "01 - Starting Soon" & Mic di-mute (aman).' -ForegroundColor Green
  } catch {
    Write-Host '[..] OBS WebSocket belum siap untuk pindah scene otomatis.' -ForegroundColor Yellow
  }
}

# 5. Open Windows Do Not Disturb / Notifications Settings
Write-Host '[+] Membuka pengaturan Do Not Disturb Windows...' -ForegroundColor Cyan
Start-Process 'ms-settings:notifications'

Write-Host ''
Write-Host '--- CHECKLIST SEBELUM GO LIVE ---' -ForegroundColor Yellow
Write-Host ' [ ] Nyalakan Do Not Disturb di jendela Notifications'
Write-Host ' [ ] Tempel URL YouTube Live Chat asli di [Nested] Live Chat'
Write-Host ' [ ] Pilih game aktif (Valorant / PUBG / R6 / CS2) di scene 03 - Gaming'
Write-Host ' [ ] Buka Remote HP di Wi-Fi sama:'
if ($sdHealth) {
  Write-Host ('     ' + $sdHealth.lanUrl) -ForegroundColor White
} else {
  Write-Host '     http://<LAN-IP>:4457' -ForegroundColor White
}
Write-Host ' [ ] Rekomendasi Hotkey (OBS -> Settings -> Hotkeys):'
Write-Host '     F9 = Switch 05 - Be Right Back | F10 = Mute Mic | F11 = Save Replay Buffer'
Write-Host ' [ ] Tutup jendela token/.env/password sebelum share screen / coding!'
Write-Host '================================================' -ForegroundColor Yellow
Write-Host ''
