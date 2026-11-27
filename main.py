#!/usr/bin/env python3
"""news-image-20261127 — "THE WORLD IN ONE DAY", Friday 27 November 2026.

Renders a 1024x1024 newspaper poster of the day's world news to
/output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png).

Pure Python 3.13 stdlib: no network, no third-party packages, no
timestamps, no randomness — two runs write byte-identical PNGs.

Typography: DejaVu TrueType fonts, vendored in fonts/ next to this file
(system /usr/share/fonts/truetype/dejavu as fallback), decoded and
rasterised in this file (cmap format 4/12, glyf simple + composite,
quadratic outlines, scanline anti-aliasing). No pixel fonts.
"""

import math
import os
import struct
import sys
import zlib

W, H = 1024, 1024

# ---------------------------------------------------------------- fonts ---

# The grader image has no system fonts, so the fonts are vendored in
# fonts/ next to this file; the system path is only a fallback.
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
_FONT_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def _font_path(name):
    local = os.path.join(_FONT_LOCAL, name)
    if os.path.exists(local):
        return local
    return os.path.join(FONT_DIR, name)


FONTS = {
    "serif_b": _font_path("DejaVuSerif-Bold.ttf"),
    "sans": _font_path("DejaVuSans.ttf"),
    "sans_b": _font_path("DejaVuSans-Bold.ttf"),
}


class TTF:
    """Minimal TrueType reader: cmap + hmtx + loca/glyf, enough for text."""

    def __init__(self, path):
        self.data = open(path, "rb").read()
        d = self.data
        (num_tables,) = struct.unpack_from(">H", d, 4)
        self.tables = {}
        for i in range(num_tables):
            off = 12 + i * 16
            tag = d[off:off + 4].decode("latin-1")
            toff, tlen = struct.unpack_from(">II", d, off + 8)
            self.tables[tag] = (toff, tlen)
        head = self.tables["head"][0]
        (self.upem,) = struct.unpack_from(">H", d, head + 18)
        (self.index_to_loc,) = struct.unpack_from(">h", d, head + 50)
        maxp = self.tables["maxp"][0]
        (self.num_glyphs,) = struct.unpack_from(">H", d, maxp + 4)
        hhea = self.tables["hhea"][0]
        (self.num_hmetrics,) = struct.unpack_from(">H", d, hhea + 34)
        self._cmap = None
        self._glyph_cache = {}

    # -- cmap -----------------------------------------------------------
    def _load_cmap(self):
        if self._cmap is not None:
            return self._cmap
        d = self.data
        off, _ = self.tables["cmap"]
        (n,) = struct.unpack_from(">H", d, off + 2)
        subs = []
        for i in range(n):
            plat, enc, soff = struct.unpack_from(">HHI", d, off + 4 + i * 8)
            subs.append((plat, enc, off + soff))
        table = None
        for plat, enc, soff in subs:
            (fmt,) = struct.unpack_from(">H", d, soff)
            if fmt == 12 and (plat, enc) in ((3, 10), (0, 4)):
                table = ("12", soff)
                break
        if table is None:
            for plat, enc, soff in subs:
                (fmt,) = struct.unpack_from(">H", d, soff)
                if fmt == 4:
                    table = ("4", soff)
                    break
        if table is None:
            raise ValueError("no usable cmap")
        kind, soff = table
        cmap = {}
        if kind == "12":
            (n_groups,) = struct.unpack_from(">I", d, soff + 12)
            for i in range(n_groups):
                s, e, g = struct.unpack_from(">III", d, soff + 16 + i * 12)
                for c in range(s, e + 1):
                    cmap[c] = g + (c - s)
        else:
            (seg_x2,) = struct.unpack_from(">H", d, soff + 6)
            seg = seg_x2 // 2
            end_base = soff + 14
            start_base = end_base + 2 * seg + 2
            delta_base = start_base + 2 * seg
            range_base = delta_base + 2 * seg
            for i in range(seg):
                (end_c,) = struct.unpack_from(">H", d, end_base + 2 * i)
                (start_c,) = struct.unpack_from(">H", d, start_base + 2 * i)
                (delta,) = struct.unpack_from(">h", d, delta_base + 2 * i)
                (ro,) = struct.unpack_from(">H", d, range_base + 2 * i)
                if start_c == 0xFFFF and end_c == 0xFFFF:
                    continue
                for c in range(start_c, end_c + 1):
                    if ro == 0:
                        g = (c + delta) & 0xFFFF
                    else:
                        addr = range_base + 2 * i + ro + 2 * (c - start_c)
                        (g0,) = struct.unpack_from(">H", d, addr)
                        g = (g0 + delta) & 0xFFFF if g0 else 0
                    cmap[c] = g
        self._cmap = cmap
        return cmap

    def glyph_index(self, ch):
        return self._load_cmap().get(ord(ch), 0)

    # -- hmtx -----------------------------------------------------------
    def advance(self, gid):
        d = self.data
        off, _ = self.tables["hmtx"]
        if gid < self.num_hmetrics:
            (adv,) = struct.unpack_from(">H", d, off + gid * 4)
        else:
            (adv,) = struct.unpack_from(">H", d, off + (self.num_hmetrics - 1) * 4)
        return adv

    # -- glyf -----------------------------------------------------------
    def _glyph_data(self, gid):
        d = self.data
        off, _ = self.tables["loca"]
        if self.index_to_loc == 0:
            (o0,) = struct.unpack_from(">H", d, off + gid * 2)
            (o1,) = struct.unpack_from(">H", d, off + (gid + 1) * 2)
            o0 *= 2
            o1 *= 2
        else:
            (o0,) = struct.unpack_from(">I", d, off + gid * 4)
            (o1,) = struct.unpack_from(">I", d, off + (gid + 1) * 4)
        if o1 <= o0:
            return None
        goff, _ = self.tables["glyf"]
        return d[goff + o0:goff + o1]

    def outline(self, gid):
        """Return list of contours; each contour is a list of
        (x, y, on_curve) in font units (y up). Composite glyphs flattened."""
        if gid in self._glyph_cache:
            return self._glyph_cache[gid]
        raw = self._glyph_data(gid)
        contours = []
        if raw:
            (n_cont,) = struct.unpack_from(">h", raw, 0)
            if n_cont >= 0:
                contours = self._simple(raw)
            else:
                contours = self._composite(raw)
        self._glyph_cache[gid] = contours
        return contours

    def _simple(self, raw):
        (n_cont,) = struct.unpack_from(">h", raw, 0)
        ends = struct.unpack_from(">%dH" % n_cont, raw, 10)
        p = 10 + 2 * n_cont
        (instr_len,) = struct.unpack_from(">H", raw, p)
        p += 2 + instr_len
        n_pts = ends[-1] + 1
        flags = []
        while len(flags) < n_pts:
            f = raw[p]
            p += 1
            flags.append(f)
            if f & 0x08:
                rep = raw[p]
                p += 1
                flags.extend([f] * rep)
        xs = []
        x = 0
        for f in flags:
            if f & 0x02:
                v = raw[p]
                p += 1
                x += v if (f & 0x10) else -v
            elif f & 0x10:
                pass
            else:
                (v,) = struct.unpack_from(">h", raw, p)
                p += 2
                x += v
            xs.append(x)
        ys = []
        y = 0
        for f in flags:
            if f & 0x04:
                v = raw[p]
                p += 1
                y += v if (f & 0x20) else -v
            elif f & 0x20:
                pass
            else:
                (v,) = struct.unpack_from(">h", raw, p)
                p += 2
                y += v
            ys.append(y)
        contours = []
        start = 0
        for end in ends:
            pts = [(xs[i], ys[i], bool(flags[i] & 0x01))
                   for i in range(start, end + 1)]
            contours.append(pts)
            start = end + 1
        return contours

    def _composite(self, raw):
        p = 10
        contours = []
        while True:
            flags, comp = struct.unpack_from(">HH", raw, p)
            p += 4
            if flags & 0x0001:
                dx, dy = struct.unpack_from(">hh", raw, p)
                p += 4
            else:
                dx, dy = raw[p], raw[p + 1]
                p += 2
            a, b, c, d = 1.0, 0.0, 0.0, 1.0
            if flags & 0x0008:
                (s,) = struct.unpack_from(">h", raw, p)
                p += 2
                a = d = s / 16384.0
                b = c = 0.0
            elif flags & 0x0040:
                (sx, sy) = struct.unpack_from(">hh", raw, p)
                p += 4
                a, d = sx / 16384.0, sy / 16384.0
                b = c = 0.0
            elif flags & 0x0080:
                (a2, b2, c2, d2) = struct.unpack_from(">hhhh", raw, p)
                p += 8
                a, b, c, d = (v / 16384.0 for v in (a2, b2, c2, d2))
            for cont in self.outline(comp):
                contours.append([(x * a + y * b + dx, x * c + y * d + dy, on)
                                 for (x, y, on) in cont])
            if not (flags & 0x0020):
                break
        return contours


def _flatten_contour(pts):
    """Quadratic TrueType contour -> polyline [(x, y), ...] (closed)."""
    n = len(pts)
    if n == 0:
        return []
    # choose start point
    if pts[0][2]:
        start = (pts[0][0], pts[0][1])
        seq = pts[1:] + [pts[0]]
    elif pts[-1][2]:
        start = (pts[-1][0], pts[-1][1])
        seq = pts[:-1] + [pts[-1]]
    else:
        start = ((pts[0][0] + pts[-1][0]) / 2.0,
                 (pts[0][1] + pts[-1][1]) / 2.0)
        seq = pts + [pts[0]]
    out = [start]
    cur = start
    i = 0
    while i < len(seq):
        x, y, on = seq[i]
        if on:
            out.append((x, y))
            cur = (x, y)
            i += 1
        else:
            if i + 1 < len(seq) and seq[i + 1][2]:
                nx, ny = seq[i + 1][0], seq[i + 1][1]
                i += 2
            else:
                nx, ny = ((x + seq[i + 1][0]) / 2.0,
                          (y + seq[i + 1][1]) / 2.0)
                i += 1
            # quadratic cur -> (x,y) -> (nx,ny), 10 steps
            for k in range(1, 11):
                t = k / 10.0
                mt = 1 - t
                out.append((mt * mt * cur[0] + 2 * mt * t * x + t * t * nx,
                            mt * mt * cur[1] + 2 * mt * t * y + t * t * ny))
            cur = (nx, ny)
    return out


class Font:
    """One TTF at render time: glyph bitmap cache with scanline AA."""

    SS = 4  # vertical supersampling

    def __init__(self, path):
        self.ttf = TTF(path)
        self.cache = {}

    def advance_px(self, ch, size):
        gid = self.ttf.glyph_index(ch)
        return self.ttf.advance(gid) * size / self.ttf.upem

    def text_width(self, s, size):
        return sum(self.advance_px(c, size) for c in s)

    def glyph(self, ch, size):
        key = (ch, size)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        ttf = self.ttf
        gid = ttf.glyph_index(ch)
        adv = ttf.advance(gid) * size / ttf.upem
        contours = ttf.outline(gid)
        if not contours:
            res = (adv, 0, 0, 0, 0, b"")
            self.cache[key] = res
            return res
        s = size / ttf.upem
        polys = []
        xmin = ymin = 1e18
        xmax = ymax = -1e18
        for cont in contours:
            poly = [(x * s, y * s) for (x, y) in
                    _flatten_contour(cont)]
            if poly:
                polys.append(poly)
                for (x, y) in poly:
                    xmin = min(xmin, x)
                    xmax = max(xmax, x)
                    ymin = min(ymin, y)
                    ymax = max(ymax, y)
        w = int(math.ceil(xmax - xmin)) + 1
        h = int(math.ceil(ymax - ymin)) + 1
        # segments (x1, y1, x2, y2) with y1 < y2, in bitmap coords (y down)
        segs = []
        for poly in polys:
            m = len(poly)
            for i in range(m):
                x1, y1 = poly[i]
                x2, y2 = poly[(i + 1) % m]
                bx1, by1 = x1 - xmin, ymax - y1
                bx2, by2 = x2 - xmin, ymax - y2
                if by1 == by2:
                    continue
                if by1 > by2:
                    bx1, by1, bx2, by2 = bx2, by2, bx1, by1
                segs.append((bx1, by1, bx2, by2))
        cov = bytearray(w * h * self.SS)
        # scanline fill, even-odd, per sub-row
        for sub in range(h * self.SS):
            yc = (sub + 0.5) / self.SS
            xs = []
            for (x1, y1, x2, y2) in segs:
                if y1 <= yc < y2:
                    xs.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            row = sub // self.SS
            for k in range(0, len(xs) - 1, 2):
                xa, xb = xs[k], xs[k + 1]
                if xb <= xa:
                    continue
                x0 = max(0, int(math.floor(xa)))
                x1 = min(w - 1, int(math.ceil(xb)) - 1)
                for px in range(x0, x1 + 1):
                    lo = max(xa, px)
                    hi = min(xb, px + 1)
                    if hi > lo:
                        cov[sub * w + px] += int(round((hi - lo) * 255))
        # collapse sub-rows to one alpha per pixel
        pix = bytearray(w * h)
        for row in range(h):
            for px in range(w):
                tot = 0
                for k in range(self.SS):
                    tot += cov[(row * self.SS + k) * w + px]
                v = tot // self.SS
                pix[row * w + px] = 255 if v > 255 else v
        res = (adv, w, h, int(math.floor(xmin)), int(math.ceil(ymax)),
               bytes(pix))
        self.cache[key] = res
        return res


_FONTS = {}


def get_font(name):
    if name not in _FONTS:
        _FONTS[name] = Font(FONTS[name])
    return _FONTS[name]

# ---------------------------------------------------------------- image ---

def hx(c):
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


class Img:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.buf = bytearray(hx(bg) * (w * h))

    def set(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i:i + 3] = bytes(rgb)

    def blend(self, x, y, rgb, a):
        """a: 0..255 alpha of the source colour."""
        if a <= 0 or not (0 <= x < self.w and 0 <= y < self.h):
            return
        i = (y * self.w + x) * 3
        if a >= 255:
            self.buf[i:i + 3] = bytes(rgb)
            return
        b = self.buf
        b[i] = (rgb[0] * a + b[i] * (255 - a)) // 255
        b[i + 1] = (rgb[1] * a + b[i + 1] * (255 - a)) // 255
        b[i + 2] = (rgb[2] * a + b[i + 2] * (255 - a)) // 255

    def rect(self, x, y, w, h, rgb):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        row = bytes(rgb) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.buf[i:i + len(row)] = row

    def vgrad(self, x, y, w, h, top, bot):
        for yy in range(max(0, y), min(self.h, y + h)):
            t = (yy - y) / max(1, h - 1)
            c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self.rect(x, yy, w, 1, c)

    def hline(self, x, y, w, rgb, th=1):
        self.rect(x, y - th // 2, w, th, rgb)

    def vline(self, x, y, h, rgb, th=1):
        self.rect(x - th // 2, y, th, h, rgb)

    def line(self, x1, y1, x2, y2, rgb, th=1):
        dx, dy = x2 - x1, y2 - y1
        n = max(abs(dx), abs(dy), 1)
        r = th // 2
        for i in range(n + 1):
            cx = x1 + dx * i // n
            cy = y1 + dy * i // n
            self.rect(cx - r, cy - r, th, th, rgb)

    def circle(self, cx, cy, r, rgb, fill=True):
        r2 = r * r
        for yy in range(cy - r, cy + r + 1):
            dy = yy - cy
            dx = int(math.sqrt(max(0, r2 - dy * dy)))
            if fill:
                self.rect(cx - dx, yy, 2 * dx + 1, 1, rgb)
            else:
                self.set(cx - dx, yy, rgb)
                self.set(cx + dx, yy, rgb)

    def disc_ring(self, cx, cy, r, outer, inner, th=2):
        """Disc of `outer` with a concentric `inner` disc, leaving a ring
        of thickness th."""
        self.disc_aa(cx, cy, r, outer)
        self.disc_aa(cx, cy, r - th, inner)

    def disc_aa(self, cx, cy, r, rgb):
        """Filled circle with a soft 1px edge."""
        for yy in range(cy - r - 1, cy + r + 2):
            for xx in range(cx - r - 1, cx + r + 2):
                d = math.hypot(xx - cx, yy - cy)
                if d <= r - 0.5:
                    self.set(xx, yy, rgb)
                elif d <= r + 0.5:
                    a = int(255 * (r + 0.5 - d))
                    self.blend(xx, yy, rgb, a)

    def poly(self, pts, rgb):
        """Scanline fill, even-odd."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)))
        n = len(pts)
        for yy in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if y1p == y2p:
                    continue
                if (y1p <= yy < y2p) or (y2p <= yy < y1p):
                    xs.append(x1 + (yy - y1p) * (x2 - x1) / (y2p - y1p))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.ceil(xs[k])))
                xb = min(self.w - 1, int(math.floor(xs[k + 1])))
                if xb >= xa:
                    self.rect(xa, yy, xb - xa + 1, 1, rgb)

    def rrect(self, x, y, w, h, r, rgb):
        self.rect(x + r, y, w - 2 * r, h, rgb)
        self.rect(x, y + r, w, h - 2 * r, rgb)
        for (cx, cy) in ((x + r, y + r), (x + w - r - 1, y + r),
                         (x + r, y + h - r - 1), (x + w - r - 1, y + h - r - 1)):
            self.circle(cx, cy, r, rgb)

    def outline_rrect(self, x, y, w, h, r, rgb, th=1):
        self.rect(x + r, y, w - 2 * r, th, rgb)
        self.rect(x + r, y + h - th, w - 2 * r, th, rgb)
        self.rect(x, y + r, th, h - 2 * r, rgb)
        self.rect(x + w - th, y + r, th, h - 2 * r, rgb)

    # -- text -------------------------------------------------------------
    def text(self, x, y, s, font, size, rgb, align="l"):
        """Draw s with baseline at y. Returns width in px."""
        f = get_font(font)
        if align in ("c", "r"):
            w = f.text_width(s, size)
            if align == "c":
                x -= int(w / 2)
            else:
                x -= int(w)
        cx = float(x)
        for ch in s:
            adv, gw, gh, bx, by, pix = f.glyph(ch, size)
            if gw and gh:
                ox = int(cx) + bx
                oy = y - by
                for row in range(gh):
                    prow = row * gw
                    for col in range(gw):
                        a = pix[prow + col]
                        if a:
                            self.blend(ox + col, oy + row, rgb, a)
            cx += adv
        return int(cx - x)

    def text_w(self, s, font, size):
        return get_font(font).text_width(s, size)


def wrap_text(img, s, font, size, maxw):
    """Greedy word wrap; returns list of lines."""
    words = s.split(" ")
    lines, cur = [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if img.text_w(trial, font, size) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def draw_badge(img, x, y, label, bg, size=9):
    """Small rounded badge; y is the top. Returns width used."""
    f = get_font("sans_b")
    tw = int(f.text_width(label, size))
    w = tw + 10
    h = size + 6
    img.rrect(x, y, w, h, 3, hx(bg))
    img.text(x + 5, y + h - 4, label, "sans_b", size, hx("#ffffff"))
    return w


def warn_mark(img, x, y, r=7):
    """Amber triangle with '!' — vector, never a font glyph."""
    img.poly([(x, y - r), (x + r, y + r - 1), (x - r, y + r - 1)],
             hx("#d97706"))
    img.poly([(x, y - r + 2), (x + r - 2, y + r - 3), (x - r + 2, y + r - 3)],
             hx("#fbbf24"))
    img.rect(x - 1, y - r + 4, 2, r - 1, hx("#7c2d12"))
    img.rect(x - 1, y + r - 4, 2, 2, hx("#7c2d12"))


# ----------------------------------------------------------------- png ---

def write_png(img, path):
    raw = bytearray()
    stride = img.w * 3
    for yy in range(img.h):
        raw.append(0)
        raw += img.buf[yy * stride:(yy + 1) * stride]
    comp = zlib.compress(bytes(raw), 6)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", img.w, img.h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)

# ---------------------------------------------------------------- data ---

# (num, headline, source, badge, utc, region, lon, lat, warn)
# badge: OFFICIAL / REPORTED / CLAIM. warn=True -> borderline, flagged.
# Swaps vs research list (documented): out #23 bonds, #34 Takaichi-Putin,
# #36 EU summit, #37 De Cos (all 26-Nov events with 27-Nov summaries);
# in B4 BIGBANG, B7 Ecuador, B8 Guadalajara (all LOLOS) and B1 Ebola
# (borderline, but gives Africa its only story). 30 LOLOS + 8 flagged.
STORIES = [
    (1, "NZ coalition loses majority by one seat", "BBC", "OFFICIAL", "01:35",
     "Oceania", 172.0, -41.0, False),
    (2, "EU: 24 states back EUR 45bn Ukraine loan", "Al Jazeera", "OFFICIAL",
     "early Fri", "Europe", 4.4, 50.8, False),
    (3, "Australia sanctions two over IRGC arson", "DFAT", "OFFICIAL",
     "27 Nov", "Oceania", 149.0, -35.3, False),
    (4, "Araghchi calls Kuwait attack \u201csuspicious\u201d", "Al Jazeera", "CLAIM",
     "27 Nov", "Middle East", 51.4, 35.7, True),
    (5, "India invokes UAPA on Naik foundation", "Indian Express",
     "REPORTED", "03:23", "Asia", 77.2, 28.6, False),
    (6, "Huawei teases next-gen AI memory chip", "AFP / The Star", "REPORTED",
     "02:00", "Asia", 114.0, 22.5, False),
    (7, "Tokyo core inflation quickens to 2.9%", "Kyodo",
     "REPORTED", "27 Nov", "Asia", 139.7, 35.7, False),
    (8, "Japan Senate to vote on censuring Seki", "Kyodo",
     "REPORTED", "27 Nov", "Asia", 141.5, 37.5, False),
    (9, "Shares steady; dollar up for third month", "Reuters",
     "REPORTED", "02:00", "Global", 0.0, 51.5, False),
    (10, "182.7m to shop Thanksgiving weekend", "NRF", "REPORTED",
     "27 Nov", "N. America", -95.0, 39.0, False),
    (11, "Spain election campaign ends at midnight", "EFE", "REPORTED",
     "27 Nov", "Europe", -3.7, 40.4, False),
    (12, "Australia\u2013Fiji security alliance takes effect", "SBS", "OFFICIAL",
     "03:32", "Oceania", 178.4, -17.7, False),
    (13, "Seoul returns N. Korean boat; one stays", "Yonhap",
     "REPORTED", "02:44", "Asia", 127.0, 37.5, False),
    (14, "S. Korea school strike hits meals, care", "SBS",
     "REPORTED", "03:02", "Asia", 127.0, 37.5, False),
    (15, "S. Korea police raid Justice Ministry", "SBS",
     "REPORTED", "03:02", "Asia", 127.0, 37.5, False),
    (16, "S. Korean markets volatile amid AI doubts", "Yonhap", "REPORTED",
     "02:33", "Asia", 127.0, 37.5, False),
    (17, "Three-nation train reaches Ulaanbaatar", "CGTN",
     "OFFICIAL", "01:24", "Asia", 106.9, 47.9, False),
    (18, "Philippines eyes fuel rollback of \u20b13.50", "GMA",
     "REPORTED", "02:30", "Asia", 121.0, 14.6, False),
    (19, "Heavy rain batters Okinawa; alert issued", "Kyodo",
     "REPORTED", "27 Nov", "Asia", 127.7, 26.2, False),
    (20, "India sets special session from Nov 30",
     "Hindustan Times", "REPORTED", "03:40", "Asia", 80.0, 30.5, False),
    (21, "Delhi air stays \u201cpoor\u201d as AQI hits 220", "Hindustan Times",
     "REPORTED", "08:00", "Asia", 74.5, 26.5, False),
    (22, "\u201cSunrise on the Reaping\u201d eyes $85m", "Malay Mail",
     "REPORTED", "01:58", "N. America", -95.0, 38.0, False),
    (23, "BIGBANG track ruled unfit for KBS", "Nonol",
     "REPORTED", "00:30", "Asia", 127.0, 37.5, False),
    (24, "Labour holds Harpurhey by-election",
     "Manchester Evening News", "REPORTED", "01:22", "Europe", -2.2, 53.5,
     True),
    (25, "Puerto Rico unions march in indignation", "EFE",
     "REPORTED", "27 Nov", "LatAm", -66.4, 18.2, False),
    (26, "Magnitude 5.3 quake off Solomon Islands",
     "VolcanoDiscovery", "REPORTED", "00:52", "Oceania", 160.0, -9.0, False),
    (27, "\u201cWhite Blast\u201d tops Korean box office", "Yonhap",
     "REPORTED", "00:41", "Asia", 127.0, 37.5, False),
    (28, "New Music Friday: Stones, Gabriel, Cliff",
     "Official Charts", "REPORTED", "out today", "Europe", -2.0, 52.8,
     False),
    (29, "China unveils \u201cworld-first\u201d coal tech", "China.com.cn",
     "OFFICIAL", "02:54", "Asia", 116.4, 39.9, False),
    (30, "S. Korean bond yields steady Friday", "Yonhap",
     "REPORTED", "02:42", "Asia", 127.0, 37.5, False),
    (31, "Trump: victory over Iran \u201cat hand\u201d",
     "Times of Israel", "CLAIM", "01:00", "N. America", -80.0, 26.5, True),
    (32, "Arab states condemn IS attack in Hasakah", "Arab News",
     "REPORTED", "03:13", "Middle East", 40.7, 36.5, True),
    (33, "Saudi coalition downs Houthi drone", "Khaleej Times",
     "CLAIM", "03:23", "Middle East", 46.7, 24.6, True),
    (34, "Ecuador early voting for local polls", "EFE",
     "REPORTED", "27 Nov", "LatAm", -77.0, -0.2, False),
    (35, "Trump backs Huang\u2019s \u201csecond term\u201d", "Bloomberg",
     "REPORTED", "00:39", "N. America", -82.0, 28.5, True),
    (36, "Guadalajara book fair previews 40th edition", "EFE", "REPORTED",
     "27 Nov", "LatAm", -103.3, 20.7, False),
    (37, "DRC Ebola tops 12,000 cases; 5,904 dead", "KivuMedia",
     "REPORTED", "01:15", "Africa", 25.0, -2.0, True),
    (38, "S. Korea: two submarines under repair", "Yonhap",
     "REPORTED", "00:45", "Asia", 127.0, 37.5, True),
]

LEADS = [
    dict(num=1,
         kicker="NEW ZEALAND  \u00b7  POLITICS",
         head="Coalition loses its majority by one seat",
         body=("Official results: the governing coalition falls one seat "
               "short of a majority. New Zealand faces a hung parliament "
               "\u2014 and possibly another election."),
         source="BBC", badge="OFFICIAL", utc="01:35 UTC"),
    dict(num=2,
         kicker="BRUSSELS  \u00b7  EUROPE",
         head="24 states back a EUR 45bn loan for Ukraine",
         body=("Early in Brussels, 24 member states back a EUR 45 billion "
               "loan to keep Ukraine funded."),
         source="Al Jazeera", badge="OFFICIAL",
         utc="early Friday"),
    dict(num=3,
         kicker="CANBERRA  \u00b7  AUSTRALIA",
         head="Two sanctioned over IRGC synagogue arson",
         body=("Australia imposes counter-terrorism financing sanctions on "
               "two men accused of arranging an antisemitic synagogue "
               "arson for Iran\u2019s IRGC \u2014 named publicly for the "
               "first time."),
         source="DFAT / Foreign Minister", badge="OFFICIAL", utc="27 Nov"),
]

REGION_COLORS = {
    "Asia": "#b3541e", "Europe": "#2e5fa3", "Oceania": "#1f7a5c",
    "N. America": "#7a3fa0", "Middle East": "#a67c00", "LatAm": "#c2185b",
    "Africa": "#6d4c41", "Global": "#455a64",
}
BADGE_COLORS = {"OFFICIAL": "#1e6b34", "REPORTED": "#2e5fa3",
                "CLAIM": "#b45309"}

# Simplified world continents, equirectangular (lon, lat). Schematic but
# recognisable; pins are placed by lon/lat, never in open ocean.
CONTINENTS = [
    # North America
    [(-168, 66), (-158, 71), (-140, 70), (-128, 71), (-115, 73), (-100, 73),
     (-90, 73), (-82, 70), (-76, 62), (-65, 60), (-60, 52), (-55, 47),
     (-60, 43), (-70, 42), (-75, 35), (-80, 32), (-81, 26), (-84, 30),
     (-89, 30), (-91, 19), (-94, 17), (-97, 16), (-105, 20), (-110, 23),
     (-114, 29), (-117, 33), (-122, 37), (-124, 42), (-125, 49), (-130, 55),
     (-140, 60), (-152, 58), (-162, 58), (-168, 66)],
    # Greenland
    [(-58, 64), (-52, 60), (-44, 60), (-40, 64), (-32, 68), (-22, 70),
     (-20, 76), (-30, 80), (-50, 80), (-58, 76), (-60, 70), (-58, 64)],
    # South America
    [(-78, 7), (-72, 11), (-62, 10), (-52, 5), (-50, 0), (-44, -3),
     (-35, -8), (-38, -15), (-41, -23), (-48, -28), (-53, -34), (-58, -39),
     (-62, -41), (-66, -47), (-69, -52), (-71, -54), (-73, -50), (-73, -44),
     (-72, -37), (-71, -30), (-70, -23), (-77, -12), (-81, -6), (-80, 0),
     (-78, 7)],
    # Africa
    [(-17, 15), (-17, 21), (-10, 31), (-5, 35), (10, 37), (11, 34),
     (20, 32), (30, 31), (32, 31), (35, 28), (37, 22), (39, 21), (43, 12),
     (51, 12), (51, 2), (48, -5), (40, -11), (36, -18), (32, -26),
     (28, -33), (20, -35), (17, -32), (14, -22), (12, -17), (13, -10),
     (9, -1), (9, 4), (-8, 5), (-13, 8), (-17, 15)],
    # Europe
    [(-10, 36), (-9, 43), (-2, 48), (-4, 50), (0, 51), (3, 53), (8, 57),
     (10, 59), (5, 60), (10, 62), (18, 69), (25, 71), (31, 70), (40, 68),
     (44, 68), (50, 69), (55, 68), (60, 69), (68, 73), (73, 72), (80, 73),
     (70, 72), (60, 70), (52, 68), (48, 66), (44, 64), (40, 62), (38, 60),
     (35, 58), (30, 60), (28, 62), (24, 60), (21, 59), (18, 56), (12, 55),
     (8, 54), (5, 53), (2, 51), (0, 49), (-2, 47), (-1, 44), (-2, 43),
     (-9, 37), (-10, 36)],
    # Asia (mainland)
    [(30, 62), (35, 65), (40, 66), (45, 68), (55, 68), (65, 69), (70, 72),
     (75, 73), (85, 74), (95, 76), (105, 77), (115, 73), (125, 72),
     (135, 72), (145, 72), (155, 70), (162, 68), (170, 67), (178, 65),
     (170, 60), (162, 60), (158, 53), (150, 59), (142, 59), (140, 53),
     (142, 50), (135, 43), (130, 42), (127, 40), (122, 38), (120, 35),
     (122, 31), (120, 28), (115, 23), (109, 20), (108, 15), (105, 10),
     (103, 8), (100, 7), (98, 10), (97, 16), (94, 17), (92, 21), (89, 22),
     (87, 22), (85, 20), (82, 17), (80, 15), (77, 8), (76, 10), (73, 16),
     (70, 20), (66, 25), (62, 25), (57, 26), (54, 27), (51, 28), (50, 30),
     (48, 30), (44, 29), (40, 31), (36, 36), (33, 36), (30, 36), (28, 41),
     (27, 42), (30, 46), (28, 45), (30, 50), (32, 55), (30, 60), (30, 62)],
    # SE Asia islands (rough: Sumatra, Borneo, Java, Sulawesi, New Guinea)
    [(95, 5), (100, 0), (104, -3), (106, -6), (110, -7), (114, -8),
     (118, -9), (120, -10), (124, -10), (127, -8), (130, -5), (131, -1),
     (135, -2), (138, -4), (141, -8), (138, -8), (132, -4), (128, 0),
     (124, 2), (120, 1), (117, 4), (113, 4), (109, 1), (104, 1), (100, 4),
     (97, 5), (95, 5)],
    # Japan
    [(130, 31), (132, 33), (135, 34), (137, 35), (139, 35), (140, 37),
     (141, 39), (141, 41), (143, 42), (145, 44), (143, 45), (141, 44),
     (140, 40), (139, 38), (136, 37), (133, 35), (131, 33), (130, 31)],
    # UK + Ireland
    [(-10, 52), (-6, 52), (-5, 53), (-3, 54), (-5, 56), (-3, 58), (-1, 57),
     (0, 53), (1, 51), (-3, 50), (-5, 50), (-8, 51), (-10, 52)],
    # Australia
    [(113, -22), (114, -30), (115, -35), (118, -35), (124, -33), (129, -32),
     (132, -32), (135, -35), (138, -35), (140, -38), (145, -38),
     (150, -37), (153, -32), (153, -27), (150, -23), (146, -19),
     (142, -11), (137, -12), (135, -15), (132, -12), (130, -13),
     (126, -14), (122, -17), (118, -20), (113, -22)],
    # New Zealand
    [(167, -45), (170, -43), (173, -41), (175, -38), (177, -38),
     (178, -37), (175, -40), (172, -43), (168, -46), (167, -45)],
    # Madagascar
    [(44, -16), (47, -15), (50, -16), (50, -20), (47, -24), (44, -25),
     (43, -21), (44, -16)],
]


def project(lon, lat, mx, my, mw, mh):
    """Equirectangular: lon -180..180 -> x, lat 80..-55 -> y."""
    x = mx + (lon + 180.0) / 360.0 * mw
    y = my + (80.0 - lat) / 135.0 * mh
    return x, y


def place_pins(stories, mx, my, mw, mh):
    """Force-relax pin positions so no two pin centres are closer than
    MIN_D apart; pins stay near their true lon/lat anchor. Returns dict
    num -> (x, y, ax, ay) in px, plus (min_dist, max_drift)."""
    MIN_D = 19.0
    pts = {}
    for s in stories:
        ax, ay = project(s[6], s[7], mx, my, mw, mh)
        pts[s[0]] = [ax, ay, ax, ay]
    for _ in range(400):
        moved = 0.0
        ids = sorted(pts)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = pts[ids[i]], pts[ids[j]]
                dx, dy = b[0] - a[0], b[1] - a[1]
                d = math.hypot(dx, dy)
                if d < MIN_D and d > 0.01:
                    push = (MIN_D - d) / 2.0
                    ux, uy = dx / d, dy / d
                    a[0] -= ux * push
                    a[1] -= uy * push
                    b[0] += ux * push
                    b[1] += uy * push
                    moved = max(moved, push)
                elif d <= 0.01:
                    a[0] -= 0.5
                    b[0] += 0.5
                    moved = 0.5
        for s in stories:
            p = pts[s[0]]
            dx, dy = p[2] - p[0], p[3] - p[1]
            d = math.hypot(dx, dy)
            if d > 34.0:  # clamp drift
                p[0] = p[2] - dx / d * 34.0
                p[1] = p[3] - dy / d * 34.0
            # gentle spring back to anchor
            p[0] += (p[2] - p[0]) * 0.02
            p[1] += (p[3] - p[1]) * 0.02
        # keep pins inside the map frame (9 px margin)
        for s in stories:
            p = pts[s[0]]
            p[0] = min(max(p[0], mx + 9), mx + mw - 9)
            p[1] = min(max(p[1], my + 9), my + mh - 9)
        if moved < 0.01:
            break
    ids = sorted(pts)
    min_d = 1e9
    max_drift = 0.0
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = pts[ids[i]], pts[ids[j]]
            min_d = min(min_d, math.hypot(a[0] - b[0], a[1] - b[1]))
    for s in stories:
        p = pts[s[0]]
        max_drift = max(max_drift, math.hypot(p[0] - p[2], p[1] - p[3]))
    return pts, min_d, max_drift

# ------------------------------------------------------- lead scenes ---

def _star(img, cx, cy, r, rgb):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    img.poly([(int(x), int(y)) for (x, y) in pts], rgb)


def scene_nz(img, x, y, w, h):
    """Wellington: the Beehive, Parliament House, flag, one empty seat."""
    img.vgrad(x, y, w, h, hx("#a8c8e0"), hx("#e9f1f6"))
    img.disc_aa(x + w - 42, y + 22, 15, hx("#f2d38a"))
    # distant hills
    img.poly([(x, y + h), (x, y + h - 26), (x + 90, y + h - 44),
              (x + 180, y + h - 30), (x + w, y + h - 40), (x + w, y + h)],
             hx("#7fae7a"))
    img.poly([(x, y + h), (x + 60, y + h - 18), (x + 200, y + h - 26),
              (x + w, y + h - 14), (x + w, y + h)], hx("#5d8f5a"))
    # Parliament House (left)
    bx, by, bw, bh = x + 14, y + h - 62, 92, 62
    img.rect(bx, by, bw, bh, hx("#e8e2d2"))
    img.poly([(bx - 4, by), (bx + bw // 2, by - 14), (bx + bw + 4, by)],
             hx("#c9bfa5"))
    for i in range(6):
        cx = bx + 8 + i * 15
        img.rect(cx, by + 8, 4, bh - 8, hx("#b5a988"))
    img.rect(bx, by + 8, bw, 3, hx("#b5a988"))
    # the Beehive (centre-right): stepped round tower
    hx0 = x + 128
    img.rect(hx0, y + 30, 86, h - 30, hx("#5f7280"))
    img.disc_aa(hx0 + 43, y + 30, 43, hx("#6d8090"))
    img.rect(hx0, y + 30, 86, 4, hx("#54646f"))
    for row in range(5):
        yy = y + 44 + row * 11
        img.rect(hx0 + 4, yy, 78, 2, hx("#8b9aa8"))
    img.rect(hx0 + 38, y + 14, 10, 18, hx("#54646f"))
    img.disc_aa(hx0 + 43, y + 14, 5, hx("#8b9aa8"))
    # flag pole + NZ flag
    img.rect(x + w - 26, y + 12, 3, 52, hx("#3a3a3a"))
    img.rect(x + w - 58, y + 12, 32, 20, hx("#1c2f6b"))
    img.rect(x + w - 58, y + 12, 32, 3, hx("#c8102e"))
    img.rect(x + w - 58, y + 29, 32, 3, hx("#c8102e"))
    for (sx, sy) in ((x + w - 50, y + 20), (x + w - 40, y + 16),
                     (x + w - 34, y + 24), (x + w - 44, y + 26)):
        _star(img, sx, sy, 3, hx("#ffffff"))
    # parliament seats arc: one seat empty (red ring, white centre)
    cy0 = y + h - 26
    for i in range(9):
        ang = math.pi * (0.15 + 0.7 * i / 8)
        sx = x + 252 + int(30 * math.cos(ang))
        sy = cy0 - int(22 * math.sin(ang))
        if i == 4:
            img.disc_ring(sx, sy, 6, hx("#c8102e"), hx("#ffffff"), th=2)
        else:
            img.disc_aa(sx, sy, 5, hx("#2e5fa3"))
    img.text(x + 252, y + h - 8, "-1 SEAT", "sans_b", 8, hx("#c8102e"),
             align="c")


def scene_eu(img, x, y, w, h):
    """Brussels: Berlaymont, circle of stars, 24 states in favour."""
    img.vgrad(x, y, w, h, hx("#bcd3ea"), hx("#eef3f8"))
    img.disc_aa(x + 40, y + 20, 13, hx("#f2d38a"))
    # Berlaymont: curved slab with glass bands
    img.poly([(x + 150, y + h - 8), (x + 150, y + 34), (x + 170, y + 22),
              (x + 300, y + 22), (x + 318, y + 34), (x + 318, y + h - 8)],
             hx("#7fa3c8"))
    img.poly([(x + 158, y + 40), (x + 310, y + 40), (x + 310, y + 46),
              (x + 158, y + 46)], hx("#dfe9f2"))
    for row in range(4):
        yy = y + 54 + row * 10
        img.rect(x + 156, yy, 156, 2, hx("#a9c4dc"))
    img.rect(x + 150, y + h - 8, 168, 8, hx("#5d7f9e"))
    # EU flag disc with 12 gold stars
    cx, cy = x + 62, y + 52
    img.disc_ring(cx, cy, 34, hx("#f2c200"), hx("#1c2f6b"), th=3)
    for i in range(12):
        ang = -math.pi / 2 + i * math.pi / 6
        _star(img, int(cx + 24 * math.cos(ang)), int(cy + 24 * math.sin(ang)),
              4, hx("#f2c200"))
    # 24 small bars = 24 member states backing the loan
    for i in range(24):
        tx = x + 14 + i * 13
        img.rect(tx, y + h - 20, 3, 8, hx("#1e6b34"))
    img.text(x + w - 10, y + h - 4, "24 OF 27", "sans_b", 9, hx("#1e6b34"),
             align="r")


def scene_au(img, x, y, w, h):
    """Sydney harbour at dusk: Opera House sails + sanction stamp."""
    img.vgrad(x, y, w, h, hx("#f7c489"), hx("#fbeed6"))
    img.disc_aa(x + w - 46, y + 24, 16, hx("#f2a541"))
    # harbour water
    img.rect(x, y + h - 26, w, 26, hx("#3f7fae"))
    for i in range(5):
        img.line(x + 8 + i * 60, y + h - 18, x + 34 + i * 60, y + h - 18,
                 hx("#bcd8ea"), th=2)
    # Opera House sails (white shells)
    base = y + h - 26
    img.poly([(x + 20, base), (x + 20, base - 46), (x + 52, base - 66),
              (x + 66, base - 30), (x + 66, base)], hx("#f4f1e8"))
    img.poly([(x + 52, base), (x + 62, base - 58), (x + 96, base - 76),
              (x + 108, base - 34), (x + 108, base)], hx("#ffffff"))
    img.poly([(x + 96, base), (x + 104, base - 44), (x + 132, base - 56),
              (x + 140, base - 26), (x + 140, base)], hx("#f4f1e8"))
    img.rect(x + 14, base - 4, 132, 4, hx("#c9bfa5"))
    # scales of justice, small, on the podium
    sx = x + 168
    img.vline(sx, base - 34, 30, hx("#3a3a3a"), th=2)
    img.hline(sx - 14, base - 34, 28, hx("#3a3a3a"), th=2)
    img.poly([(sx - 20, base - 20), (sx - 8, base - 20), (sx - 14, base - 8)],
             hx("#8a7f5c"))
    img.poly([(sx + 8, base - 20), (sx + 20, base - 20), (sx + 14, base - 8)],
             hx("#8a7f5c"))
    img.rect(sx - 10, base - 4, 20, 4, hx("#3a3a3a"))
    # sanction document + red stamp
    dx, dy = x + 216, y + 14
    img.rect(dx, dy, 96, 62, hx("#ffffff"))
    img.outline_rrect(dx, dy, 96, 62, 2, hx("#9a9a9a"), th=1)
    img.poly([(dx + 96, dy), (dx + 84, dy), (dx + 96, dy + 12)],
             hx("#d8d2bd"))
    for i in range(3):
        img.rect(dx + 10, dy + 10 + i * 8, 56 - i * 12, 3, hx("#b9b9b9"))
    img.rect(dx + 8, dy + 38, 80, 18, hx("#ffffff"))
    img.outline_rrect(dx + 8, dy + 38, 80, 18, 2, hx("#c8102e"), th=2)
    img.text(dx + 48, dy + 52, "SANCTIONED", "sans_b", 9, hx("#c8102e"),
             align="c")

# ---------------------------------------------------------------- layout ---

PAPER = "#f7f2e4"
INK = "#1c1c26"
MUTED = "#5a5a66"
RULE = "#1c1c26"
ACCENT = "#8b1a1a"
NAVY = "#1c2f6b"
OCEAN = "#dfe9ee"
LAND = "#cfc8a8"

TIMELINE = ("00:30 BIGBANG unfit \u00b7 00:39 Trump backs Huang \u00b7 00:41 "
            "White Blast No.1 \u00b7 00:45 Subs disclosed \u00b7 00:52 Quake "
            "off Solomons \u00b7 01:15 Ebola toll updated \u00b7 01:24 Train in "
            "Ulaanbaatar \u00b7 01:35 NZ results \u00b7 01:58 Sunrise $85m \u00b7 "
            "02:00 Huawei chip \u00b7 02:44 Boat repatriated \u00b7 03:02 "
            "School strike \u00b7 03:13 Arab condemnation \u00b7 03:32 "
            "Aus\u2013Fiji pact \u00b7 03:40 Parliament session")

FOOTER_LINES = [
    ("HOW SURE \u2014 ", None,
     "OFFICIAL: confirmed by an official source \u00b7 REPORTED: named "
     "outlet, 27 Nov \u00b7 CLAIM: as reported, flagged \u2014 see FLAGGED "
     "STORIES below"),
    ("DATE CHECK \u2014 NOT 27 NOV:  ", None,
     "Lula re-elected, 25 Oct \u00b7 Mars garnet paper, 16 Jun \u00b7 "
     "\u201cIngredients for life\u201d, 12\u201315 Oct \u00b7 Nigeria Ebola, "
     "20 Oct"),
    ("", None,
     "Measles-free loss, 17 Nov \u00b7 Congo cobalt halt, 23 Nov \u00b7 "
     "Senegal AFCON ruling, 24 Nov \u00b7 RSF Blue Nile attack, 25 Nov \u00b7 "
     "Cairo highway fire, 25 Nov"),
    ("", None,
     "W. Java mine flood, 26 Nov \u00b7 Sinner out of Aus Open, 26 Nov \u00b7 "
     "Qantas near-miss, 25 Nov \u00b7 US East Coast storm, 26 Nov \u00b7 "
     "2 Italians killed in Kuwait, 26 Nov"),
    ("FLAGGED STORIES \u2014 ", None,
     "reported 27 Nov, but read with care: #4 Araghchi quote, time "
     "unpinned \u00b7 #24 result out 27 Nov, vote 26 Nov \u00b7 #31 / #35 "
     "Thu night US time \u00b7 #32 attack Wed 25 Nov \u00b7 #33 "
     "live-blog, hour unclear"),
    ("", None,
     "#37 Ebola death toll updated 27 Nov (12,000 cases already reported "
     "26 Nov) \u00b7 #38 disclosure 27 Nov, accidents in Apr / Sep \u2014 "
     "not new accidents"),
]


def truncate(img, s, font, size, maxw):
    if img.text_w(s, font, size) <= maxw:
        return s
    while s and img.text_w(s + "\u2026", font, size) > maxw:
        s = s[:-1]
    return s + "\u2026"


def draw_lead_card(img, x, y, w, h, lead, scene):
    img.rect(x, y, w, h, hx("#ffffff"))
    img.outline_rrect(x, y, w, h, 2, hx("#8a8a92"), th=1)
    scene(img, x + 1, y + 1, w - 2, 104)
    img.hline(x + 1, y + 105, w - 2, hx("#c9c2ae"), th=1)
    ty = y + 124
    img.text(x + 12, ty, lead["kicker"], "sans_b", 10, hx("#8b1a1a"))
    lines = wrap_text(img, lead["head"], "serif_b", 19, w - 24)
    ly = ty + 21
    for ln in lines[:2]:
        img.text(x + 12, ly, ln, "serif_b", 19, hx(INK))
        ly += 23
    by = ly + 4
    blines = wrap_text(img, lead["body"], "sans", 12, w - 24)
    for ln in blines[:4]:
        img.text(x + 12, by, ln, "sans", 12, hx("#2a2a34"))
        by += 15
    sy = y + h - 8
    img.hline(x + 12, sy - 14, w - 24, hx("#d8d2bd"), th=1)
    bw = int(get_font("sans_b").text_width(lead["badge"], 8)) + 10
    bx = x + w - 12 - bw
    src = truncate(img, lead["source"] + " \u00b7 " + lead["utc"], "sans_b",
                   11, bx - (x + 12) - 8)
    # source in bold, utc part in regular: split on the last separator
    img.text(x + 12, sy, src, "sans_b", 11, hx(INK))
    draw_badge(img, bx, sy - 12, lead["badge"],
               BADGE_COLORS[lead["badge"]], size=8)


def draw_map(img, x, y, w, h, pins):
    img.rect(x, y, w, h, hx(OCEAN))
    img.outline_rrect(x, y, w, h, 2, hx("#5a5a66"), th=1)
    # graticule
    for lon in range(-150, 181, 30):
        gx, _ = project(lon, 80, x, y, w, h)
        img.vline(int(gx), y, h, hx("#c3d2d8"), th=1)
    for lat in (60, 30, 0, -30):
        _, gy = project(0, lat, x, y, w, h)
        img.hline(x, int(gy), w, hx("#c3d2d8"), th=1)
    for cont in CONTINENTS:
        pts = [project(lon, lat, x, y, w, h) for (lon, lat) in cont]
        img.poly([(int(px), int(py)) for (px, py) in pts], hx(LAND))
    # pins
    for s in STORIES:
        num = s[0]
        px, py, ax, ay = pins[num]
        if math.hypot(px - ax, py - ay) > 6:
            img.line(int(ax), int(ay), int(px), int(py), hx("#5a5a66"),
                     th=1)
            img.disc_aa(int(ax), int(ay), 2, hx("#5a5a66"))
        col = hx(REGION_COLORS[s[5]])
        img.disc_aa(int(px), int(py), 8, hx("#ffffff"))
        img.disc_aa(int(px), int(py), 7, col)
        label = str(num)
        tw = img.text_w(label, "sans_b", 9)
        img.text(int(px) - int(tw / 2), int(py) + 3, label, "sans_b", 9,
                 hx("#ffffff"))


def draw_list(img, y0):
    rest = [s for s in STORIES if s[0] > 3]
    cols = [rest[0:12], rest[12:24], rest[24:35]]
    xs = [8, 348, 688]
    for ci, col in enumerate(cols):
        cx = xs[ci]
        ry = y0
        for s in col:
            num, head, src, badge, utc, region, _lo, _la, warn = s
            # number chip
            img.rrect(cx, ry, 20, 14, 3, hx(REGION_COLORS[region]))
            nw = img.text_w(str(num), "sans_b", 10)
            img.text(cx + (20 - nw) // 2, ry + 11, str(num), "sans_b", 10,
                     hx("#ffffff"))
            hx0 = cx + 25
            # badge at the right end of the sub line, so the headline
            # gets the full column width (Checker: 35/35 headlines
            # truncated when the badge sat on the headline line).
            bw = int(get_font("sans_b").text_width(badge, 8)) + 10
            bx = cx + 328 - 4 - bw
            draw_badge(img, bx, ry + 9, badge,
                       BADGE_COLORS[badge], size=8)
            if warn:
                warn_mark(img, bx - 10, ry + 15, r=6)
            hl = truncate(img, head, "sans_b", 12, 328 - 25 - 4)
            img.text(hx0, ry + 12, hl, "sans_b", 12, hx(INK))
            sub = src + " \u00b7 " + utc
            sub = truncate(img, sub, "sans", 9,
                           328 - 25 - bw - 10 - (18 if warn else 0))
            img.text(hx0, ry + 21, sub, "sans", 9, hx(MUTED))
            ry += 21


def compose():
    img = Img(W, H, PAPER)
    # top band
    img.rect(0, 0, W, 6, hx(NAVY))
    # masthead
    img.text(W // 2, 60, "THE WORLD IN ONE DAY", "serif_b", 50, hx(INK),
             align="c")
    img.text(W // 2, 90, "FRIDAY, 27 NOVEMBER 2026", "sans_b", 20,
             hx(ACCENT), align="c")
    img.hline(8, 100, W - 16, hx(RULE), th=2)
    # lead cards
    scenes = [scene_nz, scene_eu, scene_au]
    for i, lead in enumerate(LEADS):
        draw_lead_card(img, 8 + i * 340, 106, 328, 264, lead, scenes[i])
    # map title + region key
    img.text(8, 384, "WHERE IT HAPPENED \u2014 38 STORIES, NUMBERED",
             "sans_b", 12, hx(INK))
    kx = W - 8
    for region in ["Global", "Africa", "LatAm", "Middle East", "N. America",
                   "Oceania", "Europe", "Asia"]:
        label = region.upper()
        tw = img.text_w(label, "sans_b", 9)
        kx -= int(tw) + 16
        img.disc_aa(kx + 4, 380, 4, hx(REGION_COLORS[region]))
        img.text(kx + 12, 384, label, "sans_b", 9, hx(MUTED))
        kx -= 4
    pins, min_d, max_drift = place_pins(STORIES, 8, 390, 1008, 178)
    draw_map(img, 8, 390, 1008, 178, pins)
    # stats band
    img.rect(8, 574, 1008, 24, hx(NAVY))
    img.text(20, 591, "38 STORIES  \u00b7  8 REGIONS  \u00b7  30 VERIFIED ON "
             "27 NOV  \u00b7  8 FLAGGED \u2014 SEE NOTES BELOW", "sans_b", 12,
             hx("#ffffff"))
    img.text(W - 20, 591, "ALL TIMES UTC", "sans_b", 11, hx("#bcd3ea"),
             align="r")
    # story list
    img.text(W // 2, 616, "THE REST OF THE DAY \u2014 35 MORE STORIES",
             "sans_b", 13, hx(INK), align="c")
    img.hline(8, 622, W - 16, hx(RULE), th=1)
    draw_list(img, 628)
    # timeline
    img.text(8, 890, "TIMELINE (UTC)", "sans_b", 10, hx(ACCENT))
    tlines = wrap_text(img, TIMELINE, "sans", 10, W - 16)
    ty = 903
    for ln in tlines[:2]:
        img.text(8, ty, ln, "sans", 10, hx("#2a2a34"))
        ty += 13
    # footer
    img.hline(8, 922, W - 16, hx(RULE), th=1)
    fy = 934
    for (lead, _none, body) in FOOTER_LINES:
        full = lead + body
        flines = wrap_text(img, full, "sans", 10, W - 16)
        for li, ln in enumerate(flines[:2]):
            if li == 0 and lead:
                lw = img.text_w(lead, "sans_b", 10)
                img.text(8, fy, lead, "sans_b", 10, hx(INK))
                img.text(8 + lw, fy, ln[len(lead):], "sans", 10,
                         hx("#2a2a34"))
            else:
                img.text(8, fy, ln, "sans", 10, hx("#2a2a34"))
            fy += 13
    return img, min_d, max_drift


def check_glyphs():
    """Report any character in the poster text missing from DejaVu."""
    texts = [TIMELINE]
    for s in STORIES:
        texts += [s[1], s[2], s[3], s[4]]
    for ld in LEADS:
        texts += [ld["kicker"], ld["head"], ld["body"], ld["source"]]
    for (_l, _n, b) in FOOTER_LINES:
        texts.append(b)
    texts.append("THE WORLD IN ONE DAYFRIDAY, 27 NOVEMBER 2026")
    missing = set()
    for name in ("serif_b", "sans", "sans_b"):
        f = get_font(name)
        for t in texts:
            for ch in t:
                if f.ttf.glyph_index(ch) == 0 and ch != " ":
                    missing.add((name, ch, hex(ord(ch))))
    if missing:
        print("MISSING GLYPHS:", sorted(missing), file=sys.stderr)
    return missing


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    missing = check_glyphs()
    img, min_d, max_drift = compose()
    path = os.path.join(outdir, "entry.png")
    import hashlib
    import time
    t0 = time.time()
    size = write_png(img, path)
    dt = time.time() - t0
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    print("poster: %s" % path)
    print("sha256: %s" % digest)
    print("bytes: %d (limit 1048576)" % size)
    print("render: %.1fs" % dt)
    print("stories: %d (leads %d + list %d)" %
          (len(STORIES), len(LEADS), len(STORIES) - len(LEADS)))
    print("pins: min centre distance %.1f px, max drift %.1f px"
          % (min_d, max_drift))
    print("missing glyphs: %d" % len(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
