"""Oil Spill Guardian - brand asset generator (Task 9.2).

Produces, from authored SVG geometry:
  * frontend/public/favicon.ico          - raster .ico (16/32/48) from logo.svg
  * frontend/src/assets/sounds/alert.wav - subtle 2-beep 880 Hz chime (stdlib)
  * scripts/preview.png                  - contact sheet (logo + map icons)

A tiny built-in rasterizer renders the exact authored SVG files (rect /
circle / ellipse / line / polyline + path M/L/C/A/Z + stroke/fill/opacity).
No external SVG lib is available here, so we render + eyeball via the sheet.

Usage:
    python scripts/generate_assets.py
"""
from __future__ import annotations

import math
import re
import struct
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend" / "public"
ICONS = ROOT / "frontend" / "src" / "assets" / "icons"
SOUNDS = ROOT / "frontend" / "src" / "assets" / "sounds"
PREVIEW = ROOT / "scripts" / "preview.png"


# ---------------------------------------------------------------------------
# SVG path tokenizing + sampling (M / L / C / A / Z)
# ---------------------------------------------------------------------------
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _tokenize(d: str) -> list:
    tokens = []
    i = 0
    while i < len(d):
        c = d[i]
        if c in "MLCAZmlcaz":
            tokens.append(c)
            i += 1
        elif c in " \t\n\r,+-.0123456789eE":
            m = _NUM.match(d, i)
            if m:
                tokens.append(float(m.group(0)))
                i = m.end()
            else:
                i += 1
        else:
            i += 1
    return tokens


def _cubic(p0, p1, p2, p3, seg=40):
    pts = [(p0[0], p0[1])]
    for k in range(1, seg + 1):
        t = k / seg
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    pts[-1] = (p3[0], p3[1])
    return pts


def _arc(p1, p2, rx, ry, phi_deg, laf, swf, seg=48):
    """Sample an SVG 'A' arc from p1 to p2 (endpoint -> center param)."""
    x1, y1 = p1
    x2, y2 = p2
    phi = math.radians(phi_deg)
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p = c * dx + s * dy
    y1p = -s * dx + c * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        sc = math.sqrt(lam)
        rx, ry = rx * sc, ry * sc
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = 0.0 if den == 0 else math.sqrt(max(0.0, num / den))
    if laf == swf:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = c * cxp - s * cyp + (x1 + x2) / 2
    cy = s * cxp + c * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        d = math.sqrt((ux * ux + uy * uy) * (vx * vx + vy * vy))
        if d == 0:
            return 0.0
        a = math.acos(max(-1.0, min(1.0, (ux * vx + uy * vy) / d)))
        if ux * vy - uy * vx < 0:
            a = -a
        return a

    x1q = (x1p - cxp) / rx
    y1q = (y1p - cyp) / ry
    x2q = (-x1p - cxp) / rx
    y2q = (-y1p - cyp) / ry
    ta1 = ang(1, 0, x1q, y1q)
    dth = ang(x1q, y1q, x2q, y2q)
    if not swf and dth > 0:
        dth -= 2 * math.pi
    elif swf and dth < 0:
        dth += 2 * math.pi
    pts = [p1]
    for k in range(1, seg + 1):
        a = ta1 + dth * k / seg
        xx, yy = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + c * xx - s * yy, cy + s * xx + c * yy))
    pts[-1] = (x2, y2)
    return pts

def sample_path(d: str) -> list[list[tuple[float, float]]]:
    """Return a list of polylines (each its own subpath/ring sample)."""
    toks = _tokenize(d)
    polylines = []
    i = 0
    cur = (0.0, 0.0)
    start = None
    sub = None

    def num():
        nonlocal i
        v = toks[i]
        i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if isinstance(t, float):
            cmd = "L"
        else:
            cmd = t
            i += 1
        if cmd == "M":
            if sub:
                polylines.append(sub)
            cur = (num(), num())
            start = cur
            sub = [cur]
        elif cmd in ("L", "l"):
            while i < len(toks) and isinstance(toks[i], float):
                x, y = num(), num()
                cur = (cur[0] + x, cur[1] + y) if cmd == "l" else (x, y)
                if sub is None:
                    sub = [cur]
                    start = cur
                else:
                    sub.append(cur)
        elif cmd in ("C", "c"):
            while i < len(toks) and isinstance(toks[i], float):
                p1 = (num(), num())
                p2 = (num(), num())
                p3 = (num(), num())
                if cmd == "c":
                    p1 = (cur[0] + p1[0], cur[1] + p1[1])
                    p2 = (cur[0] + p2[0], cur[1] + p2[1])
                    p3 = (cur[0] + p3[0], cur[1] + p3[1])
                pts = _cubic(cur, p1, p2, p3)
                if sub is None:
                    sub = [pts[0]]
                    start = pts[0]
                else:
                    sub.extend(pts[1:])
                cur = p3
        elif cmd in ("A", "a"):
            rx, ry = num(), num()
            rot = num()
            laf, swf = int(num()), int(num())
            ex, ey = num(), num()
            p2 = (cur[0] + ex, cur[1] + ey) if cmd == "a" else (ex, ey)
            pts = _arc(cur, p2, rx, ry, rot, laf, swf)
            if sub is None:
                sub = [pts[0]]
                start = pts[0]
            else:
                sub.extend(pts[1:])
            cur = p2
        elif cmd in ("Z", "z"):
            if sub and start:
                sub.append(start)
            polylines.append(sub)
            sub = None
            start = None
    if sub:
        polylines.append(sub)
    return polylines


def parse_color(v: str) -> tuple[int, int, int, int] | None:
    v = (v or "").strip()
    if not v or v == "none":
        return None
    if v.startswith("#") and len(v) == 7:
        return (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16), 255)
    if v.startswith("#") and len(v) == 4:
        return (int(v[1] * 2, 16), int(v[2] * 2, 16), int(v[3] * 2, 16), 255)
    raise ValueError(f"unsupported color: {v!r}")


def _parse_point_list(s: str):
    nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", s)]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]



class SvgRenderer:
    """Tiny rasterizer for the subset of SVG used by our authored assets."""

    def __init__(self, svg: str, scale: float):
        self.scale = scale
        self.root = ET.fromstring(svg)
        vb = self.root.get("viewBox")
        if vb:
            parts = [float(x) for x in vb.replace(",", " ").split()]
            self.vbx, self.vby, self.vbw, self.vbh = parts[0], parts[1], parts[2], parts[3]
        else:
            w = float(self.root.get("width", 24))
            h = float(self.root.get("height", w))
            self.vbx, self.vby, self.vbw, self.vbh = 0, 0, w, h
        pw = int(math.ceil(self.vbw * self.scale))
        ph = int(math.ceil(self.vbh * self.scale))
        self.img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.img)

    def _px(self, x):
        return (x - self.vbx) * self.scale

    def _py(self, y):
        return (y - self.vby) * self.scale

    def _pts(self, pts):
        return [(self._px(x), self._py(y)) for x, y in pts]

    def _inherited(self, el, attr, default):
        v = el.get(attr)
        if v is None:
            v = self.root.get(attr)
        return v if v is not None else default

    def _fill(self, el, default="none"):
        return parse_color(self._inherited(el, "fill", default))

    def _stroke(self, el):
        return parse_color(self._inherited(el, "stroke", "none"))

    def _sw(self, el):
        return float(self._inherited(el, "stroke-width", "1")) * self.scale

    def _lcap(self, el):
        return self._inherited(el, "stroke-linecap", "butt")

    def _opacity(self, el):
        try:
            return float(el.get("opacity", "1"))
        except (TypeError, ValueError):
            return 1.0

    def _new(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def _round_caps(self, ld, pts, color, sw, cap):
        if cap != "round":
            return
        r = sw / 2.0
        for pt in (pts[0], pts[-1]):
            ld.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill=color)

    def _stroke_line(self, pts, el):
        layer = self._new()
        ld = ImageDraw.Draw(layer)
        stroke = self._stroke(el)
        if not stroke:
            return layer
        sw = max(1, int(round(self._sw(el))))
        cap = self._lcap(el)
        ld.line(pts, fill=stroke, width=sw, joint="curve")
        self._round_caps(ld, pts, stroke, sw, cap)
        return layer

    def _draw_layer(self, el):
        tag = el.tag.rsplit("}", 1)[-1]
        layer = None
        if tag == "circle":
            cx = self._px(float(el.get("cx", 0)))
            cy = self._py(float(el.get("cy", 0)))
            r = float(el.get("r", 0)) * self.scale
            bbox = [cx - r, cy - r, cx + r, cy + r]
            layer = self._new()
            ld = ImageDraw.Draw(layer)
            if self._fill(el):
                ld.ellipse(bbox, fill=self._fill(el))
            if self._stroke(el):
                ld.ellipse(bbox, outline=self._stroke(el), width=max(1, int(round(self._sw(el)))))
        elif tag == "ellipse":
            cx = self._px(float(el.get("cx", 0)))
            cy = self._py(float(el.get("cy", 0)))
            rx = float(el.get("rx", 0)) * self.scale
            ry = float(el.get("ry", 0)) * self.scale
            bbox = [cx - rx, cy - ry, cx + rx, cy + ry]
            layer = self._new()
            ld = ImageDraw.Draw(layer)
            if self._fill(el):
                ld.ellipse(bbox, fill=self._fill(el))
            if self._stroke(el):
                ld.ellipse(bbox, outline=self._stroke(el), width=max(1, int(round(self._sw(el)))))
        elif tag == "rect":
            x = self._px(float(el.get("x", 0)))
            y = self._py(float(el.get("y", 0)))
            w = float(el.get("width", 0)) * self.scale
            h = float(el.get("height", 0)) * self.scale
            rx = float(el.get("rx", 0)) * self.scale
            bbox = [x, y, x + w, y + h]
            layer = self._new()
            ld = ImageDraw.Draw(layer)
            if self._fill(el):
                ld.rounded_rectangle(bbox, radius=rx, fill=self._fill(el))
            if self._stroke(el):
                ld.rounded_rectangle(bbox, radius=rx, outline=self._stroke(el),
                                     width=max(1, int(round(self._sw(el)))))
        elif tag == "line":
            pts = [(self._px(float(el.get("x1", 0))), self._py(float(el.get("y1", 0)))),
                   (self._px(float(el.get("x2", 0))), self._py(float(el.get("y2", 0))))]
            layer = self._stroke_line(pts, el)
        elif tag == "polyline":
            layer = self._stroke_line(self._pts(_parse_point_list(el.get("points", ""))), el)
        elif tag == "path":
            layer = self._new()
            ld = ImageDraw.Draw(layer)
            polylines = sample_path(el.get("d", ""))
            fill = self._fill(el)
            stroke = self._stroke(el)
            if fill:
                for ring in polylines:
                    ld.polygon(self._pts(ring), fill=fill)
            if stroke:
                sw = max(1, int(round(self._sw(el))))
                cap = self._lcap(el)
                for ring in polylines:
                    sp = self._pts(ring)
                    if len(sp) > 1:
                        ld.line(sp, fill=stroke, width=sw, joint="curve")
                        self._round_caps(ld, sp, stroke, sw, cap)
        return layer


    def render(self):
        for el in self.root:
            tag = el.tag.rsplit("}", 1)[-1]
            if tag in ("title", "desc", "defs"):
                continue
            layer = self._draw_layer(el)
            if layer is None:
                continue
            opacity = self._opacity(el)
            if opacity >= 1.0:
                self.img.alpha_composite(layer)
            else:
                faded = layer.copy()
                a = faded.split()[3].point(lambda v: int(v * opacity))
                faded.putalpha(a)
                self.img.alpha_composite(faded)
        return self.img


def render_svg_file(path: Path, size: int) -> Image.Image:
    svg = path.read_text(encoding="utf-8")
    r = SvgRenderer(svg, scale=size)
    img = r.render()
    if img.size != (size, size):
        img = img.resize((size, size), Image.LANCZOS)
    return img


# ---------------------------------------------------------------------------
# Favicon (.ico) from logo.svg
# ---------------------------------------------------------------------------
def build_favicon() -> None:
    master = render_svg_file(PUBLIC / "logo.svg", 11)  # 48*11 = 528px master
    master = master.resize((512, 512), Image.LANCZOS)
    out = PUBLIC / "favicon.ico"
    master.save(out, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    print(f"[assets] favicon.ico wrote {out.stat().st_size} bytes")


def build_favicon_svg() -> None:
    # Verify the crisp SVG favicon parses + renders without error.
    render_svg_file(PUBLIC / "favicon.svg", 96)
    print("[assets] favicon.svg OK")


# ---------------------------------------------------------------------------
# Alert sound — subtle 2-beep 880 Hz chime (pure stdlib, low volume)
# ---------------------------------------------------------------------------
def build_alert_sound() -> None:
    sample_rate = 22_050
    freq = 880.0
    beep = 0.15      # seconds per beep
    gap = 0.02       # gap between beeps
    total = beep * 2 + gap
    n = int(sample_rate * total)
    frames = bytearray()

    def envelope(t, dur):
        edge = 0.012  # 12 ms rise/fall to avoid clicks
        if t < edge:
            return t / edge
        if t > dur - edge:
            return max(0.0, (dur - t) / edge)
        return 1.0

    for i in range(n):
        t = i / sample_rate
        # two-beep pattern: beep1 [0,beep), silence [beep,beep+gap), beep2 ...
        if t < beep:
            val = math.sin(2 * math.pi * freq * t) * envelope(t, beep)
        elif t < beep + gap:
            val = 0.0
        elif t < beep * 2 + gap:
            t2 = t - (beep + gap)
            val = math.sin(2 * math.pi * freq * t2) * envelope(t2, beep)
        else:
            val = 0.0
        amp = 0.28  # subtle — fires on every alert
        sample = int(max(-1.0, min(1.0, val * amp)) * 32767)
        frames += struct.pack("<h", sample)

    SOUNDS.mkdir(parents=True, exist_ok=True)
    path = SOUNDS / "alert.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(bytes(frames))
    dur = len(frames) / sample_rate / 2
    print(f"[assets] alert.wav wrote {path.stat().st_size} bytes ({dur:.2f}s)")


# ---------------------------------------------------------------------------
# Preview contact sheet (logo + every icon) for visual verification
# ---------------------------------------------------------------------------
def build_preview() -> None:
    files = [("logo.svg", PUBLIC)]
    icons = sorted(ICONS.glob("*.svg"))
    labels = [(p.stem, p) for p in icons]
    labels.insert(0, ("favicon.svg", PUBLIC / "favicon.svg"))
    labels.insert(0, ("logo.svg", PUBLIC / "logo.svg"))

    cell = 96
    cols = 5
    rows = math.ceil(len(labels) / cols)
    sheet = Image.new("RGBA", (cols * cell, rows * cell), (2, 6, 23, 255))
    draw = ImageDraw.Draw(sheet)
    for idx, (name, path) in enumerate(labels):
        icon = render_svg_file(path, cell - 28)
        x = (idx % cols) * cell
        y = (idx // cols) * cell
        ox = x + (cell - icon.width) // 2
        oy = y + (cell - icon.height) // 2
        sheet.alpha_composite(icon, (ox, oy))
        draw.text((x + 6, y + 4), name, fill=(148, 163, 184, 255))
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(PREVIEW)
    print(f"[assets] preview sheet wrote {PREVIEW.name}")


def main() -> None:
    build_favicon_svg()
    build_favicon()
    build_alert_sound()
    build_preview()
    print("[assets] done")


if __name__ == "__main__":
    main()

