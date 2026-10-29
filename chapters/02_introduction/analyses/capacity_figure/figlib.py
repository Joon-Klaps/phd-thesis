"""Drawing kit for the Introduction's capacity figure (J-INTEG-01).

Everything is drawn in millimetres on a 120 mm wide canvas (the thesis text width), so a figure
included at \\textwidth prints at the size drawn here: a 2.3 mm label prints at 6.5 pt.

Four parts, in the order a generator uses them:
  1. palette and type sizes; the colours are those of the two Introduction maps made in
     making-images.ipynb (Lassa fever distribution, lineage spread), so the figure reads as one set
  2. text measurement and wrapping (Helvetica advance widths)
  3. Icon: imports an SVG from icons/, inlines its CSS, prefixes its ids and recolours it into the
     palette, so icons from different artists read as one family
  4. glyphs drawn here (tube, record, database, MinION, laptop, cluster, reads, genome, tree, pin,
     badge, arrows) and the West Africa map from Natural Earth

A generator builds a Figure, adds layers of SVG strings, and calls Figure.save(), which writes the
SVG and renders a PDF and a PNG preview with Inkscape.
"""
import colorsys
import re
import subprocess
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
ICONS = HERE / "icons"
REPO = HERE.parents[3]
INKSCAPE = "/Applications/Inkscape.app/Contents/MacOS/inkscape"

# ---------------------------------------------------------------- 1. palette and type
# From making-images.ipynb, cells 3 and 5 (lassa-fever-distribution-west-africa, lassa-spread-lineages).
INK = "#333333"         # the maps' label colour: text and dark strokes
CHAR = "#555555"        # secondary text, glyph outlines
TERRA = "#D25431"       # 'endemic region': the accent (chapter markers, pins, tips, blood)
GOLD = "#E7B152"        # 'countries reporting outbreaks': Nigeria and Guinea here
SAND = "#F0CA83"        # 'evidence of Lassa fever infections'
SAND_PALE = "#F5D5A0"   # the Lassa-zone countries of the lineage map
TEAL = "#008080"        # the lineage ellipses: the second accent (genomes, surveillance)
TEAL_LIGHT = "#BFDFDF"  # teal at 25 % on white, as the ellipses print
TEAL_DEEP = "#006666"
LAND = "#D5D5D5"        # countries outside the Lassa zone
SEA = "#C4D6E5"
LILAC_DEEP = "#7E73A6"   # the secondary family, pastel violet (the complement of the map's gold):
LILAC = "#B4AAD3"        #   it takes the roles grey used to play (people, tips, segments, reads,
LILAC_PALE = "#D9D3EA"   #   variant ticks, clothing); text, outlines and devices stay neutral
SEA_PALE = "#D6E3EE"     # the sea thinned with white: the surveillance bar
SEA_MIST = "#EBF1F7"     # thinner again: the questions panel
GREY = "#9A9A9A"        # muted marks: the pipeline's pin, dashed borders
FAINT = "#D5D5D5"       # hairlines and card borders
PAPER = "#FBF4E6"       # band fills: the pale sand thinned with white
WHITE = "#FFFFFF"
SKIN = "#8A5B3C"
SKIN_SHADE = "#734A30"
# The one accent for what the thesis adds: chapter markers, counts and arrows. Places (pins, site
# dots) stay terracotta, the endemic red of the maps. "#4A90D9", the maps' ocean label, also works.
ACCENT = TEAL

# Countries shaded as the Lassa zone in both maps (HIGH + MEDIUM in making-images.ipynb), by ADM0_A3
LASSA_ZONE = ["NGA", "GIN", "SLE", "LBR", "BEN", "MLI", "GHA", "TGO", "BFA", "CIV"]

FONT = "Helvetica, Arial, sans-serif"
FS_SMALL = 2.3   # 6.5 pt, the floor
FS = 2.45        # 6.9 pt, body
FS_TITLE = 2.65  # 7.5 pt, block titles
FS_HEAD = 2.9    # 8.2 pt, panel titles
FS_LETTER = 3.8  # 10.8 pt, panel letters

THIN = " "  # SI thousands separator, as the thesis uses \, in prose
NDASH = "–"


def f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- 2. text measurement
# Helvetica / Helvetica-Bold advance widths (AFM units per 1000), copied from gen_capacity_svg.py.
_REG = {
    " ": 278, "!": 278, '"': 355, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "+": 584,
    ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "?": 556, "=": 584, "·": 278,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722, "I": 278,
    "J": 500, "K": 667, "L": 556, "M": 833, "N": 722, "O": 778, "P": 667, "Q": 778, "R": 722,
    "S": 667, "T": 611, "U": 722, "V": 667, "W": 944, "X": 667, "Y": 667, "Z": 611,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556, "h": 556, "i": 222,
    "j": 222, "k": 500, "l": 222, "m": 833, "n": 556, "o": 556, "p": 556, "q": 556, "r": 333,
    "s": 500, "t": 278, "u": 556, "v": 500, "w": 722, "x": 500, "y": 500, "z": 500,
    "–": 556, "’": 191, " ": 200, "è": 556, "é": 556, "ê": 556, "É": 667,
}
_BOLD = dict(_REG)
_BOLD.update({
    "'": 238, ":": 333, ";": 333,
    "A": 722, "B": 722, "J": 556, "K": 722, "L": 611,
    "b": 611, "c": 556, "d": 611, "f": 333, "g": 611, "h": 611, "i": 278, "j": 278, "k": 556,
    "l": 278, "m": 889, "n": 611, "o": 611, "p": 611, "q": 611, "r": 389, "s": 556, "t": 333,
    "u": 611, "v": 556, "w": 778, "x": 556, "y": 556, "’": 238,
})
for _d in (_REG, _BOLD):
    for _c in "0123456789":
        _d[_c] = 556

WARNINGS = []


def tw(s, size, bold=False):
    """Width of a string in mm at the given font size."""
    table = _BOLD if bold else _REG
    return sum(table.get(ch, 556) for ch in s) / 1000.0 * size


def wrap(s, size, limit, bold=False):
    """Greedy wrap to a width in mm."""
    rows, cur = [], ""
    for word in s.split():
        trial = word if not cur else cur + " " + word
        if tw(trial, size, bold) <= limit or not cur:
            cur = trial
        else:
            rows.append(cur)
            cur = word
    if cur:
        rows.append(cur)
    return rows


def text(x, y, s, size=FS, bold=False, anchor="start", fill=INK, limit=None, where="", italic=False, halo=None):
    """One line of live text; warns when it is wider than `limit` mm."""
    if limit is not None and tw(s, size, bold) > limit + 0.01:
        WARNINGS.append(f"{where}: {tw(s, size, bold):.1f} mm > {limit:.1f} mm -- {s!r}")
    style = ' font-style="italic"' if italic else ""
    attrs = (f'x="{f(x)}" y="{f(y)}" font-family="{FONT}" font-size="{f(size)}" '
             f'font-weight="{"bold" if bold else "normal"}" text-anchor="{anchor}"{style}')
    if halo:
        # the halo is its own text under the ink: with paint-order="stroke" Inkscape's PDF export strokes
        # glyph by glyph, so each letter's halo covered the end of the letter before it (Joon 2026-10-28)
        return (f'<g><text {attrs} fill="{halo}" stroke="{halo}" stroke-width="0.7" stroke-linejoin="round">{s}</text>'
                f'<text {attrs} fill="{fill}">{s}</text></g>')
    return f'<text {attrs} fill="{fill}">{s}</text>'


def block(x, y, s, size=FS, limit=30.0, bold=False, anchor="start", fill=CHAR, lead=1.2):
    """Wrapped text; returns (svg, height in mm)."""
    rows = wrap(s, size, limit, bold)
    dy = size * lead
    tsp = "".join(f'<tspan x="{f(x)}" dy="{f(0 if i == 0 else dy)}">{r}</tspan>' for i, r in enumerate(rows))
    svg = (f'<text x="{f(x)}" y="{f(y)}" font-family="{FONT}" font-size="{f(size)}" '
           f'font-weight="{"bold" if bold else "normal"}" text-anchor="{anchor}" fill="{fill}">{tsp}</text>')
    return svg, dy * (len(rows) - 1) + size


# ---------------------------------------------------------------- 3. imported icons
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
_NAMED = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "gray": "#808080", "grey": "#808080",
          "blue": "#0000ff", "green": "#008000", "yellow": "#ffff00", "orange": "#ffa500", "silver": "#c0c0c0"}
_COLOR_PROPS = ("fill", "stroke", "stop-color", "flood-color", "lighting-color", "color")


def _rgb(c):
    c = c.strip().lower()
    c = _NAMED.get(c, c)
    m = re.fullmatch(r"#([0-9a-f]{3})", c)
    if m:
        return tuple(int(ch * 2, 16) for ch in m.group(1))
    m = re.fullmatch(r"#([0-9a-f]{6})", c)
    if m:
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", c)
    if m:
        return tuple(int(v) for v in m.groups())
    return None


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in rgb)


def lightness(rgb):
    """CIE L* (0 black to 100 white) of an sRGB colour."""
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    y = 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
    return 116 * (y ** (1 / 3)) - 16 if y > 0.008856 else 903.3 * y


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


# A ramp maps the lightness of a source colour onto palette tones, so every icon becomes a
# duotone in the thesis colours whatever its original palette.
RAMP_NEUTRAL = [(0, INK), (30, CHAR), (55, GREY), (74, LAND), (88, "#ECECEC"), (96, "#F7F7F7"), (100, WHITE)]
RAMP_TEAL = [(0, INK), (30, TEAL_DEEP), (50, TEAL), (78, TEAL_LIGHT), (93, "#EEF7F7"), (100, WHITE)]
RAMP_BROWN = [(0, INK), (30, "#6B4A2E"), (50, "#A87B4F"), (72, SAND), (90, SAND_PALE), (100, WHITE)]


def _ramp(L, ramp):
    for (l0, c0), (l1, c1) in zip(ramp, ramp[1:]):
        if L <= l1:
            return mix(c0, c1, 0 if l1 == l0 else (L - l0) / (l1 - l0))
    return ramp[-1][1]


class Icon:
    """An SVG icon from icons/, recoloured into the palette.

    ramp      lightness ramp for every colour not listed in `overrides`
    overrides {source hex: palette hex} for colours that carry meaning (skin, hair, blood, scrubs)
    hue_rules [(predicate(h, s, L), palette hex)] for families of colours, checked before the ramp
    """

    def __init__(self, name, ramp=RAMP_NEUTRAL, overrides=None, hue_rules=None, viewbox=None):
        self.name = name
        self.ramp = ramp
        self.over = {k.lower(): v for k, v in (overrides or {}).items()}
        self.hue_rules = hue_rules or []
        self.prefix = re.sub(r"\W", "_", name) + "_"
        self.seen = set()
        root = etree.parse(str(ICONS / f"{name}.svg"), etree.XMLParser(remove_comments=True, huge_tree=True)).getroot()
        self.vb = list(viewbox) if viewbox else self._viewbox(root)  # viewbox: crop to the visible drawing
        self._clean(root)
        self.body = "".join(self._serialise(ch) for ch in root)

    # -- parsing
    @staticmethod
    def _viewbox(root):
        vb = root.get("viewBox")
        if vb:
            return [float(v) for v in re.split(r"[\s,]+", vb.strip())]
        num = lambda s: float(re.match(r"[\d.]+", s).group(0))
        return [0, 0, num(root.get("width")), num(root.get("height"))]

    def recolour(self, value):
        v = value.strip()
        if v.startswith("url(") or v.lower() in ("none", "currentcolor", "inherit", "transparent", ""):
            return v
        rgb = _rgb(v)
        if rgb is None:
            return v
        key = _hex(rgb).lower()
        self.seen.add(key)
        if key in self.over:
            return self.over[key]
        h, l_, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
        L = lightness(rgb)
        for pred, col in self.hue_rules:
            if pred(h * 360, s, L):
                return col
        return _ramp(L, self.ramp)

    def _style(self, style):
        out = []
        for decl in style.split(";"):
            if ":" not in decl:
                continue
            k, v = (p.strip() for p in decl.split(":", 1))
            if k in _COLOR_PROPS:
                v = self.recolour(v)
            v = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{self.prefix}{m.group(1)})", v)
            out.append(f"{k}:{v}")
        return ";".join(out)

    def _clean(self, root):
        # 1. CSS classes to inline styles (Illustrator files share names like .st0 across files)
        css = {}
        for st in root.iter(f"{{{SVG_NS}}}style"):
            body = re.sub(r"/\*.*?\*/", "", st.text or "", flags=re.S)
            for sel, decls in re.findall(r"([^{}]+)\{([^}]*)\}", body):
                for s in sel.split(","):
                    s = s.strip()
                    if s.startswith("."):
                        css[s[1:]] = css.get(s[1:], "") + ";" + decls
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            cls = el.get("class")
            if cls:
                inline = ";".join(css.get(c, "") for c in cls.split())
                el.set("style", inline + ";" + (el.get("style") or ""))
                del el.attrib["class"]
        # 2. drop what is not drawing: foreign namespaces, metadata, styles, Illustrator switches
        for el in list(root.iter()):
            if not isinstance(el.tag, str):
                continue
            q = etree.QName(el)
            parent = el.getparent()
            if parent is None:
                continue
            if q.namespace != SVG_NS or q.localname in ("metadata", "title", "desc", "style", "foreignObject"):
                parent.remove(el)
        for sw in list(root.iter(f"{{{SVG_NS}}}switch")):
            parent, i = sw.getparent(), sw.getparent().index(sw)
            for j, ch in enumerate(list(sw)):
                parent.insert(i + j, ch)
            parent.remove(sw)
        # 3. prefix ids, recolour attributes and styles
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            for k in list(el.attrib):
                q = etree.QName(k)
                v = el.attrib[k]
                if q.namespace == XLINK_NS and q.localname == "href":
                    if v.startswith("#"):
                        el.attrib[k] = "#" + self.prefix + v[1:]
                    continue
                if q.namespace is not None:
                    del el.attrib[k]
                    continue
                if k == "id":
                    el.attrib[k] = self.prefix + v
                elif k == "style":
                    el.attrib[k] = self._style(v)
                elif k in _COLOR_PROPS:
                    el.attrib[k] = self.recolour(v)
                elif k == "href" and v.startswith("#"):
                    el.attrib[k] = "#" + self.prefix + v[1:]
                if "url(#" in el.attrib.get(k, "") and k != "style":
                    el.attrib[k] = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{self.prefix}{m.group(1)})", el.attrib[k])
            el.tag = etree.QName(el).localname

    def _serialise(self, el):
        if not isinstance(el.tag, str):
            return ""
        s = etree.tostring(el, encoding="unicode")
        s = re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", s)
        s = re.sub(r"\b\w+:href=", "xlink:href=", s)
        return s

    def place(self, x, y, w=None, h=None, label=None, flip=False, stretch=1.0):
        """Fit the icon into the box (x, y, w, h), centred; give w, h or both. `stretch` widens
        the icon by that factor after fitting (1.3 = 30 % wider)."""
        vx, vy, vw, vh = self.vb
        if w is None:
            s = h / vh
        elif h is None:
            s = w / vw
        else:
            s = min(w / vw, h / vh)
        if w is not None:
            s = min(s, w / (vw * stretch))
        sx = s * stretch
        bw = w if w is not None else vw * sx
        bh = h if h is not None else vh * s
        ox = x + (bw - vw * sx) / 2 - vx * sx
        oy = y + (bh - vh * s) / 2 - vy * s
        if flip:
            tr = f"translate({f(ox + vw * sx + 2 * vx * sx)},{f(oy)}) scale({-sx:.5f},{s:.5f})"
        else:
            tr = f"translate({f(ox)},{f(oy)}) scale({sx:.5f},{s:.5f})"
        lab = f' inkscape:label="{label or self.name}"'
        return f'<g transform="{tr}" fill="{INK}"{lab}>{self.body}</g>'


# ---------------------------------------------------------------- 4. glyphs drawn here
def box(x, y, w, h, fill=WHITE, stroke=None, sw=0.3, rx=1.6, dash=None):
    st = f' stroke="{stroke}" stroke-width="{f(sw)}"' if stroke else ""
    if dash:
        st += f' stroke-dasharray="{dash}"'
    return f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" rx="{f(rx)}" fill="{fill}"{st}/>'


def line(x1, y1, x2, y2, color=FAINT, w=0.3, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{color}" stroke-width="{f(w)}"{d}/>'


def arrow(d, w=0.45, color=INK, marker="arrow", dash=None):
    ds = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{f(w)}" marker-end="url(#{marker})"{ds}/>'


def fat_arrow(cx, y0, y1, w=5.0, color=FAINT):
    """A broad block arrow pointing down, for the step between panels."""
    head = min(3.2, (y1 - y0) * 0.55)
    return (f'<path d="M{f(cx - w / 4)},{f(y0)} H{f(cx + w / 4)} V{f(y1 - head)} H{f(cx + w / 2)} '
            f'L{f(cx)},{f(y1)} L{f(cx - w / 2)},{f(y1 - head)} H{f(cx - w / 4)} Z" fill="{color}"/>')


def tube(cx, cy, h=6.6, w=2.3, fill=TERRA, level=0.55):
    """A specimen tube: dark cap, glass body, filled from the bottom to `level`."""
    top = cy - h / 2
    r = w / 2
    bot = cy + h / 2
    body = (f'M{f(cx - r)},{f(top + 1.0)} V{f(bot - r)} a{f(r)},{f(r)} 0 0 0 {f(w)},0 V{f(top + 1.0)} Z')
    fill_top = bot - (h - 1.0) * level
    liquid = (f'M{f(cx - r)},{f(fill_top)} V{f(bot - r)} a{f(r)},{f(r)} 0 0 0 {f(w)},0 V{f(fill_top)} Z')
    return (f'<path d="{body}" fill="{WHITE}"/>'
            f'<path d="{liquid}" fill="{fill}"/>'
            f'<path d="{body}" fill="none" stroke="{CHAR}" stroke-width="0.22"/>'
            f'<rect x="{f(cx - r - 0.3)}" y="{f(top)}" width="{f(w + 0.6)}" height="1.4" rx="0.35" fill="{CHAR}"/>')


def record(cx, cy, w=5.2, h=6.4, lines_=4):
    """A clinical record: a page with ruled lines and a folded corner."""
    x, y, c = cx - w / 2, cy - h / 2, min(1.5, w * 0.28)
    p = (f'<path d="M{f(x)},{f(y)} H{f(x + w - c)} L{f(x + w)},{f(y + c)} V{f(y + h)} H{f(x)} Z" '
         f'fill="{WHITE}" stroke="{CHAR}" stroke-width="0.25"/>')
    p += (f'<path d="M{f(x + w - c)},{f(y)} V{f(y + c)} H{f(x + w)}" fill="none" stroke="{CHAR}" stroke-width="0.25"/>')
    step = (h - 2.6) / max(1, lines_ - 1) if lines_ > 1 else 0
    for k in range(lines_):
        yy = y + 2.0 + k * step
        x2 = x + w - 0.9 - (1.2 if k == lines_ - 1 else 0)
        p += line(x + 0.9, yy, x2, yy, FAINT, 0.35)
    return p


def records_stack(cx, cy, w=5.0, h=6.2, n=3, dx=0.9, dy=0.8):
    """Several records fanned, for 'many files'."""
    return "".join(record(cx + (k - (n - 1) / 2) * dx, cy - (k - (n - 1) / 2) * dy, w, h, 4 if k == n - 1 else 0)
                   for k in range(n))


def database(cx, cy, w=7.0, h=8.0, fill=WHITE, stroke=INK, bands=3):
    """A database cylinder; each band is one table of the relational schema."""
    rx, ry = w / 2, w * 0.17
    top, bot = cy - h / 2 + ry, cy + h / 2 - ry
    p = (f'<path d="M{f(cx - rx)},{f(top)} V{f(bot)} A{f(rx)},{f(ry)} 0 0 0 {f(cx + rx)},{f(bot)} V{f(top)}" '
         f'fill="{fill}" stroke="{stroke}" stroke-width="0.3"/>')
    for k in range(1, bands):
        yy = top + (bot - top) * k / bands
        p += (f'<path d="M{f(cx - rx)},{f(yy)} A{f(rx)},{f(ry)} 0 0 0 {f(cx + rx)},{f(yy)}" fill="none" '
              f'stroke="{stroke}" stroke-width="0.3"/>')
    p += (f'<ellipse cx="{f(cx)}" cy="{f(top)}" rx="{f(rx)}" ry="{f(ry)}" fill="{mix(fill, WHITE, 0.45)}" '
          f'stroke="{stroke}" stroke-width="0.3"/>')
    return p


def minion(cx, cy, w=9.0):
    """An Oxford Nanopore MinION: pale body, hinged dark lid, flow-cell window, USB lead."""
    h = w * 0.36
    x, y = cx - w / 2, cy - h / 2
    p = box(x, y, w, h, fill="#EDEDED", stroke=CHAR, sw=0.25, rx=h * 0.3)
    p += box(x + w * 0.08, y + h * 0.18, w * 0.62, h * 0.64, fill=CHAR, rx=h * 0.15)
    p += box(x + w * 0.2, y + h * 0.34, w * 0.36, h * 0.32, fill="#DDDDDD", rx=0.2)
    for k in range(5):
        p += f'<circle cx="{f(x + w * 0.25 + k * w * 0.065)}" cy="{f(cy)}" r="{f(h * 0.05)}" fill="{CHAR}"/>'
    p += box(x + w * 0.78, y + h * 0.35, w * 0.1, h * 0.3, fill=FAINT, rx=0.15)
    return p


def laptop(cx, cy, w=9.0, screen=None):
    """A laptop seen from the front; `screen` is SVG drawn inside the screen box (0..1 coords scaled)."""
    sh = w * 0.58
    x, y = cx - w * 0.42, cy - sh / 2 - w * 0.05
    p = box(x, y, w * 0.84, sh, fill=CHAR, rx=0.6)
    p += box(x + 0.5, y + 0.5, w * 0.84 - 1.0, sh - 1.1, fill="#F7F7F7", rx=0.2)
    if screen:
        p += screen(x + 0.5, y + 0.5, w * 0.84 - 1.0, sh - 1.1)
    by = y + sh
    p += (f'<path d="M{f(cx - w / 2)},{f(by + 0.2)} H{f(cx + w / 2)} L{f(cx + w / 2 - 0.4)},{f(by + 1.1)} '
          f'H{f(cx - w / 2 + 0.4)} Z" fill="{GREY}"/>')
    return p


def cluster(cx, cy, w=7.0, h=9.0, units=5):
    """A compute cluster: one rack of stacked nodes with status lights."""
    x, y = cx - w / 2, cy - h / 2
    p = box(x, y, w, h, fill=CHAR, rx=0.5)
    uh = (h - 1.2) / units
    for k in range(units):
        yy = y + 0.6 + k * uh
        p += box(x + 0.6, yy + 0.12, w - 1.2, uh - 0.24, fill="#6B6B6B", rx=0.2)
        p += f'<circle cx="{f(x + w - 1.3)}" cy="{f(yy + uh / 2)}" r="0.28" fill="#DDDDDD"/>'
        p += line(x + 1.1, yy + uh / 2, x + w - 2.3, yy + uh / 2, "#888888", 0.3)
    return p


def reads(x, y, w=12.0, rows=4, colors=(LILAC_DEEP, LILAC, "#C8BFE0"), seed=3, bar=0.75, gap=0.55):
    """Short sequencing reads as offset bars, in the idiom of the pipeline figure."""
    import random
    rnd = random.Random(seed)
    p = ""
    for r in range(rows):
        xx = x + rnd.uniform(0, w * 0.25)
        while xx < x + w - 1.5:
            ln = rnd.uniform(w * 0.18, w * 0.32)
            ln = min(ln, x + w - xx)
            p += box(xx, y + r * (bar + gap), ln, bar, fill=rnd.choice(colors), rx=0.2)
            xx += ln + rnd.uniform(0.6, 1.6)
    return p


def genome(x, y, w=12.0, bar=1.2, gap=1.0, labels=False, size=FS_SMALL, l_color=LILAC_DEEP, s_color=LILAC):
    """A Lassa virus genome: the L segment (7.2 kb) and the S segment (3.4 kb), drawn to scale."""
    lw, sw_ = w, w * 3.4 / 7.2
    p = box(x, y, lw, bar, fill=l_color, rx=0.3)
    p += box(x, y + bar + gap, sw_, bar, fill=s_color, rx=0.3)
    if labels:
        mid = size * 0.36  # cap height / 2, so each letter is centred on its bar and clear of the other
        p += text(x + lw + 0.8, y + bar / 2 + mid, "L", size, bold=True, fill=l_color)
        p += text(x + sw_ + 0.8, y + bar + gap + bar / 2 + mid, "S", size, bold=True, fill=l_color)   # mid lilac is too pale for a letter
    return p


def tree(x, y, w=14.0, h=10.0, tips=None, color=CHAR, tip=LILAC, sw=0.35, r=0.55, highlight=None, tip_colors=None,
         highlight_color=ACCENT):
    """A small time tree drawn left to right, tips on the right, ochre tip dots like the chapter openers.

    The topology is fixed: ((a,(b,c)),((d,e),(f,(g,h)))). `highlight` is a tip index drawn larger,
    for 'a new case placed among its relatives'.
    """
    n = 8
    ys = [y + h * k / (n - 1) for k in range(n)]
    tx = [x + w * t for t in (0.95, 1.0, 0.88, 0.97, 0.85, 1.0, 0.92, 0.98)]

    def node(px, ch):
        return (px, (ch[0][1] + ch[-1][1]) / 2, ch)

    leaves = [(tx[i], ys[i], None, i) for i in range(n)]
    bc = (x + w * 0.62, (ys[1] + ys[2]) / 2, [leaves[1], leaves[2]])
    abc = (x + w * 0.32, (ys[0] + bc[1]) / 2, [leaves[0], bc])
    de = (x + w * 0.55, (ys[3] + ys[4]) / 2, [leaves[3], leaves[4]])
    gh = (x + w * 0.74, (ys[6] + ys[7]) / 2, [leaves[6], leaves[7]])
    fgh = (x + w * 0.5, (ys[5] + gh[1]) / 2, [leaves[5], gh])
    right = (x + w * 0.2, (de[1] + fgh[1]) / 2, [de, fgh])
    root = (x + w * 0.04, (abc[1] + right[1]) / 2, [abc, right])
    p = f'<line x1="{f(x)}" y1="{f(root[1])}" x2="{f(root[0])}" y2="{f(root[1])}" stroke="{color}" stroke-width="{f(sw)}" stroke-linecap="round"/>'
    dots = ""

    def walk(nd):
        nonlocal p, dots
        px, py, ch = nd[0], nd[1], nd[2]
        if ch is None:
            i = nd[3]
            if tips is None or tips[i]:
                big = highlight == i
                col = tip_colors[i] if tip_colors else (highlight_color if big else tip)
                dots += f'<circle cx="{f(px)}" cy="{f(py)}" r="{f(r * (1.6 if big else 1))}" fill="{col}"/>'
            return
        p += f'<line x1="{f(px)}" y1="{f(ch[0][1])}" x2="{f(px)}" y2="{f(ch[-1][1])}" stroke="{color}" stroke-width="{f(sw)}" stroke-linecap="round"/>'
        for c in ch:
            p += f'<line x1="{f(px)}" y1="{f(c[1])}" x2="{f(c[0])}" y2="{f(c[1])}" stroke="{color}" stroke-width="{f(sw)}" stroke-linecap="round"/>'
            walk(c)

    walk(root)
    return p + dots


def pin(cx, cy, r=1.05, color=ACCENT):
    """A map pin whose tip touches (cx, cy + 2.6 r / 1.05)."""
    tip = cy + 2.6 * r / 1.05
    return (f'<path d="M{f(cx)},{f(tip)} C{f(cx - r * 1.5)},{f(cy + r * 0.7)} {f(cx - r * 1.6)},{f(cy)} '
            f'{f(cx - r * 1.6)},{f(cy - r * 0.2)} a{f(r * 1.6)},{f(r * 1.6)} 0 1 1 {f(r * 3.2)},0 '
            f'C{f(cx + r * 1.6)},{f(cy)} {f(cx + r * 1.5)},{f(cy + r * 0.7)} {f(cx)},{f(tip)} Z" fill="{color}"/>'
            f'<circle cx="{f(cx)}" cy="{f(cy - r * 0.2)}" r="{f(r * 0.52)}" fill="{WHITE}"/>')


def pin_at(px, py, r=1.05, color=ACCENT):
    """A pin whose tip sits exactly on the map point (px, py)."""
    return pin(px, py - 2.6 * r / 1.05, r, color)


def badge(x, y, label, h=4.2, size=2.35, fill=TERRA, color=WHITE, w=None):
    w = w or tw(label, size, True) + 3.2
    return (box(x, y, w, h, fill=fill, rx=h / 2)
            + text(x + w / 2, y + h / 2 + size * 0.35, label, size, bold=True, anchor="middle", fill=color)), w


def chapter_disc(cx, cy, n, r=2.6, fill=ACCENT):
    """A round chapter marker with the printed chapter number."""
    return (f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{fill}"/>'
            + text(cx, cy + r * 0.42, str(n), r * 1.15, bold=True, anchor="middle", fill=WHITE))


# ---------------------------------------------------------------- the map
SITES = {  # lon, lat
    "Irrua": (6.22, 6.73),
    "Conakry": (-13.68, 9.54),
    "Guéckédou": (-10.13, 8.57),
    "N'Zérékoré": (-8.82, 7.76),
}


class WestAfrica:
    """Natural Earth 1:10m countries, clipped to a lon/lat box and scaled into a mm box.

    project(lon, lat) gives the mm position of a point; paths() gives one SVG path per country.
    """

    def __init__(self, lon0, lon1, lat0, lat1, x, y, w, simplify=0.04):
        import geopandas as gpd
        from shapely.geometry import box as sbox
        self.lon0, self.lat1, self.x, self.y = lon0, lat1, x, y
        self.k = w / (lon1 - lon0)
        self.h = (lat1 - lat0) * self.k
        self.w = w
        shp = REPO / "data/geo/naturalearth/ne_10m_admin_0_countries/ne_10m_admin_0_countries.shp"
        g = gpd.read_file(shp)
        frame = sbox(lon0, lat0, lon1, lat1)
        g = g[g.intersects(frame)].copy()
        g["geometry"] = g.geometry.intersection(frame).simplify(simplify, preserve_topology=True)
        self.countries = {row["ADM0_A3"]: row.geometry for _, row in g.iterrows() if not row.geometry.is_empty}

    def project(self, lon, lat):
        return self.x + (lon - self.lon0) * self.k, self.y + (self.lat1 - lat) * self.k

    def _d(self, geom, dx=0.0, dy=0.0):
        polys = getattr(geom, "geoms", [geom])
        d = ""
        for p in polys:
            if p.geom_type != "Polygon" or p.area < 0.02:
                continue
            for ring in [p.exterior]:
                pts = [self.project(lon, lat) for lon, lat in ring.coords]
                d += "M" + " L".join(f"{f(px + dx)},{f(py + dy)}" for px, py in pts) + " Z "
        return d

    def draw(self, highlight=None, zone=LASSA_ZONE, zone_fill=SAND_PALE, land=LAND, sea=SEA,
             border=WHITE, sw=0.22, shadow=True, bottom=None, inset=0.0, rx=0.0):
        """The map in the style of the two Introduction maps: blue sea, grey land, the Lassa zone in
        pale sand, white borders and a soft shadow under the land. `highlight` is {code: colour}."""
        highlight = highlight or {}
        h = (bottom - self.y) if bottom is not None else self.h   # clip the map at `bottom` (mm)
        x0, w0 = self.x + inset, self.w - 2 * inset
        out = [f'<clipPath id="mapclip"><rect x="{f(x0)}" y="{f(self.y)}" width="{f(w0)}" '
               f'height="{f(h)}" rx="{f(rx)}"/></clipPath><g clip-path="url(#mapclip)">',
               box(x0, self.y, w0, h, fill=sea, rx=0)]
        if shadow:  # the maps shift the land by 0.13 degrees and fill it with 12 % black
            off = 0.13 * self.k
            d = "".join(self._d(g, off, off) for g in self.countries.values())
            out.append(f'<path d="{d}" fill="#000000" fill-opacity="0.12" stroke="none"/>')
        for code, geom in self.countries.items():
            fill = highlight.get(code, zone_fill if code in zone else land)
            out.append(f'<path d="{self._d(geom)}" fill="{fill}" stroke="{border}" stroke-width="{f(sw)}" '
                       f'stroke-linejoin="round" inkscape:label="{code}"/>')
        return out + ["</g>"]

    def label(self, name, lon, lat, size=2.3, color=INK, halo=None):
        """A country name in the bold dark grey of the maps."""
        x, y = self.project(lon, lat)
        return text(x, y, name, size, bold=True, anchor="middle", fill=color, halo=halo)

    def paths(self, fills=None, default=SAND_PALE, stroke=WHITE, sw=0.22, strokes=None):
        fills, strokes = fills or {}, strokes or {}
        out = []
        for code, geom in self.countries.items():
            out.append(f'<path d="{self._d(geom)}" fill="{fills.get(code, default)}" '
                       f'stroke="{strokes.get(code, stroke)}" stroke-width="{f(sw)}" stroke-linejoin="round" '
                       f'inkscape:label="{code}"/>')
        # highlighted borders drawn last so they are not covered by a neighbour's hairline
        for code in strokes:
            if code in self.countries:
                out.append(f'<path d="{self._d(self.countries[code])}" fill="none" stroke="{strokes[code]}" '
                           f'stroke-width="{f(sw * 1.6)}" stroke-linejoin="round"/>')
        return out

    def centroid(self, code):
        c = self.countries[code].representative_point()
        return self.project(c.x, c.y)


# ---------------------------------------------------------------- the figure
class Figure:
    def __init__(self, w, h, title):
        self.w, self.h, self.title = w, h, title
        self.layers = []

    def layer(self, name, items):
        self.layers.append((name, items if isinstance(items, list) else [items]))

    def save(self, stem, outdir=None, png_dpi=300, png=True):
        """Write <stem>.svg and render <stem>.pdf (and <stem>.png unless png=False) beside it (default: drafts/)."""
        def marker(mid, color, size):
            # refX 6: the line ends inside the head where the head is still wider than the line,
            # so no stub of line shows past the tip (with refX 9 it did, Joon 2026-10-27)
            return (f'<marker id="{mid}" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="{size}" '
                    f'markerHeight="{size}" orient="auto-start-reverse" markerUnits="strokeWidth">'
                    f'<path d="M0,1 L10,5 L0,9 Z" fill="{color}"/></marker>')
        body = "".join(
            f'<g id="{re.sub(r"[^A-Za-z0-9_-]", "_", name)}" inkscape:groupmode="layer" '
            f'inkscape:label="{name}">{"".join(items)}</g>' for name, items in self.layers)
        colours = {"arrow": INK, "arrow_terra": TERRA, "arrow_accent": ACCENT, "arrow_teal": TEAL,
                   "arrow_faint": GREY, "arrow_small": INK}
        defs = "<defs>" + "".join(marker(m, c, MARKER_SIZE[m]) for m, c in colours.items()
                                  if f"url(#{m})" in body) + "</defs>"   # only the markers this figure uses
        head = (f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" '
                f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
                f'width="{f(self.w)}mm" height="{f(self.h)}mm" viewBox="0 0 {f(self.w)} {f(self.h)}">'
                f'<title>{self.title}</title>{defs}'
                f'<rect width="{f(self.w)}" height="{f(self.h)}" fill="{WHITE}" inkscape:label="background"/>')
        outdir = Path(outdir) if outdir else HERE / "drafts"
        outdir.mkdir(parents=True, exist_ok=True)
        svg = outdir / f"{stem}.svg"
        svg.write_text(head + body + "</svg>", encoding="utf-8")
        pdf, png_path = outdir / f"{stem}.pdf", outdir / f"{stem}.png"
        subprocess.run([INKSCAPE, str(svg), "--export-type=pdf", f"--export-filename={pdf}"],
                       check=True, capture_output=True)
        if png:
            subprocess.run([INKSCAPE, str(svg), "--export-type=png", f"--export-filename={png_path}",
                            f"--export-dpi={png_dpi}", "--export-background=white"], check=True, capture_output=True)
        for wmsg in WARNINGS:
            print("WARN", wmsg)
        WARNINGS.clear()
        made = ", ".join(x.name for x in (svg, pdf) + ((png_path,) if png else ()))
        print(f"wrote {made} in {outdir.name}/  ({f(self.w)} x {f(self.h)} mm)")
        return svg


def person(cx, top, h=6.0, color=CHAR):
    """A plain person silhouette, head and shoulders, `h` mm tall from the top of the head."""
    r = h * 0.2
    sw_ = h * 0.62
    body_top = top + 2 * r + h * 0.06
    return (f'<circle cx="{f(cx)}" cy="{f(top + r)}" r="{f(r)}" fill="{color}"/>'
            f'<path d="M{f(cx - sw_ / 2)},{f(top + h)} V{f(body_top + sw_ * 0.35)} '
            f'Q{f(cx - sw_ / 2)},{f(body_top)} {f(cx)},{f(body_top)} Q{f(cx + sw_ / 2)},{f(body_top)} '
            f'{f(cx + sw_ / 2)},{f(body_top + sw_ * 0.35)} V{f(top + h)} Z" fill="{color}"/>')


def variants(x, y, w=11.0, rows=3, bar=0.8, gap=0.75, seed=5, colors=(LILAC_DEEP, LILAC), bar_fill="#E9E9E9", bar_stroke=None):
    """Genomes from one patient that differ at a few positions: grey bars, the variant ticks alternating two colours by site."""
    import random
    rnd = random.Random(seed)
    sites = [0.18, 0.43, 0.71, 0.86]
    p = ""
    for r in range(rows):
        yy = y + r * (bar + gap)
        p += box(x, yy, w, bar, fill=bar_fill, stroke=bar_stroke, sw=0.15, rx=0.2)
        for k, s in enumerate(sites):
            if rnd.random() < 0.55:
                p += box(x + w * s, yy - 0.25, 0.45, bar + 0.5, fill=colors[k % 2], rx=0.1)
    return p


MARKER_SIZE = {"arrow": 5, "arrow_small": 4, "arrow_terra": 4, "arrow_accent": 4, "arrow_teal": 4, "arrow_faint": 4}


def _overshoot(marker, w):
    """How far the head's tip runs past the end of the line (the marker is anchored at refX 6 of 10)."""
    return 0.4 * MARKER_SIZE[marker] * w


def arrow_to(x0, y0, tx, ty, w=0.45, color=INK, marker="arrow", dash=None):
    """A straight arrow from (x0, y0) whose tip touches (tx, ty) exactly."""
    dx, dy = tx - x0, ty - y0
    d = (dx * dx + dy * dy) ** 0.5
    o = _overshoot(marker, w)
    return arrow(f"M{f(x0)},{f(y0)} L{f(tx - dx / d * o)},{f(ty - dy / d * o)}", w, color, marker, dash)


def arrow_between(left, right, y, clear, w=0.4, color=INK, marker="arrow", dash=None):
    """A horizontal arrow centred in the gap between two drawn edges, with `clear` mm free at each end."""
    return arrow_to(left + clear, y, right - clear, y, w, color, marker, dash)


def curve_arrow_to(x0, y0, tx, ty, bend=0.3, w=0.45, color=ACCENT, marker="arrow_accent"):
    """A curved arrow (bowed like curve_arrow) whose tip touches (tx, ty) exactly."""
    mx, my = (x0 + tx) / 2, (y0 + ty) / 2
    cx, cy = mx - (ty - y0) * bend, my + (tx - x0) * bend
    dx, dy = tx - cx, ty - cy
    d = (dx * dx + dy * dy) ** 0.5
    o = _overshoot(marker, w)
    return arrow(f"M{f(x0)},{f(y0)} Q{f(cx)},{f(cy)} {f(tx - dx / d * o)},{f(ty - dy / d * o)}", w, color, marker)


def curve_arrow(x1, y1, x2, y2, bend=0.3, color=ACCENT, w=0.45, marker="arrow_accent", dash=None):
    """A curved arrow from (x1, y1) to (x2, y2), bowed to the left of travel by `bend` x length."""
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    cx, cy = mx - dy * bend, my + dx * bend
    return arrow(f"M{f(x1)},{f(y1)} Q{f(cx)},{f(cy)} {f(x2)},{f(y2)}", w, color, marker, dash)
