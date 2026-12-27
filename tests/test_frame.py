"""The pages site.py builds and the app that runs on them (docs/assets/app.js) have to agree on the leagues' names, what's in
the More menu, which pages there are, and where each one's code is. Both sites have the same copy of this file."""
import importlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
site = importlib.import_module(next(ROOT.glob("*2vec")).name + ".site")
APP = (ROOT / "docs/assets/app.js").read_text()
ROUTES = dict(re.findall(r'(\w+): page\("(\w+)", "view\w+"\)', APP))        # each page's name in the app, and its file


def listed(start: str, end: str) -> list[tuple[str, str]]:
    """The ["key", "words"] pairs between two bits of app.js."""
    part = APP[APP.index(start):]
    return re.findall(r'\["([^"]+)", "([^"]+)"\]', part[:part.index(end)])


def test_the_menus_say_the_same_things():
    assert dict(listed("leagues: [", "\n")) == site.MENU_NAMES
    # the app gets to the playoffs from a tab on Teams, and the plain links list them with the rest
    assert {**dict(listed("more: [", "section: ")), "playoffs": "Playoffs"} == dict(site.MORE)


def test_every_page_asks_for_its_own_code():
    for league in site.LEAGUES:
        for view in ("ratings", *site.views(league)):
            assert site.VIEW_FILE.get(view, view) == ROUTES[view]
            assert any(u.startswith(f"/assets/js/{ROUTES[view]}.js?v=") for u in site.code(view)), view
    assert set(site.EARLY) - {"top25"} <= set(ROUTES)       # the top 25 runs on its own, without the app


def test_older_browsers_get_every_light_color():
    """style.css ends with the light half of each color that changes with the theme, for browsers that can't pick."""
    now, older = (ROOT / "docs/assets/style.css").read_text().split("@supports not (color: light-dark(#fff, #000)) {")
    both = re.findall(r"(--[\w-]+): light-dark\(((?:[^(),]|\((?:[^()]|\([^()]*\))*\))+),", now)
    assert len(both) == now.count("light-dark(") > 20
    assert [f"{name}: {light};" for name, light in both if f"{name}: {light};" not in older] == []
