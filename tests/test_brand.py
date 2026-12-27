"""The logo carries a page's one copy of the ball, and every other ball on the page points at it (hoop2vec/brand.py).
A ball that points at nothing draws nothing and raises no error, so these check the pages' HTML."""
import re
from pathlib import Path

import pytest

from hoop2vec import brand, share, site


@pytest.fixture(autouse=True)
def no_data(tmp_path, monkeypatch):
    for module in (share, site):
        monkeypatch.setattr(module, "SITE_ROOT", tmp_path)      # the pages build without any published data


def test_every_ball_points_at_the_one_in_the_logo():
    pages = {"home": site.home_page(), "league": site.league_page("nba"), "top 25": site.top25_page("mens"),
             "missing page": site.fallback_page(), "bets": site.bets_page(), "favicon": brand.favicon().replace("'", '"')}
    for name, page in pages.items():
        ids = re.findall(r'id="(h2v-[a-z]+)"', page)
        used = set(re.findall(r'(?:href="|url\()(?:#|%23)(h2v-[a-z]+)', page))
        assert used and used <= set(ids), name
        assert len(ids) == len(set(ids)), name


def test_app_templates_only_use_what_the_logo_carries():
    used = set(re.findall(r'#(h2v-[a-z]+)', brand.templates()))
    assert used == {"h2v-ball", "h2v-dot"}
    assert all(f'id="{k}"' in brand.logo() for k in used)


def test_the_ball_is_drawn_and_its_panels_leave_clean_seams():
    assert "<image" not in brand.logo()
    for seam in brand.SEAM_W.values():
        panels = brand._panel_points(brand._panels(seam))
        assert len(panels) == 8
        for panel in panels:
            assert all(x * x + y * y < 100.01 ** 2 for x, y in panel)       # nothing sticks out past the rim
            assert min(abs(x) for x, _ in panel) > seam / 2 - .01           # or into the middle seam


def test_the_ball_is_one_flat_orange_everywhere():
    assert "Gradient" not in brand.logo() + brand.favicon()
    css = (Path(__file__).resolve().parents[1] / "docs" / "assets" / "style.css").read_text()
    assert re.search(r"--brand: light-dark\((#\w+),", css).group(1) == brand.BRAND      # the light theme's, which comes first
