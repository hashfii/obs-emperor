"""Render Emperor Penguin Ch. custom VP9 alpha stinger transition (1920x1080 @ 60fps, 0.8s)."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw

W, H = 1920, 1080
FPS = 60
TOTAL_FRAMES = 48  # 0.80 seconds; transition point at frame 24 (400ms)
BG_RGB = (10, 13, 19)       # #0a0d13 matte obsidian
GOLD_RGB = (226, 184, 87)   # #e2b857 champagne gold

LOGO_PATH = Path(r"d:\Hashfi\Projects\OBS\overlays\assets\emperor-logo.png")
OUT_WEBM = Path(r"d:\Hashfi\Projects\OBS\overlays\assets\emperor-stinger.webm")
CONTACT_PATH = Path(
    r"C:\Users\hashfi\.gemini\antigravity\brain\8ded6425-552a-4ee9-8a4c-26fa7cce3981\scratch\stinger-contact.png"
)


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - pow(1 - t, 3)


def make_frame(idx: int, logo_base: Image.Image) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")

    slant = 260  # diagonal sweep slant in px

    # Phase timings:
    # 0..21  : sweep IN from left to full cover
    # 21..27 : HOLD full obsidian cover + logo reveal
    # 27..47 : sweep OUT to right revealing next scene
    if idx <= 21:
        p = ease_in_out_cubic(idx / 21.0)
        x_left = -slant - 40
        x_right = int((-slant - 40) + p * (W + slant * 2 + 120))
        lead_edge_x = x_right
        trail_edge_x = None
    elif idx <= 27:
        x_left = -slant - 40
        x_right = W + slant + 40
        lead_edge_x = None
        trail_edge_x = None
    else:
        p = ease_in_out_cubic((idx - 27) / 20.0)
        x_left = int((-slant - 40) + p * (W + slant * 2 + 120))
        x_right = W + slant + 80
        lead_edge_x = None
        trail_edge_x = x_left

    # Main diagonal obsidian curtain
    curtain_poly = [
        (x_left + slant, 0),
        (x_right + slant, 0),
        (x_right - slant, H),
        (x_left - slant, H),
    ]
    draw.polygon(curtain_poly, fill=(*BG_RGB, 255))

    # Crisp champagne-gold leading blade when sweeping IN
    if lead_edge_x is not None:
        blade = [
            (lead_edge_x + slant - 12, 0),
            (lead_edge_x + slant + 6, 0),
            (lead_edge_x - slant + 6, H),
            (lead_edge_x - slant - 12, H),
        ]
        draw.polygon(blade, fill=(*GOLD_RGB, 240))
        hairline = [
            (lead_edge_x + slant - 44, 0),
            (lead_edge_x + slant - 40, 0),
            (lead_edge_x - slant - 40, H),
            (lead_edge_x - slant - 44, H),
        ]
        draw.polygon(hairline, fill=(248, 250, 252, 85))

    # Trailing champagne-gold blade when sweeping OUT
    if trail_edge_x is not None:
        blade = [
            (trail_edge_x + slant - 6, 0),
            (trail_edge_x + slant + 12, 0),
            (trail_edge_x - slant + 12, H),
            (trail_edge_x - slant - 6, H),
        ]
        draw.polygon(blade, fill=(*GOLD_RGB, 240))
        hairline = [
            (trail_edge_x + slant + 40, 0),
            (trail_edge_x + slant + 44, 0),
            (trail_edge_x - slant + 44, H),
            (trail_edge_x - slant + 40, H),
        ]
        draw.polygon(hairline, fill=(248, 250, 252, 85))

    # Center Emperor Penguin emblem visible across cover
    if 12 <= idx <= 36:
        if idx < 21:
            t = ease_out_cubic((idx - 12) / 9.0)
            alpha = t
            scale = 0.88 + 0.12 * t
        elif idx <= 27:
            alpha = 1.0
            scale = 1.0 + 0.025 * math.sin(((idx - 21) / 6.0) * math.pi)
        else:
            t = 1.0 - ease_in_out_cubic((idx - 27) / 9.0)
            alpha = max(0.0, t)
            scale = 0.94 + 0.06 * t

        if alpha > 0.01:
            size = int(200 * scale)
            resized = logo_base.resize((size, size), Image.Resampling.LANCZOS)
            r, g, b, a = resized.split()
            a = a.point(lambda v: int(v * alpha))
            emblem = Image.merge("RGBA", (r, g, b, a))
            px = (W - size) // 2
            py = (H - size) // 2 - 14
            img.alpha_composite(emblem, (px, py))

            # Minimal gold accent bar under logo
            rule_half = int(46 * alpha)
            rule_y = py + size + 24
            draw.rounded_rectangle(
                [W // 2 - rule_half, rule_y, W // 2 + rule_half, rule_y + 3],
                radius=2,
                fill=(*GOLD_RGB, int(230 * alpha)),
            )

    return img


def main() -> None:
    OUT_WEBM.parent.mkdir(parents=True, exist_ok=True)
    CONTACT_PATH.parent.mkdir(parents=True, exist_ok=True)

    logo_base = Image.open(LOGO_PATH).convert("RGBA")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    cmd = [
        ffmpeg,
        "-y",
        "-f", "rawvideo",
        "-pix_fmt", "rgba",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-c:v", "libvpx-vp9",
        "-pix_fmt", "yuva420p",
        "-auto-alt-ref", "0",
        "-b:v", "0",
        "-crf", "22",
        "-an",
        str(OUT_WEBM),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    contact_indices = {8, 20, 24, 38}
    contact_tiles: list[tuple[int, Image.Image]] = []

    for i in range(TOTAL_FRAMES):
        frame = make_frame(i, logo_base)
        proc.stdin.write(frame.tobytes())
        if i in contact_indices:
            # Composite over checkerboard to visually confirm alpha transparency
            cw, ch = 640, 360
            bg = Image.new("RGBA", (cw, ch), (34, 42, 56, 255))
            d = ImageDraw.Draw(bg)
            for yy in range(0, ch, 20):
                for xx in range(0, cw, 20):
                    if ((xx // 20) + (yy // 20)) % 2 == 0:
                        d.rectangle([xx, yy, xx + 19, yy + 19], fill=(56, 66, 84, 255))
            thumb = frame.resize((cw, ch), Image.Resampling.LANCZOS)
            bg.alpha_composite(thumb)
            contact_tiles.append((i, bg))

    proc.stdin.close()
    stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg failed ({ret}):\n{stderr}")

    sheet = Image.new("RGB", (1280, 720), (12, 14, 18))
    coords = [(0, 0), (640, 0), (0, 360), (640, 360)]
    for (idx, tile), (cx, cy) in zip(contact_tiles, coords):
        sheet.paste(tile.convert("RGB"), (cx, cy))
        sd = ImageDraw.Draw(sheet)
        sd.rectangle([cx + 12, cy + 12, cx + 140, cy + 38], fill=(10, 13, 19))
        sd.text((cx + 20, cy + 18), f"Frame {idx}/{TOTAL_FRAMES-1}", fill=(226, 184, 87))
    sheet.save(CONTACT_PATH)

    print(f"Rendered: {OUT_WEBM} ({OUT_WEBM.stat().st_size} bytes)")
    print(f"Contact sheet: {CONTACT_PATH}")


if __name__ == "__main__":
    main()
