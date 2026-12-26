"""The new look's share pictures (cards.py). Both sites have the same copy of this file and of the code it checks."""
import importlib
from pathlib import Path

import pytest

cards = importlib.import_module(next(Path(__file__).resolve().parents[1].glob("*2vec")).name + ".cards")


# What docs/assets/next/colors.js gives these teams on a light page: a slab and its words, then the team's two colors side
# by side, each with its words.
@pytest.mark.parametrize("color, alt, slab, sides", [
    ("000000", "c4ced4", ("#000000", "#ffffff"), ("#000000", "#ffffff", "#c4ced4", "#101113")),
    ("e31837", "5091cc", ("#e31837", "#ffffff"), ("#e31837", "#ffffff", "#3879b2", "#ffffff")),
    ("86cebc", "000000", ("#86cebc", "#101113"), ("#86cebc", "#101113", "#000000", "#ffffff")),
    ("ff8200", "ffffff", ("#ff8200", "#101113"), ("#ff8200", "#101113", "#efefef", "#101113")),
    (None, None, ("#6b6a65", "#ffffff"), ("#6b6a65", "#ffffff", "#757575", "#ffffff")),
])
def test_pictures_and_pages_use_the_same_colors(color, alt, slab, sides):
    t = {"color": color, "alt_color": alt}
    assert cards.one_color(t) == slab
    assert cards.two_colors(t) == sides


def test_pictures_draw_with_and_without_a_logo():
    from PIL import Image
    assert cards.font(24).getname()[0].startswith("Archivo")    # Pillow can read the site's own font file
    brand, art = Image.new("RGBA", (200, 48)), Image.new("RGBA", (50, 40), "#123456")
    odd = {"rank": 1, "team": "A Very Long Name For A Team", "abbr": "LONG", "power": -61.24, "color": None, "alt_color": None, "logo": None}
    best = {"rank": 2, "team": "Saint Mary's", "abbr": "SMC", "power": 24.1, "color": "06315b", "alt_color": "d80024", "logo": "x"}
    logo = lambda url, size: art if url else None  # noqa: E731
    line = {"title": "Rank by day", "points": [(0, 5), (1, 5), (2, 3)], "last": "3rd", "down": True}
    stats = [("Offense", "104.1", "9th"), ("Defense", "–", "")]
    for img in (cards.league(brand, logo, name="Men's", at="Updated Dec 25", lead=odd, label="Title favorite", number="100%", top=[best, odd]),
                cards.league(brand, logo, name="Men's", at="Updated Dec 25", lead=best, label="2026 champion", number="+24.1", cap="Power", top=[best] * 5),
                cards.home(brand, logo, title=("Ratings", "and forecasts"), at=None, leagues=[("NBA", best), ("WNBA", odd)]),
                cards.team(brand, logo, best, name=best["team"], sub="9–2, WCC", what="Men's", at="Updated Dec 25", cap="Power, 2nd of 365", stats=stats, line=line),
                cards.team(brand, logo, odd, name=odd["team"], sub="0–11", what="Men's", at="Updated Dec 25", cap="Power, 365th of 365", stats=stats, line=None)):
        assert img.size == (1200, 630)


def test_pictures_write_numbers_like_the_pages():
    assert [cards.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 102, 111)] == ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "102nd", "111th"]
    assert [cards.signed(v) for v in (8.13, -0.04, 0, -3.94, None)] == ["+8.1", "0.0", "0.0", "−3.9", ""]
    assert [cards.tenth(v) for v in (112.04, -2.5, None)] == ["112.0", "−2.5", "–"]
