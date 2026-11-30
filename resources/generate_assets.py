"""Generate and validate original SAM Preparation visual and audio resources.

Usage:
    python resources/generate_assets.py
    python resources/generate_assets.py --check

The Cairo font is not generated here. Download it and OFL.txt from the official
Google Fonts repository; see FONT_SOURCE in this file and asset_manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import unicodedata
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "resources"
IMAGES = RESOURCES / "images"
ICONS = RESOURCES / "icons"
AUDIO = RESOURCES / "audio"
FONTS = RESOURCES / "fonts"
FONT_PATH = FONTS / "Cairo.ttf"
LICENSE_PATH = FONTS / "OFL.txt"

APP_VERSION = "1.0.0"
FONT_URL = (
    "https://raw.githubusercontent.com/google/fonts/main/ofl/cairo/"
    "Cairo%5Bslnt%2Cwght%5D.ttf"
)
FONT_LICENSE_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/cairo/OFL.txt"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
NAVY = (8, 20, 38)
NAVY_LIGHT = (20, 45, 72)
GOLD_DARK = (166, 116, 35)
GOLD = (222, 179, 83)
GOLD_LIGHT = (255, 231, 158)

LOGO_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024" role="img" aria-labelledby="title desc">
  <title id="title">SAM Preparation</title>
  <desc id="desc">Original navy and gold geometric SAM monogram</desc>
  <defs>
    <linearGradient id="navy" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#142d48"/>
      <stop offset="0.55" stop-color="#081426"/>
      <stop offset="1" stop-color="#030b16"/>
    </linearGradient>
    <linearGradient id="gold" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#a67423"/>
      <stop offset="0.28" stop-color="#f7e3a2"/>
      <stop offset="0.52" stop-color="#c99637"/>
      <stop offset="0.78" stop-color="#ffe79e"/>
      <stop offset="1" stop-color="#a67423"/>
    </linearGradient>
    <radialGradient id="sheen" cx="0.35" cy="0.2" r="0.85">
      <stop offset="0" stop-color="#4d7194" stop-opacity="0.32"/>
      <stop offset="0.6" stop-color="#0d2138" stop-opacity="0"/>
    </radialGradient>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="12" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <clipPath id="tile"><rect x="24" y="24" width="976" height="976" rx="204"/></clipPath>
  </defs>
  <rect x="24" y="24" width="976" height="976" rx="204" fill="url(#navy)"/>
  <g clip-path="url(#tile)">
    <rect x="24" y="24" width="976" height="976" fill="url(#sheen)"/>
    <g fill="none" stroke="#7994ad" stroke-opacity="0.08">
      <circle cx="512" cy="512" r="350"/>
      <circle cx="512" cy="512" r="420"/>
      <path d="M80 780L944 244M80 640L944 104"/>
    </g>
    <g fill="#e7bd62" opacity="0.32">
      <circle cx="188" cy="230" r="5"/><circle cx="846" cy="268" r="4"/>
      <circle cx="792" cy="788" r="6"/><circle cx="272" cy="808" r="3"/>
      <circle cx="884" cy="560" r="3"/><circle cx="146" cy="548" r="4"/>
    </g>
  </g>
  <rect x="55" y="55" width="914" height="914" rx="174" fill="none" stroke="url(#gold)" stroke-width="7"/>
  <rect x="79" y="79" width="866" height="866" rx="148" fill="none" stroke="#d8af54" stroke-opacity="0.28" stroke-width="2"/>
  <g fill="none" stroke="url(#gold)" stroke-linecap="square" stroke-linejoin="round" filter="url(#glow)">
    <path d="M228 282H474V390H326V472H512V580H326V686H228Z" stroke-width="62"/>
    <path d="M490 686L606 282H660L720 686M550 560H660" stroke-width="58"/>
    <path d="M780 686V302L855 500L930 302V686" stroke-width="58"/>
  </g>
  <path d="M300 246H724" stroke="#fff0bb" stroke-opacity="0.58" stroke-width="3"/>
</svg>
"""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def gold_gradient(size: int) -> Image.Image:
    stops = (
        (0.0, GOLD_DARK),
        (0.28, GOLD_LIGHT),
        (0.52, GOLD),
        (0.78, GOLD_LIGHT),
        (1.0, GOLD_DARK),
    )
    image = Image.new("RGB", (size, 1))
    pixels = image.load()
    for x in range(size):
        position = x / max(1, size - 1)
        for index in range(len(stops) - 1):
            start, first = stops[index]
            end, second = stops[index + 1]
            if start <= position <= end:
                amount = (position - start) / (end - start)
                pixels[x, 0] = tuple(
                    round(first[channel] * (1 - amount) + second[channel] * amount)
                    for channel in range(3)
                )
                break
    return image.resize((size, size))


def draw_mark(size: int = 1024) -> Image.Image:
    """Draw the same geometric monogram as LOGO_SVG using Pillow."""
    scale = size / 1024
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    background = Image.new("RGBA", (size, size), NAVY + (255,))
    pixels = background.load()
    for y in range(size):
        vertical = y / max(1, size - 1)
        for x in range(size):
            horizontal = x / max(1, size - 1)
            blend = min(1.0, 0.65 * vertical + 0.35 * horizontal)
            pixels[x, y] = tuple(
                round(NAVY_LIGHT[channel] * (1 - blend) + NAVY[channel] * blend)
                for channel in range(3)
            ) + (255,)
    tile_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle(
        (24 * scale, 24 * scale, 1000 * scale, 1000 * scale),
        radius=204 * scale,
        fill=255,
    )
    image.paste(background, (0, 0), tile_mask)

    detail = ImageDraw.Draw(image, "RGBA")
    for radius in (350, 420):
        box = ((512 - radius) * scale, (512 - radius) * scale,
               (512 + radius) * scale, (512 + radius) * scale)
        detail.ellipse(box, outline=(121, 148, 173, 20), width=max(1, round(2 * scale)))
    for start, end in (((80, 780), (944, 244)), ((80, 640), (944, 104))):
        detail.line(
            (start[0] * scale, start[1] * scale, end[0] * scale, end[1] * scale),
            fill=(121, 148, 173, 20),
            width=max(1, round(2 * scale)),
        )
    for x, y, radius in ((188, 230, 5), (846, 268, 4), (792, 788, 6),
                         (272, 808, 3), (884, 560, 3), (146, 548, 4)):
        detail.ellipse(
            ((x - radius) * scale, (y - radius) * scale,
             (x + radius) * scale, (y + radius) * scale),
            fill=(231, 189, 98, 82),
        )

    border = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border)
    border_draw.rounded_rectangle(
        (55 * scale, 55 * scale, 969 * scale, 969 * scale),
        radius=174 * scale,
        outline=GOLD + (255,),
        width=max(1, round(7 * scale)),
    )
    border_draw.rounded_rectangle(
        (79 * scale, 79 * scale, 945 * scale, 945 * scale),
        radius=148 * scale,
        outline=(216, 175, 84, 72),
        width=max(1, round(2 * scale)),
    )
    border_mask = border.getchannel("A")
    image.alpha_composite(Image.composite(gold_gradient(size), Image.new("RGBA", (size, size)), border_mask))

    monogram = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(monogram)
    width = max(2, round(62 * scale))

    def line(points: list[tuple[float, float]], stroke: int = width) -> None:
        draw.line(
            [(x * scale, y * scale) for x, y in points],
            fill=255,
            width=stroke,
            joint="curve",
        )

    line([(228, 282), (474, 282), (474, 390), (326, 390), (326, 472),
          (512, 472), (512, 580), (326, 580), (326, 686), (228, 686)])
    line([(490, 686), (606, 282), (660, 282), (720, 686)], round(58 * scale))
    line([(550, 560), (660, 560)], round(58 * scale))
    line([(780, 686), (780, 302), (855, 500), (930, 302), (930, 686)], round(58 * scale))

    glow = monogram.filter(ImageFilter.GaussianBlur(max(1, 12 * scale)))
    glow_layer = Image.new("RGBA", (size, size), GOLD + (0,))
    glow_layer.putalpha(glow.point(lambda value: round(value * 0.32)))
    image.alpha_composite(glow_layer)
    image.alpha_composite(Image.composite(gold_gradient(size), Image.new("RGBA", (size, size)), monogram))
    detail = ImageDraw.Draw(image, "RGBA")
    detail.line((300 * scale, 246 * scale, 724 * scale, 246 * scale),
                fill=(255, 240, 187, 148), width=max(1, round(3 * scale)))
    return image


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT_PATH), size=size)
    if bold and hasattr(font, "set_variation_by_name"):
        names = [name.decode(errors="ignore") if isinstance(name, bytes) else name
                 for name in font.get_variation_names()]
        match = next((name for name in names if "bold" in name.lower()), None)
        if match:
            font.set_variation_by_name(match)
    return font


def shape_arabic(text: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError as error:
        raise RuntimeError("Install arabic-reshaper and python-bidi to render Arabic text") from error
    return get_display(arabic_reshaper.reshape(text))


def centered_text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str,
                  font: ImageFont.ImageFont, fill: tuple[int, ...], spacing: float = 0) -> None:
    if not spacing:
        draw.text(xy, text, font=font, fill=fill, anchor="mm")
        return
    widths = [draw.textlength(character, font=font) for character in text]
    total = sum(widths) + spacing * max(0, len(text) - 1)
    cursor = xy[0] - total / 2
    for character, width in zip(text, widths):
        draw.text((cursor, xy[1]), character, font=font, fill=fill, anchor="lm")
        cursor += width + spacing


def make_splash() -> Image.Image:
    width, height = 1600, 900
    image = Image.new("RGB", (width, height), NAVY)
    pixels = image.load()
    for y in range(height):
        for x in range(width):
            distance = math.hypot((x - width * 0.5) / width, (y - height * 0.42) / height)
            glow = max(0.0, 1.0 - distance * 1.65)
            pixels[x, y] = tuple(
                round(NAVY[channel] * (1 - glow) + NAVY_LIGHT[channel] * glow)
                for channel in range(3)
            )
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rounded_rectangle((34, 34, width - 34, height - 34), radius=30,
                           outline=GOLD + (150,), width=2)
    draw.rounded_rectangle((49, 49, width - 49, height - 49), radius=24,
                           outline=(216, 175, 84, 45), width=1)
    for radius in (260, 350, 440, 530):
        draw.ellipse((800 - radius, 385 - radius, 800 + radius, 385 + radius),
                     outline=(121, 148, 173, 22), width=1)
    particles = ((120, 160, 4), (1460, 190, 3), (1380, 710, 5), (210, 690, 3),
                 (1280, 110, 2), (350, 110, 3), (110, 480, 2), (1490, 470, 4),
                 (1180, 790, 3), (430, 805, 2), (900, 90, 2), (700, 820, 3))
    for x, y, radius in particles:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=GOLD_LIGHT + (125,))
    mark = draw_mark(330)
    image.paste(mark, (635, 96), mark)
    centered_text(draw, (800, 492), "SAM", load_font(142, bold=True), GOLD_LIGHT + (255,), 20)
    centered_text(draw, (800, 590), "PREPARATION", load_font(45, bold=True), GOLD + (255,), 12)
    draw.line((565, 653, 1035, 653), fill=GOLD + (130,), width=2)
    centered_text(draw, (800, 720), shape_arabic("نظام إدارة الحضور والانصراف"),
                  load_font(46, bold=True), (239, 244, 249, 255))
    centered_text(draw, (800, 785), shape_arabic("التحضير والأجور في مكان واحد"),
                  load_font(27), (169, 188, 205, 255))
    return image


def make_banner() -> Image.Image:
    width, height = 1400, 420
    image = Image.new("RGB", (width, height), NAVY)
    draw = ImageDraw.Draw(image, "RGBA")
    for x in range(width):
        blend = x / (width - 1)
        color = tuple(round(NAVY_LIGHT[c] * (1 - blend) + NAVY[c] * blend) for c in range(3))
        draw.line((x, 0, x, height), fill=color)
    draw.rounded_rectangle((18, 18, width - 18, height - 18), radius=28,
                           outline=GOLD + (145,), width=2)
    mark = draw_mark(330)
    image.paste(mark, (1020, 45), mark)
    draw.text((930, 118), "SAM", font=load_font(126, bold=True), fill=GOLD_LIGHT, anchor="ra")
    draw.text((930, 248), "PREPARATION", font=load_font(40, bold=True), fill=GOLD, anchor="ra")
    draw.text((900, 326), shape_arabic("نظام إدارة الحضور والانصراف والتحضير والأجور"),
              font=load_font(29), fill=(232, 239, 246), anchor="ra")
    return image


def make_chime() -> None:
    sample_rate = 48000
    duration = 2.6
    frame_count = round(sample_rate * duration)
    notes = ((0.00, 587.33, 0.80), (0.20, 880.00, 0.65), (0.43, 1174.66, 0.58))
    left: list[float] = []
    right: list[float] = []
    for frame in range(frame_count):
        time = frame / sample_rate
        sample_left = 0.0
        sample_right = 0.0
        for start, frequency, amplitude in notes:
            local = time - start
            if local < 0:
                continue
            attack = min(1.0, local / 0.018)
            envelope = attack * math.exp(-local * 2.25)
            tone = (
                math.sin(2 * math.pi * frequency * local)
                + 0.28 * math.sin(2 * math.pi * frequency * 2 * local)
                + 0.09 * math.sin(2 * math.pi * frequency * 3 * local)
            )
            pan = 0.35 + 0.30 * (frequency / 1174.66)
            sample_left += amplitude * envelope * tone * (1.0 - pan * 0.35)
            sample_right += amplitude * envelope * tone * (0.65 + pan * 0.35)
        fade_out = min(1.0, max(0.0, (duration - time) / 0.35))
        left.append(sample_left * fade_out)
        right.append(sample_right * fade_out)
    peak = max(max(abs(value) for value in left), max(abs(value) for value in right), 1e-9)
    gain = 0.78 / peak
    with wave.open(str(AUDIO / "splash.wav"), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        for left_value, right_value in zip(left, right):
            output.writeframesraw(struct.pack(
                "<hh",
                round(max(-1.0, min(1.0, left_value * gain)) * 32767),
                round(max(-1.0, min(1.0, right_value * gain)) * 32767),
            ))


def generate() -> None:
    for directory in (IMAGES, ICONS, AUDIO, FONTS):
        directory.mkdir(parents=True, exist_ok=True)
    if not FONT_PATH.is_file() or not LICENSE_PATH.is_file():
        raise FileNotFoundError(
            f"Missing {FONT_PATH.name}/OFL.txt. Download from {FONT_URL} and {FONT_LICENSE_URL}"
        )
    (IMAGES / "sam_logo.svg").write_text(LOGO_SVG, encoding="utf-8")
    mark = draw_mark(1024)
    mark.save(IMAGES / "sam_logo.png", optimize=True)
    for size in ICON_SIZES:
        mark.resize((size, size), Image.Resampling.LANCZOS).save(
            IMAGES / f"sam_icon_{size}.png", optimize=True
        )
    mark.save(ICONS / "sam.ico", sizes=[(size, size) for size in ICON_SIZES],
              bitmap_format="png", optimize=True)
    make_splash().save(IMAGES / "sam_splash.png", optimize=True)
    make_banner().save(IMAGES / "sam_banner.png", optimize=True)
    make_chime()
    manifest = {
        "project": "SAM Preparation",
        "version": APP_VERSION,
        "visual_assets": "Original geometric artwork generated for this project; no stock imagery.",
        "audio_asset": "Original additive-synthesis chime generated with Python wave/math; no samples.",
        "font": {
            "name": "Cairo",
            "file": "fonts/Cairo.ttf",
            "source": FONT_URL,
            "license_file": "fonts/OFL.txt",
            "license": "SIL Open Font License 1.1",
            "license_source": FONT_LICENSE_URL,
        },
        "files": {},
    }
    for path in sorted(RESOURCES.rglob("*")):
        if (
            path.is_file()
            and "__pycache__" not in path.parts
            and path.suffix.lower() in {".svg", ".png", ".ico", ".wav", ".ttf", ".txt"}
            and path.name not in {"asset_manifest.json", "generate_assets.py"}
        ):
            manifest["files"][path.relative_to(RESOURCES).as_posix()] = {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
    (RESOURCES / "asset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Generated original SAM Preparation {APP_VERSION} resources in {RESOURCES}")


def require_file(path: Path, minimum: int = 1) -> None:
    if not path.is_file():
        raise AssertionError(f"Missing resource: {path}")
    if path.stat().st_size < minimum:
        raise AssertionError(f"Empty or truncated resource: {path}")


def check() -> None:
    required = [
        IMAGES / "sam_logo.svg", IMAGES / "sam_logo.png", IMAGES / "sam_splash.png",
        IMAGES / "sam_banner.png", ICONS / "sam.ico", AUDIO / "splash.wav",
        FONT_PATH, LICENSE_PATH, RESOURCES / "asset_manifest.json",
        *(IMAGES / f"sam_icon_{size}.png" for size in ICON_SIZES),
    ]
    for path in required:
        require_file(path)
    svg_root = ET.parse(IMAGES / "sam_logo.svg").getroot()
    if not svg_root.tag.endswith("svg") or svg_root.get("viewBox") != "0 0 1024 1024":
        raise AssertionError("SVG logo is not the expected square SAM artwork")
    svg_text = (IMAGES / "sam_logo.svg").read_text(encoding="utf-8")
    if any(unicodedata.category(character) == "Nd" and character not in "0123456789"
           for character in svg_text):
        raise AssertionError("Non-Western digits found in logo SVG")

    expected_png_sizes = {
        "sam_logo.png": (1024, 1024), "sam_splash.png": (1600, 900),
        "sam_banner.png": (1400, 420),
        **{f"sam_icon_{size}.png": (size, size) for size in ICON_SIZES},
    }
    for name, expected in expected_png_sizes.items():
        with Image.open(IMAGES / name) as image:
            image.load()
            if image.size != expected or image.mode not in {"RGB", "RGBA"}:
                raise AssertionError(f"Invalid PNG dimensions or mode: {name} {image.size} {image.mode}")

    with Image.open(ICONS / "sam.ico") as icon:
        icon.load()
        available = set(icon.ico.sizes())
        missing = {(size, size) for size in ICON_SIZES} - available
        if missing:
            raise AssertionError(f"ICO is missing sizes: {sorted(missing)}")

    with wave.open(str(AUDIO / "splash.wav"), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (2, 2, 48000):
            raise AssertionError("WAV must be stereo 16-bit PCM at 48000 Hz")
        duration = audio.getnframes() / audio.getframerate()
        frames = audio.readframes(audio.getnframes())
        if not 1.5 <= duration <= 4.0 or len(frames) != audio.getnframes() * 4:
            raise AssertionError("WAV duration or frame data is invalid")
        if not any(frames):
            raise AssertionError("WAV is silent")

    license_text = LICENSE_PATH.read_text(encoding="utf-8")
    if "SIL OPEN FONT LICENSE" not in license_text or "Version 1.1" not in license_text:
        raise AssertionError("OFL 1.1 license text is missing")
    font = ImageFont.truetype(str(FONT_PATH), size=32)
    family, style = font.getname()
    if "cairo" not in family.lower():
        raise AssertionError(f"Unexpected font family: {family} {style}")
    if font.getbbox("نظام إدارة الحضور والانصراف")[2] <= 0:
        raise AssertionError("Cairo font did not render Arabic glyphs")

    manifest = json.loads((RESOURCES / "asset_manifest.json").read_text(encoding="utf-8"))
    for relative, details in manifest["files"].items():
        path = RESOURCES / relative
        require_file(path)
        if path.stat().st_size != details["bytes"] or sha256(path) != details["sha256"]:
            raise AssertionError(f"Resource checksum mismatch: {relative}")
    print(f"PASS: SVG, PNG, {len(ICON_SIZES)}-size ICO, WAV, Cairo font, OFL and checksums validated")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate existing resources without changing them")
    arguments = parser.parse_args()
    if arguments.check:
        check()
    else:
        generate()
        check()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
