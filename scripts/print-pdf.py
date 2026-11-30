#!/usr/bin/env python
"""thesis.pdf -> thesis-print.pdf, the text block for Acco (shop.acco.be/en/doctorate-print).

Drops the template back cover, embeds every font, keeps the COLOUR pages as they are and makes all other pages true greyscale, so an automatic colour count gives the number on the order form. Page labels (a, b, i, ii) and links are left out: the PDF counts from 1.

Usage: python scripts/print-pdf.py   (run make first)
"""
import subprocess, sys, tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "thesis.pdf", ROOT / "thesis-print.pdf"
LAST = 262              # 261 is the crossword solution, 262 its blank back; 263-264 hold the template back cover
COLOUR = {9, 27, 29, 36, 39, 42, 46, 47, 49, 52, 60, 62, 65, 70, 78, 81, 85, 94, 97, 99, 100, 102, 107, 115, 117, 121, 123, 126, 127, 131, 140, 141, 145, 154, 163, 167,
          *range(176, 182), 187, 188, 201, 205, 207, 209, 255, 261}
GREY_ANYWAY = {64, 93}  # black-and-white drawing and form scan with a faint tint
TINT = 19               # max(R,G,B) - min(R,G,B) of the brown-black running heads; anything above is real colour


def ranges(pages):
    """[9, 46, 47, 176, 177, 178] -> '9, 46-47, 176-178', the form an order desk wants."""
    out, pages = [], sorted(pages)
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(str(pages[i]) if j == i else f"{pages[i]}-{pages[j]}")
        i = j + 1
    return ", ".join(out)


def as_literal(pages, name="COLOUR"):
    """The set written the way this file writes it, ready to paste over the constant above."""
    out, pages = [], sorted(pages)
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        if j - i >= 2:                       # a run of three or more
            out.append(f"*range({pages[i]}, {pages[j] + 1})")
        else:                                # one page, or a pair
            out.extend(str(n) for n in pages[i:j + 1])
        i = j + 1
    return f"{name} = {{" + ", ".join(out) + "}"


def tints(pdf, tmp, dpi=100):
    """Page number -> largest channel difference, for pages 1 to LAST."""
    subprocess.run(["pdftoppm", "-r", str(dpi), "-l", str(LAST), "-png", pdf, f"{tmp}/p"], check=True)
    out = {}
    for f in sorted(Path(tmp).glob("p-*.png")):
        a = np.asarray(Image.open(f).convert("RGB")).astype(int)
        out[int(f.stem.split("-")[1])] = int((a.max(2) - a.min(2)).max())
    return out


def ghostscript(dst, *extra):
    subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.7", f"-dLastPage={LAST}", "-dPreserveAnnots=false", "-dAutoRotatePages=/None",
                    "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false", "-dDownsampleMonoImages=false",
                    "-dAutoFilterColorImages=false", "-dColorImageFilter=/FlateEncode", "-dAutoFilterGrayImages=false", "-dGrayImageFilter=/FlateEncode",
                    "-dEmbedAllFonts=true", *extra, f"-sOutputFile={dst}", "-c", "<</NeverEmbed [ ]>> setdistillerparams", "-f", SRC], check=True)


def grey_groups(obj):
    """Ghostscript greys the content but leaves transparency groups in DeviceRGB, which a printer counts as colour."""
    if "/Group" in obj and "/CS" in obj["/Group"]:
        obj["/Group"][NameObject("/CS")] = NameObject("/DeviceGray")
    for x in obj.get("/Resources", {}).get("/XObject", {}).values():
        if x.get_object()["/Subtype"] == "/Form":
            grey_groups(x.get_object())


with tempfile.TemporaryDirectory() as t:
    found = {n for n, v in tints(SRC, t).items() if v > TINT}
    if found != COLOUR | GREY_ANYWAY:
        sys.exit(
            f"pages moved, update COLOUR:\n"
            f"  newly coloured    {sorted(found - COLOUR - GREY_ANYWAY)}\n"
            f"  no longer coloured {sorted((COLOUR | GREY_ANYWAY) - found)}\n\n"
            f"Paste over the constant above, after checking the two GREY_ANYWAY pages are still right:\n"
            f"{as_literal(found - GREY_ANYWAY)}"
        )
    ghostscript(f"{t}/colour.pdf")
    ghostscript(f"{t}/grey.pdf", "-sColorConversionStrategy=Gray", "-sProcessColorModel=DeviceGray")
    colour, grey, w = PdfReader(f"{t}/colour.pdf"), PdfReader(f"{t}/grey.pdf"), PdfWriter()
    for n in range(1, LAST + 1):
        w.add_page((colour if n in COLOUR else grey).pages[n - 1])
        if n not in COLOUR:
            grey_groups(w.pages[-1])
        if w.pages[-1].mediabox.width > w.pages[-1].mediabox.height:  # landscape figures and tables: sideways on a portrait page, as bound
            w.pages[-1].rotate(270).transfer_rotation_to_content()
    w.add_metadata({"/Title": "Closing Gaps in Lassa Virus Genomic Surveillance", "/Author": "Joon Klaps"})
    w.write(OUT)

with tempfile.TemporaryDirectory() as t:
    bad = [n for n, v in tints(OUT, t).items() if v > 0 and n not in COLOUR]
    assert not bad, f"colour left on pages {bad}"
print(f"wrote {OUT.name}: {LAST} pages, {len(COLOUR)} in colour")
print()
print(f"Colour pages for the Acco order form ({len(COLOUR)} of {LAST}) - copy the line below:")
print(ranges(COLOUR))
print()
print(f"Greyscale pages: {LAST - len(COLOUR)}")
print(f"Forced to greyscale despite a faint tint: {ranges(GREY_ANYWAY)}")
print()
print("Current constant, for reference:")
print(as_literal(COLOUR))
