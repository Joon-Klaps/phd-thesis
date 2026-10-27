"""Composite parts shared by the alternatives: the 'what it makes askable' vignettes."""
import figlib as F
import icons_palette as I


def new_lineage(cx, y, w=18.0, h=9.6):
    """A tree whose tips sit in one older clade, and one long branch that carries a new lineage (deep lilac)."""
    x0 = cx - w / 2
    X = lambda t: x0 + w * t
    Y = lambda k: y + 0.4 + h * k / 8                # nine tips, rows 0 to 8
    seg = lambda x1, y1, x2, y2, c, sw=0.35: (f'<line x1="{F.f(x1)}" y1="{F.f(y1)}" x2="{F.f(x2)}" y2="{F.f(y2)}" '
                                              f'stroke="{c}" stroke-width="{sw}" stroke-linecap="round"/>')
    old, new_ = F.CHAR, F.LILAC_DEEP
    out, dots = [], []

    def clade(node_x, rows, tips, colour, tip_colour):
        """A node at node_x joining children; each child is a tip (row, tip x) or a nested (x, rows, tips)."""
        ys = []
        for kid in tips:
            if isinstance(kid[1], list):             # a nested node
                yy = clade(X(kid[0]), kid[1], kid[2], colour, tip_colour)
                out.append(seg(node_x, yy, X(kid[0]), yy, colour))
            else:
                row, tx = kid
                yy = Y(row)
                out.append(seg(node_x, yy, X(tx), yy, colour))
                dots.append(f'<circle cx="{F.f(X(tx))}" cy="{F.f(yy)}" r="0.5" fill="{tip_colour}"/>')   # 0.5: neighbours 1.2 mm apart stay separate
            ys.append(yy)
        out.append(seg(node_x, min(ys), node_x, max(ys), colour))
        return (min(ys) + max(ys)) / 2

    # the older clade: six tips that all end around the middle of the width
    yo = clade(X(0.14), None, [(0.28, [], [(0, 0.66), (1, 0.72)]),
                                (0.24, [], [(2, 0.62), (0.4, [], [(3, 0.72), (0.52, [], [(4, 0.66), (5, 0.73)])])])],
               old, F.LILAC)
    # the new lineage: one long branch from the root, then three tips close together
    yn = clade(X(0.8), None, [(6, 1.0), (0.88, [], [(7, 0.94), (8, 1.0)])], new_, new_)
    root = X(0.06)                                  # a 1.1 mm stub
    out.append(seg(root, yo, X(0.14), yo, old))
    out.append(seg(root, yn, X(0.8), yn, new_, 0.5))   # the long branch, a little heavier
    out.append(seg(root, yo, root, yn, old))
    out.append(seg(x0, (yo + yn) / 2, root, (yo + yn) / 2, old))
    return out + dots


def spread(cx, y):
    """Location 1 to location 2, then from location 2 to three more: where an outbreak came from and how it spreads."""
    r = 0.85
    head = lambda px, tip: (px, tip - 2.6 * r / 1.05 - 0.2 * r)    # the centre of a pin's round head
    R = 1.6 * r                                                     # its radius
    pins = [(cx - 13.0, y + 7.8), (cx - 3.0, y + 7.8), (cx + 9.0, y + 4.6), (cx + 12.0, y + 7.8), (cx + 9.0, y + 11.0)]
    out = []

    def link(a, b, bend, tail=0.6):
        (ax, ay), (bx, by) = head(*pins[a]), head(*pins[b])
        dx, dy = bx - ax, by - ay
        d = (dx * dx + dy * dy) ** 0.5
        o0, o = R + tail, R + 0.6                    # clear of each head; the fan's tails start further out
        out.append(F.curve_arrow_to(ax + dx / d * o0, ay + dy / d * o0, bx - dx / d * o, by - dy / d * o, bend,
                                    w=0.4, color=F.INK, marker="arrow_small"))

    link(0, 1, 0.0)
    for b, bend in ((2, -0.16), (3, 0.0), (4, 0.16)):   # outer arrows leave steeply and arrive level: a fountain, not a broom
        link(1, b, bend, tail=1.0)
    for k, (px, tip) in enumerate(pins):
        out.append(F.pin_at(px, tip, r=r, color=F.LILAC_DEEP if k == 0 else F.LILAC))
    return out


def within_host(cx, y, bar_fill="#E9E9E9", bar_stroke=None):
    """A patient and the viral genomes inside them; the group is centred on cx, the person as tall as in origin()."""
    ph, gap, vw = 7.6, 2.4, 14.0
    x = cx - (ph * 0.62 + gap + vw) / 2
    return [F.person(x + ph * 0.31, y + 2.0, ph, F.LILAC_DEEP), F.variants(x + ph * 0.62 + gap, y + 3.05, w=vw, rows=4, bar_fill=bar_fill, bar_stroke=bar_stroke)]   # centred on the person


CARD_BORDER = "#B5B5B5"   # darker than the map's grey land, so card edges do not dissolve into it

CAPTIONS = ["whether there are new lineages in the population",
            "where an outbreak came from, and how it is spreading",
            "viral variation and its influence on disease progression"]


def askable(y0, h, W, CX, col_w, title="What becomes answerable", tree_first=False, fill=F.WHITE, stroke=CARD_BORDER):
    """The panel of three questions, in the card style of the rest of the figure."""
    q = [F.box(0.6, y0, W - 1.2, h, fill=fill, stroke=stroke, sw=0.35, rx=1.6),
         F.text(W / 2, y0 + 3.9, title, F.FS_TITLE, bold=True, anchor="middle")]   # centred over the three columns, like the bar
    vy = y0 + 6.6
    q += new_lineage(CX[0], vy) + spread(CX[1], vy) + within_host(CX[2], vy, *((F.WHITE, CARD_BORDER) if fill != F.WHITE else ("#E9E9E9", None)))
    for cx, cap in zip(CX, CAPTIONS):
        c, _ = F.block(cx, vy + 14.6, cap, F.FS_SMALL, col_w - 6, anchor="middle")   # 31 mm: every caption on two lines
        q.append(c)
    return q


# ---------------------------------------------------------------- one pictogram per chapter, centred on cx, top at y
def archive(cx, y):
    """Chapter 2: files and specimens become one database (about 26 x 12 mm)."""
    return [F.records_stack(cx - 10.5, y + 5.8, w=4.8, h=6.0),
            F.tube(cx - 4.6, y + 6.6, h=5.4, w=1.8),
            F.arrow(f"M{F.f(cx - 2.4)},{F.f(y + 6.2)} H{F.f(cx + 3.6)}", 0.4),
            F.database(cx + 9.0, y + 6.0, w=7.6, h=9.6)]


def pipeline(cx, y, s=1.0):
    """Chapter 3: reads become a genome (about 30 x 5 mm at s = 1); the arrow's tip lands on the L bar."""
    x = cx - 0.6 * s                               # the L label makes the row wider on the right
    ly = y + 2.1 * s                               # the middle of the reads and of the L/S pair
    return [F.reads(x - 15.0 * s, y - 0.4 * s, w=12.0 * s, rows=4, bar=0.75 * s, gap=0.55 * s),
            F.arrow_between(x - 3.0 * s, x + 3.8 * s, ly, 1.0),   # reads end at x - 3 s, the genome starts at x + 3.8 s
            F.genome(x + 3.8 * s, y + 0.4 * s, w=10.0 * s, bar=1.2 * s, gap=1.0 * s, labels=True)]


def sequencing(cx, y):
    """Chapter 4: a specimen sequenced on site and placed among its relatives (about 30 x 10 mm)."""
    return [F.tube(cx - 15.5, y + 6.0, h=5.6, w=1.9, fill=F.LILAC_DEEP),
            F.arrow_between(cx - 14.55, cx - 9.2, y + 6.0, 1.0),       # tube body to MinION
            F.minion(cx - 4.4, y + 6.0, w=9.6),
            F.arrow_between(cx + 0.4, cx + 5.9, y + 6.0, 1.0),         # MinION to the tree root
            F.tree(cx + 5.9, y + 6.0 - 0.384 * 9.0, w=10.3, h=9.0, highlight=5, highlight_color=F.LILAC_DEEP)]   # root sits at 0.384 h
