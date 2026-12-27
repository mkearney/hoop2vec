"""Cut Google Sans, the sites' typeface, down to what they need:

    pip install fonttools brotli
    python3 scripts/cut_font.py

Nothing else here needs those two packages. The font comes from Google Fonts, where it's called Google Sans Flex, under
the license in docs/assets/fonts/OFL.txt. It can be any width from 25 to 151 percent, any weight from 1 to 1000, and drawn
for any size. The sites use widths from 40 to 100, weights from 400 to 700, and the drawing for 24 pixels.

Every page loads google-sans.woff2, so it has only plain letters, the signs the pages use, and the accented letters that
turn up most in names. google-sans-ext.woff2 has the other accented letters, and a browser loads it only for a page with
one of them.

To add a letter, put it below and run this. Then copy the range it prints into style.css, and run share_ui.py.
"""
import re
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

OUT = Path(__file__).resolve().parents[1] / "docs/assets/fonts"
MAIN = "".join(map(chr, range(0x20, 0x7F))) + "\u00a0°²·½×÷–—‘’“”…‹›−" + "áäéëíñóöúü"
EXT = "".join(chr(c) for c in range(0xC0, 0x180) if chr(c) not in MAIN) + "¡¿ªºȘșȚțʻʼẞ"
FACE = "https://fonts.googleapis.com/css2?family=Google+Sans+Flex:opsz,wdth,wght@24,25..151,1..1000&text="
AXES = {"wdth": (40, 100, 100), "wght": (400, 400, 700)}    # the least, the usual, and the most


def fetch(url: str) -> bytes:
    # Google sends older font formats to a browser it doesn't know
    ask = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AppleWebKit/537.36 Chrome/130.0 Safari/537.36"})
    with urllib.request.urlopen(ask, timeout=60) as r:
        return r.read()


def cut(name: str, letters: str) -> None:
    css = fetch(FACE + urllib.parse.quote(letters)).decode()
    font = TTFont(BytesIO(fetch(re.search(r"url\((.+?)\)", css)[1])))
    # Its letters for columns of numbers come with wide spaces, periods, and signs too. Only the digits have to line up, and
    # its % is narrower that way.
    signs, table = font.getBestCmap(), font["GSUB"].table
    for i in {i for f in table.FeatureList.FeatureRecord if f.FeatureTag == "tnum" for i in f.Feature.LookupListIndex}:
        for part in table.LookupList.Lookup[i].SubTable:
            part = getattr(part, "ExtSubTable", part)
            part.mapping = {k: v for k, v in part.mapping.items() if k in {signs.get(ord(c)) for c in "0123456789%"}}
    keep = subset.Options(layout_features=["kern", "locl", "liga", "tnum", "rvrn"], hinting=False, notdef_outline=True, name_IDs=["*"])
    cutter = subset.Subsetter(keep)
    cutter.populate(text=letters)
    cutter.subset(font)
    instancer.instantiateVariableFont(font, AXES, inplace=True)
    font.flavor = "woff2"
    font.save(OUT / name)
    has, runs = sorted(font.getBestCmap()), []
    for c in has:
        if runs and runs[-1][1] == c - 1:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    gone = "".join(c for c in letters if ord(c) not in has)
    print(f"{name}: {(OUT / name).stat().st_size:,} bytes" + (f", and the font has no {gone}" if gone else ""))
    print("  unicode-range: " + ", ".join(f"U+{a:04X}" + (f"-{b:04X}" if b > a else "") for a, b in runs) + ";")


if __name__ == "__main__":
    cut("google-sans.woff2", MAIN)
    cut("google-sans-ext.woff2", EXT)
