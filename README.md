# obs-emperor

Backup konfigurasi **OBS Studio** (Profile, Scene Collection, custom HTML overlays, dan Windows Now Playing bridge) untuk channel YouTube **Emperor Penguin Ch.**

- **Target platform:** YouTube Live (`RTMPS`)
- **Video:** `1920×1080 @ 60fps` (NV12 / Rec.709 / Partial)
- **Encoder:** `h265_texture_amf` (bitrate `20000 kbps`, keyframe `2s`, recording `CQP` `hybrid_mp4`)
- **Audio:** `48000 Hz` Stereo, AAC `320 kbps` (Track 1)
- **Estetika overlay:** *Matte obsidian* (`#0a0d13`), *porcelain white* (`#f8fafc`), *champagne gold* (`#e2b857`), dengan logo pictorial modern Emperor Penguin dan transisi antar-scene *pixel-locked* (`0px` shift).

---

## Struktur Repositori

```text
obs-emperor/
├── profile/
│   └── Emperor/
│       ├── basic.ini                 # Konfigurasi output, video, audio, & profil Emperor
│       ├── recordEncoder.json        # Setting encoder recording (CQP)
│       ├── service.json              # Setting YouTube - RTMPS (tanpa stream key)
│       └── streamEncoder.json        # Setting encoder streaming (bitrate 20000 kbps)
├── scenes/
│   └── Emperor.json                  # Scene collection lengkap beserta filter audio & transisi
├── overlays/
│   ├── assets/
│   │   ├── emperor-logo.png          # Logo pictorial Emperor Penguin Ch.
│   │   └── stage-layout.css          # Stylesheet bersama (pixel-locked 1920×1080)
│   ├── starting-soon.html            # 01 - Starting Soon (countdown 05:00)
│   ├── just-chatting-bg.html         # 02 - Ngobrol (Just Chatting) + mic waveform
│   ├── share-screen-bg.html          # 02 - Ngobrol (Share Screen) + compact mic bar
│   ├── hud-overlay.html              # HUD Gaming/Coding (brand pill + mic waveform kiri bawah)
│   ├── brb.html                      # 05 - Be Right Back (paused monochrome waveform)
│   ├── ending.html                   # 06 - Ending (CTA pills)
│   ├── now-playing.html              # Widget Now Playing bergaya Apple Music (WebSocket)
│   └── webcam-frame.html             # Frame webcam siap pakai (opsional)
├── now-playing/
│   ├── server.py                     # Windows 11 SMTC -> WebSocket/HTTP bridge lokal
│   ├── requirements.txt              # Dependensi Python (winrt)
│   ├── start-now-playing.vbs         # Menjalankan bridge diam-diam (tanpa jendela cmd)
│   ├── start-now-playing.bat         # Menjalankan bridge di konsol (untuk debug)
│   ├── stop-now-playing.bat          # Menghentikan bridge
│   └── install-autostart.bat         # Opsional: pasang shortcut auto-start Windows
├── LICENSE                           # MIT License
└── README.md
```

---

## Daftar Scene & Arsitektur

### Scene Utama

| Scene | Transisi (Fade) | Mic | Deskripsi |
| --- | --- | --- | --- |
| `01 - Starting Soon` | `600ms` | OFF | Countdown `05:00` (auto-reset saat aktif), Live Chat, Now Playing |
| `02 - Ngobrol (Just Chatting)` | `600ms` | ON | Waveform suara *real-time* 17-bar di tengah, Live Chat, Now Playing |
| `02 - Ngobrol (Share Screen)` | `550ms` | ON | Viewport layar `16:9` + *voice bar* ringkas 13-bar, Live Chat, Now Playing |
| `03 - Gaming` | `500ms` | ON | Game Capture + `[Nested] Stream HUD` (logo kiri atas & waveform kiri bawah sejajar) |
| `04 - Coding` | `500ms` | ON | Display Capture + `[Nested] Stream HUD` |
| `05 - Be Right Back` | `600ms` | OFF | Waveform abu-abu statis (`\|\| PAUSED`), Live Chat, Now Playing |
| `06 - Ending` | `650ms` | OFF | Penutup (`LIKE`, `SUBSCRIBE`, `SEE YOU NEXT STREAM`), Live Chat, Now Playing |

### Nested Scene Bersama

- `[Nested] Stream HUD` — Overlay brand pill kiri atas & waveform mikrofon kiri bawah untuk `03 - Gaming` dan `04 - Coding`.
- `[Nested] Now Playing` — Satu instance `now-playing.html` (`460×204`, posisi kartu flush di bawah `LIVE CHAT`) yang dipakai bersama di scene `01`, `02 (Just Chatting)`, `02 (Share Screen)`, `05`, dan `06` agar *scrubber* lagu tetap berjalan mulus tanpa putus saat pindah scene.
- `[Nested] Webcam` — Slot webcam siap pakai (`420×250`, tersembunyi secara default sampai kamera dipasang).
- `[Nested] Alerts & Chat` — Placeholder `Browser - YouTube Chat (Paste URL)` (`396×600`) dan `Browser - Stream Alerts (Paste URL)` (`800×300`).

### Rantai Filter Audio

- **`Audio - Mic (soundtech)`**: `01 - Noise Suppression (RNNoise)` → `02 - Noise Gate` → `03 - Compressor` → `04 - Limiter (-1.5 dB)`
- **`Audio - Desktop`** (`-6.0 dB`): `01 - Sidechain Ducking (Mic)` → `02 - Limiter (-3.0 dB)`

---

## Cara Restore di OBS Studio

### 1. Import Profile
1. Buka OBS Studio → menu **Profile** → **Import**.
2. Pilih folder `profile/Emperor`.
3. Pilih profil **Emperor** di menu **Profile**.
4. Buka **Settings → Stream**, lalu **login akun YouTube** atau masukkan ulang **Stream Key** (backup ini tidak menyimpan Stream Key).
5. Sesuaikan **Recording Path** di **Settings → Output → Recording** bila perlu (saat ini `D:/Hashfi/Record`).

### 2. Import Scene Collection
1. Menu **Scene Collection** → **Import**.
2. Pilih file `scenes/Emperor.json`, lalu aktifkan scene collection **Emperor**.

### 3. Sesuaikan Path Lokal Overlay
File `scenes/Emperor.json` merujuk ke lokasi lokal:

```text
D:/Hashfi/Projects/OBS/overlays/
```

- **Paling mudah:** letakkan folder `overlays/` pada path yang sama persis.
- **Jika dipindah ke lokasi lain:** buka tiap Browser Source `Overlay - ...` di OBS → **Properties** → arahkan ulang **Local file** ke folder `overlays/` di komputer Anda.

### 4. Lengkapi Placeholder & Perangkat Lokal
- Di **`[Nested] Alerts & Chat`**, isi URL **YouTube Live Chat** pada `Browser - YouTube Chat (Paste URL)` dan URL alert pada `Browser - Stream Alerts (Paste URL)`, lalu aktifkan ikon mata (*visibility*).
- Jika restore di PC berbeda, buka Properties untuk menyesuaikan:
  - `Audio - Mic (soundtech)` (pilih mikrofon Anda)
  - `Display Capture - Main Monitor` (pilih monitor Anda)

---

## Setup Gelombang Suara Real-Time (OBS WebSocket)

Waveform mikrofon pada scene `02 (Just Chatting)`, `02 (Share Screen)`, `03 - Gaming`, dan `04 - Coding` membaca level audio secara langsung dari `obs-websocket` (`InputVolumeMeters`).

1. Buka OBS → **Tools → WebSocket Server Settings**.
2. Centang **Enable WebSocket server**.
3. Gunakan port **`4455`** tanpa authentication (atau jika mengaktifkan password, tambahkan parameter `?pass=PASSWORD_ANDA` pada URL/konfigurasi browser source terkait).

---

## Setup Now Playing Bridge (Apple Music & YouTube / YouTube Music)

Widget **Now Playing** menggunakan Windows 11 **SMTC** (*System Media Transport Controls*), sehingga mendukung **Apple Music**, **YouTube**, **YouTube Music** (Brave/Chrome/Edge/Firefox), dan Spotify tanpa ekstensi browser.

### Prasyarat
- **Windows 11**
- **Python 3.10+**

### Instalasi Dependensi

```powershell
cd now-playing
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Menjalankan & Menghentikan

- **Mode diam-diam (tanpa jendela cmd):** jalankan `now-playing/start-now-playing.vbs`
- **Mode konsol (debug):** jalankan `now-playing/start-now-playing.bat`
- **Menghentikan bridge:** jalankan `now-playing/stop-now-playing.bat`
- **Auto-start saat login Windows (opsional):** jalankan `now-playing/install-autostart.bat` satu kali

Bridge berjalan lokal di `127.0.0.1:4456` (WebSocket `/ws` dipakai oleh `now-playing.html` agar bebas blokir *Private Network Access* di OBS 33 / CEF 150, dilengkapi endpoint HTTP `/health`, `/now-playing`, `/events`, `/artwork/<id>`, dan `/shutdown`). Jika bridge sedang mati, kartu di OBS tetap tampil rapi dalam mode *idle* (`Tidak ada media`) dan otomatis menyambung kembali saat bridge dijalankan.

---

## Catatan Keamanan & Lisensi

- Repositori ini **tidak** menyimpan *stream key*, token OAuth, cookie browser, file `.bak`, atau environment virtual Python (`.venv/`).
- Lihat file [LICENSE](LICENSE) untuk ketentuan lisensi (**MIT License**).
