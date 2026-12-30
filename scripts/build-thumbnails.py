"""Generate 3 starter 1280x720 YouTube Live thumbnail templates matching Emperor Penguin Ch. brand."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
LOGO_PATH = Path(r"d:\Hashfi\Projects\OBS\overlays\assets\emperor-logo.png")
OUT_DIR = Path(r"d:\Hashfi\Projects\OBS\thumbnails\templates")

BG_DEEP = (10, 13, 19)
CARD_BG = (15, 20, 30)
GOLD = (226, 184, 87)
TEXT = (248, 250, 252)
MUTED = (148, 163, 184)


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        p = Path(path)
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


FONT_BOLD = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
]
FONT_MONO = [
    r"C:\Windows\Fonts\consolab.ttf",
    r"C:\Windows\Fonts\courbd.ttf",
]
FONT_REG = [
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]


def composite_layer(base: Image.Image, fn) -> None:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fn(ImageDraw.Draw(layer))
    base.alpha_composite(layer)


def render_template(filename: str, badge: str, line1: str, line2: str, sub: str, accent: tuple[int, int, int]) -> None:
    img = Image.new("RGBA", (W, H), (*BG_DEEP, 255))

    # Ambient editorial radial glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([760, -140, 1460, 560], fill=(*accent, 52))
    gd.ellipse([-220, 380, 480, 960], fill=(203, 213, 225, 24))
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    img.alpha_composite(glow)

    # Subtle architectural grid (composited properly)
    def draw_grid(d: ImageDraw.ImageDraw) -> None:
        for x in range(0, W, 64):
            d.line([(x, 0), (x, H)], fill=(255, 255, 255, 10), width=1)
        for y in range(0, H, 64):
            d.line([(0, y), (W, y)], fill=(255, 255, 255, 10), width=1)
        d.rounded_rectangle([28, 28, W - 28, H - 28], radius=26, outline=(255, 255, 255, 24), width=2)
        d.rounded_rectangle([72, 28, 192, 32], radius=2, fill=(*GOLD, 225))
        d.line([(72, 620), (1208, 620)], fill=(255, 255, 255, 22), width=1)

    composite_layer(img, draw_grid)

    # Right hero panel
    def draw_panel(d: ImageDraw.ImageDraw) -> None:
        d.rounded_rectangle([848, 128, 1208, 592], radius=28, fill=(*CARD_BG, 215), outline=(255, 255, 255, 28), width=2)
        d.rounded_rectangle([896, 128, 992, 132], radius=2, fill=(*GOLD, 215))

    composite_layer(img, draw_panel)

    # Brand lockup (top-left)
    logo = Image.open(LOGO_PATH).convert("RGBA")
    img.alpha_composite(logo.resize((44, 44), Image.Resampling.LANCZOS), (74, 72))
    draw = ImageDraw.Draw(img)
    f_mono = load_font(FONT_MONO, 20)
    draw.text((132, 84), "EMPEROR PENGUIN CH.", font=f_mono, fill=(*TEXT, 245))

    # Category pill (translucent background composited first, text on top)
    f_badge = load_font(FONT_MONO, 21)
    bbox = draw.textbbox((0, 0), badge, font=f_badge)
    bw = bbox[2] - bbox[0]
    pill_x, pill_y = 74, 178

    def draw_pill(d: ImageDraw.ImageDraw) -> None:
        d.rounded_rectangle(
            [pill_x, pill_y, pill_x + bw + 56, pill_y + 46],
            radius=23,
            fill=(*accent, 34),
            outline=(*accent, 150),
            width=2,
        )
        d.ellipse([pill_x + 18, pill_y + 18, pill_x + 28, pill_y + 28], fill=(*accent, 255))

    composite_layer(img, draw_pill)
    draw = ImageDraw.Draw(img)
    draw.text((pill_x + 38, pill_y + 12), badge, font=f_badge, fill=(*accent, 255))

    # Big 2-line headline
    f_head = load_font(FONT_BOLD, 92)
    draw.text((72, 248), line1, font=f_head, fill=(*TEXT, 255))
    draw.text((72, 354), line2, font=f_head, fill=(*GOLD, 255))

    # Subtitle
    f_sub = load_font(FONT_REG, 29)
    draw.text((76, 488), sub, font=f_sub, fill=(*MUTED, 255))

    # Hero emblem inside right panel
    img.alpha_composite(logo.resize((246, 246), Image.Resampling.LANCZOS), (905, 224))
    draw = ImageDraw.Draw(img)
    f_live = load_font(FONT_MONO, 18)
    live_text = "YOUTUBE LIVE"
    lb = draw.textbbox((0, 0), live_text, font=f_live)
    draw.text((1028 - (lb[2] - lb[0]) // 2, 514), live_text, font=f_live, fill=(*MUTED, 230))

    # Footer strip
    f_foot = load_font(FONT_MONO, 18)
    draw.text((74, 642), "GAMING   •   CODING   •   NGOBROL", font=f_foot, fill=(100, 116, 139, 255))
    draw.text((1016, 642), "TAKO.ID/EMPEROR", font=f_foot, fill=(*GOLD, 225))

    out_path = OUT_DIR / filename
    img.convert("RGB").save(out_path, "PNG", optimize=True)
    print(f"Saved: {out_path} ({out_path.stat().st_size} bytes)")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    render_template(
        "template-gaming.png",
        "GAMING LIVE",
        "PUSH RANK",
        "MALAM INI",
        "Mabar santai bareng chat — drop ID di live chat!",
        (226, 184, 87),
    )
    render_template(
        "template-coding.png",
        "LIVE CODING",
        "BUILD &",
        "AUTOMATE",
        "Ngoprek project bareng Emperor Penguin Ch.",
        (125, 211, 252),
    )
    render_template(
        "template-ngobrol.png",
        "JUST CHATTING",
        "NGOBROL",
        "SANTAI",
        "Q&A, cerita random, dan request lagu di Tako!",
        (226, 184, 87),
    )


if __name__ == "__main__":
    main()
