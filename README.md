# obs-emperor

Backup konfigurasi **OBS Studio** (Profile, Scene Collection, custom HTML overlays, Tema Kustom Tako, custom stinger transition, Stream Deck remote, pre-live script, thumbnail kit, dan Windows Now Playing bridge) untuk channel YouTube **Emperor Penguin Ch.**

- **Target platform:** YouTube Live (`RTMPS`)
- **Video:** `1920×1080 @ 60fps` (NV12 / Rec.709 / Partial)
- **Encoder:** `h265_texture_amf` (bitrate `20000 kbps`, keyframe `2s`, recording `CQP` `hybrid_mp4`, Replay Buffer `90s`, Multi-Track `RecTracks=3`)
- **Audio:** `48000 Hz` Stereo, AAC `320 kbps` (Track 1 Live, Track 2 VOD tanpa musik berhak cipta)
- **Estetika overlay:** *Quiet Luxury* — *matte obsidian* (`#0a0d13`), *porcelain white* (`#f8fafc`), *champagne gold* (`#e2b857`), dengan logo pictorial modern Emperor Penguin dan **24px Swiss Grid** *pixel-locked* (`0px` shift).

> **Catatan keamanan:** Semua `overlay_key` Tako dan kredensial stream telah dihapus / diganti placeholder **`YOUR_TAKO_OVERLAY_KEY`**.

---

## Struktur Repositori

```text
obs-emperor/
├── profile/
│   └── Emperor/
│       ├── basic.ini                 # Output, video, audio, Replay Buffer, Multi-Track
│       ├── recordEncoder.json        # Encoder recording (CQP)
│       ├── service.json              # YouTube - RTMPS (tanpa stream key)
│       └── streamEncoder.json        # Encoder streaming (20000 kbps)
├── scenes/
│   └── Emperor.json                  # Scene collection lengkap (key Tako disanitasi)
├── overlays/
│   ├── assets/
│   │   ├── emperor-logo.png          # Logo pictorial Emperor Penguin Ch.
│   │   ├── emperor-stinger.webm      # Custom VP9 alpha stinger transition (60fps, 0.8s)
│   │   ├── stage-layout.css          # Layout 1920×1080 (24px Swiss Grid + footer cardless)
│   │   ├── youtube-chat.css          # Custom OBS CSS untuk YouTube Live Chat
│   │   ├── tako-base.css             # Custom OBS CSS untuk Alert & Mediashare
│   │   ├── tako-leaderboard.css      # Custom OBS CSS untuk Leaderboard (bottom-right)
│   │   ├── tako-milestone.css        # Custom OBS CSS untuk Milestone (60px header top-right)
│   │   ├── tako-qr.css               # Custom OBS CSS untuk QR Code (24px bottom-left)
│   │   └── tako-songshare.css        # Custom OBS CSS untuk Song Share (Now Playing twin)
│   ├── tako-custom/
│   │   ├── alert-mediashare.html     # Tema Kustom HTML v3 (Quiet Luxury, flush width)
│   │   ├── leaderboard.html          # Tema Kustom HTML v3 (Top 10, rank #1–#3 halus)
│   │   ├── milestone.html            # Tema Kustom HTML v3 (60px compact, radius 18px)
│   │   └── songshare.html            # Tema Kustom HTML kembaran 1:1 Now Playing (420×164)
│   ├── starting-soon.html            # 01 - Starting Soon (countdown 05:00)
│   ├── just-chatting-bg.html         # 02 - Ngobrol (Just Chatting) + mic waveform
│   ├── share-screen-bg.html          # 02 - Ngobrol (Share Screen) + compact mic bar
│   ├── hud-overlay.html              # HUD Gaming/Coding (brand pill & waveform 24×24px)
│   ├── brb.html                      # 05 - Be Right Back (paused monochrome waveform)
│   ├── ending.html                   # 06 - Ending (CTA pills)
│   ├── now-playing.html              # Widget Now Playing bergaya Apple Music (WebSocket)
│   ├── topic-banner.html             # Banner topik sinkron dengan Stream Deck (port 4457)
│   └── webcam-frame.html             # Frame webcam siap pakai (opsional)
├── now-playing/
│   ├── server.py                     # Windows 11 SMTC -> WebSocket/HTTP bridge (port 4456)
│   ├── requirements.txt              # Dependensi Python (winrt)
│   └── *.bat / *.vbs                 # Launcher, stop, & autostart opsional
├── stream-deck/
│   ├── server.mjs                    # Emperor Stream Deck LAN remote (port 4457)
│   ├── public/index.html             # UI remote HP (scene, audio, topic, clip, panic BRB)
│   └── *.bat / *.vbs                 # Launcher & stop
├── scripts/
│   ├── siap-live.ps1 / .bat          # Skrip persiapan go-live otomatis
│   ├── build-stinger.py              # Generator emperor-stinger.webm
│   └── build-thumbnails.py           # Generator template thumbnail YouTube
├── thumbnails/
│   ├── thumbnail-generator.html      # Tool pembuat thumbnail di browser
│   └── templates/                    # Template 1280×720 (gaming, coding, ngobrol)
├── LICENSE                           # MIT License
└── README.md
```

---

## Tata Letak & Grid (`24px` Swiss Grid)

- **Top Header (`y = 28..88`)**: Logo `Emperor Penguin Ch.` di kiri (`x = 48`), `[Nested] Topic Banner` (`720×60`) di tengah atas card utama, dan **`[Nested] Milestone`** (`420×60`) di kanan atas tepat `24px` di atas `LIVE CHAT`.
- **Main Stage (`x = 48..1428, y = 112..972`)**: Bersih tanpa `Milestone`. Pada `01`, `02 (Just Chatting)`, `05`, `06`: **`QR Code`** di kiri bawah (`24px` kiri, `24px` bawah) dan **`Leaderboard`** di kanan bawah (`24px` kanan, `24px` bawah, rata bawah `0px` dengan `QR Code`).
- **Sidebar Kanan (`x = 1452..1872`)**: **`LIVE CHAT`** (`top: 112px; height: 676px`, rata atas `0px` dengan card utama) + **`[Nested] Now Playing` / `[Nested] Song Share`** (`420×164`, rata bawah `0px` dengan card utama). Keduanya identik `0px` delta — cukup toggle mata salah satu.
- **Footer (`bottom: 34px`, tanpa card)**: Kiri = indikator status (`● YOUTUBE LIVE`, `● NGOBROL SANTAI`, `● SHARE SCREEN`, `❚❚ SHORT BREAK`, `■ STREAM ENDED`), Tengah = `EMPEROR PENGUIN CH. • GAMING • CODING • NGOBROL`, Kanan = jam real-time milidetik **`dd/mm/yyyy - hh:mm:ss.sss`**.

---

## Arsitektur Scene & Audio

| Scene | Audio Aktif |
| --- | --- |
| `01 - Starting Soon` | Hanya `Now Playing` (`Apple Music`, `Brave Browser`) dan `Song Share` |
| `02 - Ngobrol (Just Chatting & Share Screen)` | `Mic`, `Discord`, `Brave Browser`, `Now Playing` / `Song Share`, `Alert & Mediashare` |
| `03 - Gaming` | `Mic`, `Discord`, `Brave Browser`, `Apple Music`, **`Valorant`** *(+ toggle `PUBG`, `R6`, `CS2`)*, `Alert & Mediashare` |
| `04 - Coding` | `Mic`, `Discord`, `Brave Browser`, `Apple Music`, `Alert & Mediashare` |
| `05 - Be Right Back` | Hanya `Now Playing` (`Apple Music`, `Brave Browser`) dan `Song Share` |
| `06 - Ending` | Hanya `Now Playing` (`Apple Music`, `Brave Browser`) dan `Song Share` |

- **Track 1 (Live Stream):** Semua audio aktif sesuai scene.
- **Track 2 (VOD / Recording):** `Mic`, `Discord`, `Valorant`/`PUBG`/`R6`/`CS2`, dan `Alert & Mediashare` (musik `Apple Music`, `Brave Browser`, dan `Song Share` **hanya di Track 1** agar VOD aman dari klaim hak cipta).
- **Sidechain Ducking:** `Apple Music`, `Brave Browser`, dan semua game otomatis mengecil saat `Mic` aktif.

---

## Cara Restore di OBS Studio

1. **Import Profile:** OBS → **Profile → Import** → pilih folder `profile/Emperor`. Login YouTube / isi Stream Key di **Settings → Stream**.
2. **Import Scene Collection:** OBS → **Scene Collection → Import** → pilih `scenes/Emperor.json`.
3. **Isi `overlay_key` Tako Anda:** ganti placeholder `YOUR_TAKO_OVERLAY_KEY` pada Browser Source `Alert & Mediashare`, `Song Share`, `QR Code`, `Milestone`, `Leaderboard`, serta di `stream-deck/server.mjs` (lalu isi URL YouTube Live Chat asli di `[Nested] Live Chat`).
4. **Tema Kustom HTML Tako (opsional):** copy-paste file di `overlays/tako-custom/` (`alert-mediashare.html`, `songshare.html`, `milestone.html`, `leaderboard.html`) ke dashboard Tako masing-masing.
5. **Local Path:** letakkan `overlays/` di `D:/Hashfi/Projects/OBS/overlays/` (atau arahkan ulang tiap Browser Source jika berbeda).
6. **OBS WebSocket:** aktifkan di **Tools → WebSocket Server Settings** port **`4455`**.
7. **Jalankan Layanan Pendukung:** gunakan `scripts/siap-live.bat` (menjalankan `now-playing` bridge & `stream-deck` remote HP).
