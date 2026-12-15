"""Generate the CentriForge logo (SVG, PNG and ICO) from one geometry.

0.7.0: logo C of the Datum family tile (FAMILY §5): a 256 viewBox rounded tile with a white -> accent-tint gradient and a
4 px light-accent border, the glyph in the family accent with 11 px round strokes and one light tint fill (--sky), and
the one amber #F2B233 diamond. The glyph is an impeller seen from the front with backswept blades, the diamond in the eye.

  python packaging/make_logo.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
GLYPH, SKY, AMBER = "#2F6FCF", "#9CC2F7", "#F2B233"
TILE0, TILE1, BORDER, WHITE = "#FFFFFF", "#E6F0FC", "#C7D9F2", "#FFFFFF"
CX = CY = 128.0
R_TIP, R_HUB, N_BLADES, SWEEP, STROKE, DIAMOND = 92.0, 34.0, 7, 58.0, 11.0, 15.0


def blade(k: int) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """A backswept blade as a quadratic Bezier (start at the hub, control, end at the tip)."""
    a0 = math.radians(k * 360 / N_BLADES - 90)
    a1 = a0 - math.radians(SWEEP)
    am = a0 - math.radians(SWEEP * .3)
    rm = (R_HUB + R_TIP) / 2 * 1.02
    return ((CX + R_HUB * math.cos(a0), CY + R_HUB * math.sin(a0)), (CX + rm * math.cos(am), CY + rm * math.sin(am)),
            (CX + R_TIP * math.cos(a1), CY + R_TIP * math.sin(a1)))


def svg(size: int = 256) -> str:
    blades = "".join(f"M{p0[0]:.1f} {p0[1]:.1f}Q{c[0]:.1f} {c[1]:.1f} {p1[0]:.1f} {p1[1]:.1f}" for p0, c, p1 in map(blade, range(N_BLADES)))
    s = DIAMOND
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 256 256" role="img" aria-label="CentriForge logo">
  <defs><linearGradient id="cf-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TILE0}"/><stop offset="1" stop-color="{TILE1}"/></linearGradient></defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#cf-bg)" stroke="{BORDER}" stroke-width="4"/>
  <circle cx="{CX:g}" cy="{CY:g}" r="{R_TIP:g}" fill="{SKY}" stroke="{GLYPH}" stroke-width="{STROKE:g}"/>
  <path d="{blades}" fill="none" stroke="{GLYPH}" stroke-width="{STROKE:g}" stroke-linecap="round"/>
  <circle cx="{CX:g}" cy="{CY:g}" r="{R_HUB:g}" fill="{WHITE}" stroke="{GLYPH}" stroke-width="{STROKE:g}"/>
  <path d="M{CX:g} {CY - s:g}l{s:g} {s:g}-{s:g} {s:g}-{s:g}-{s:g}z" fill="{AMBER}"/>
</svg>
"""


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:], 16)


def png(size: int) -> Image.Image:
    """The same drawing rasterised with PIL (8x supersampled)."""
    k = 8 * size / 256
    W = 8 * size
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    # tile: diagonal gradient inside the rounded square, then the border
    grad = Image.new("RGBA", (W, W))
    g = ImageDraw.Draw(grad)
    a, b = _rgb(TILE0), _rgb(TILE1)
    for i in range(2 * W):
        f = i / (2 * W)
        g.line([(i, 0), (0, i)], fill=tuple(int(x + (y - x) * f) for x, y in zip(a, b)) + (255,), width=2)
    box = [8 * k, 8 * k, 248 * k, 248 * k]
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=56 * k, fill=255)
    im.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, radius=56 * k, outline=BORDER, width=max(1, round(4 * k)))
    sw = STROKE * k

    def circle(r: float, fill: str):
        d.ellipse([(CX - r - STROKE / 2) * k, (CY - r - STROKE / 2) * k, (CX + r + STROKE / 2) * k, (CY + r + STROKE / 2) * k], fill=GLYPH)
        d.ellipse([(CX - r + STROKE / 2) * k, (CY - r + STROKE / 2) * k, (CX + r - STROKE / 2) * k, (CY + r - STROKE / 2) * k], fill=fill)

    circle(R_TIP, SKY)
    for p0, c, p1 in map(blade, range(N_BLADES)):
        pts = []
        for i in range(41):
            t = i / 40
            pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]))
        d.line([(x * k, y * k) for x, y in pts], fill=GLYPH, width=round(sw), joint="curve")
        for x, y in (pts[0], pts[-1]):   # round caps
            d.ellipse([(x - STROKE / 2) * k, (y - STROKE / 2) * k, (x + STROKE / 2) * k, (y + STROKE / 2) * k], fill=GLYPH)
    circle(R_HUB, WHITE)
    s = DIAMOND
    d.polygon([(CX * k, (CY - s) * k), ((CX + s) * k, CY * k), (CX * k, (CY + s) * k), ((CX - s) * k, CY * k)], fill=AMBER)
    return im.resize((size, size), Image.LANCZOS)


def banner() -> str:
    logo = svg().split("\n", 1)[1].rsplit("</svg>", 1)[0].replace('id="cf-bg"', 'id="cf-bg2"').replace("url(#cf-bg)", "url(#cf-bg2)")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="260" viewBox="0 0 1200 260" role="img" aria-label="CentriForge">
  <rect width="1200" height="260" fill="#F3F4F1"/>
  <path d="M0 259.5H1200" stroke="#D5D9DE"/>
  <g transform="translate(60 30) scale(0.78)">{logo}</g>
  <text x="270" y="140" font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif" font-size="78" font-weight="600" fill="#0C1A2B">Centri<tspan fill="#0B5CAD">Forge</tspan></text>
  <text x="274" y="190" font-family="IBM Plex Mono, Consolas, monospace" font-size="20" letter-spacing="4" fill="#5B6878">COMPRESSOR ENGINEERING SUITE</text>
</svg>
"""


if __name__ == "__main__":
    (ROOT / "frontend/public/favicon.svg").write_text(svg(64))
    (ROOT / "docs/assets/logo.svg").write_text(svg())
    (ROOT / "docs/assets/banner.svg").write_text(banner())
    png(512).save(ROOT / "docs/assets/logo.png")
    png(256).save(ROOT / "packaging/centriforge.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("logo written")
