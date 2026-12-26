"""Static page shells: docs/index.html (choose a league) and the app at docs/<league>/index.html.

Each view of the app has its own address (/mens/players/, /mens/team/duke/), and each fixed one gets a real page here:
the same app shell, with that view's title and link preview. Player and game pages are too many to write out, so
docs/404.html is the app shell too, and GitHub Pages serves it for them (assets/app.js reads the path).

Every league shares docs/assets/app.js (and the ES modules it imports from docs/assets/js/) + style.css; each league's data lives in docs/<league>/data/.
Each publish rewrites these pages so link previews stay current: the day's summary goes into the description and
Open Graph / Twitter tags, next to a share image drawn from the same data (share.py). Team pages get their own.
Run ``python -m hoop2vec site`` after changing this file (every publish does it too).
"""
from __future__ import annotations

import html
import json

from .config import SITE_ROOT

from . import brand
from .share import et_time
from .logos import site_logo

LOGO = brand.logo()          # the official logo, ⟨●⟩ hoop2vec, as one SVG (it also holds the page's copy of the ball)
ICON = brand.favicon()
FONTS_CSS = ("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500"
             "&display=swap")
# Cloudflare Web Analytics: cookieless page-view counts (dash.cloudflare.com > Analytics & Logs > Web Analytics).
ANALYTICS = ("<script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' "
             "data-cf-beacon='{\"token\": \"203a51614dc84183b570be1615329ed5\"}'></script>")


def asset_v(name: str) -> str:
    """Content hash for a shared asset, so browsers fetch the new file as soon as it changes (no stale CSS/JS)."""
    import hashlib
    f = SITE_ROOT / "assets" / name
    return hashlib.sha1(f.read_bytes()).hexdigest()[:10] if f.exists() else "0"


def import_map(root: str) -> str:
    """The front end is native ES modules (docs/assets/app.js imports docs/assets/js/*.js, with no build step). The
    import map gives each module its content hash, the same way asset_v does for app.js, so a deploy that changes one
    module reaches readers at once. It has to come before any module script on the page, analytics included."""
    js = [f"{d}/{f.name}" for d in ("js", "next") for f in sorted((SITE_ROOT / "assets" / d).glob("*.js"))]
    imports = {f"{root}assets/{f}": f"{root}assets/{f}?v={asset_v(f)}" for f in js}
    return f'<script type="importmap">{json.dumps({"imports": imports}, separators=(",", ":"))}</script>'


def module_preloads(root: str) -> str:
    """A modulepreload link for app.js and every module, so the browser fetches them all at once. Without these it
    finds them in rounds (app.js, then the modules it imports, then theirs), and each round waits on the network."""
    js = sorted((SITE_ROOT / "assets" / "js").glob("*.js"))
    links = [f"{root}assets/app.js?v={asset_v('app.js')}"] + [f"{root}assets/js/{f.name}?v={asset_v('js/' + f.name)}" for f in js]
    return "".join(f'\n  <link rel="modulepreload" href="{u}">' for u in links)


# The new look (docs/assets/next/), hidden until it's done. Opening any page with ?look=new turns it on in that browser,
# and ?look=old turns it off. It shows on the views listed here; the rest keep the old look until theirs is ready.
NEXT_PAGES = ["/", "/bets/"]   # outside the leagues' folders
NEXT_VIEWS = ["games", "game", "matchup", "ratings", "team", "playoffs", "players", "player", "prospects", "record", "method", "styles", "guide", "bracket", "compare", "top25"]
NEXT_LOOK = '''
  <script>
    (() => {
      let look = new URLSearchParams(location.search).get("look");
      try { if (look) localStorage.setItem("look", look); else look = localStorage.getItem("look"); } catch (e) { /* storage blocked */ }
      if (look !== "new") return;
      const ready = (path) => { const [lg, view = "ratings"] = path.split("/").filter(Boolean); return %s.includes(path) || (%s.includes(lg) && %s.includes(view)); };
      if (!ready(location.pathname)) {   // an old page: links to a new one load it afresh
        addEventListener("click", (e) => { const a = e.target.closest("a[href]"); if (a && a.origin === location.origin && ready(a.pathname)) e.stopPropagation(); }, true);
        return;
      }
      const root = document.documentElement;
      root.dataset.look = "new";
      try { const t = localStorage.getItem("%s-theme"); if (t) root.dataset.theme ||= t; } catch (e) { /* storage blocked */ }
      document.querySelector('link[href*="assets/style.css"]').remove();
      document.write('<link rel="preload" href="/assets/fonts/archivo.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="/assets/next/ui.css?v=%s">');
    })();
  </script>'''


def next_look() -> str:
    return NEXT_LOOK % (json.dumps(NEXT_PAGES), json.dumps(list(LEAGUES)), json.dumps(NEXT_VIEWS), "hoop2vec", asset_v("next/ui.css"))


def app_import() -> str:
    """The JavaScript that starts the app: the current one, or the new look's."""
    return (f'import(document.documentElement.dataset.look ? "/assets/next/app.js?v={asset_v("next/app.js")}"'
            f' : "/assets/app.js?v={asset_v("app.js")}")')


# Home and the simulated bets belong to no league, but the new look's menu needs one. It's the league this reader last
# opened, if it has games coming up, or the first one that does.
NEXT_START = '''
  <script>
    if (document.documentElement.dataset.look) {
      const on = %s, F = {"/": ["meta.json", "ratings.json", "games.json"]}[location.pathname] || ["meta.json"];
      let lg = null;
      try { lg = localStorage.getItem("league"); } catch (e) { /* storage blocked */ }
      if (!on.includes(lg)) lg = on[0];
      document.body.dataset.league = lg;
      document.querySelector("main").id = "app";
      window.EARLY = Object.fromEntries(F.map((n) => [n, fetch(`/${lg}/data/${n}`, { cache: "no-cache" }).catch(() => null)]));
      import("/assets/next/app.js?v=%s");
    }
  </script>'''


def in_season() -> list[str]:
    """The leagues with games coming up, in the order home shows them."""
    from .share import _load
    return [lg for lg in HOME_ORDER if (_load(lg, "games.json") or {}).get("upcoming")]


def next_start() -> str:
    """What a page outside the leagues' folders ends with, to open in the new look."""
    return (brand.templates() + '<div id="tooltip" class="tooltip" role="tooltip"></div>'
            + NEXT_START % (json.dumps(in_season() or HOME_ORDER), asset_v("next/app.js")))


def home_data() -> dict:
    """docs/home.json, for the new look's home page: the top five in every league, leagues with games coming up first."""
    from .share import _load
    on, keys = in_season(), ("rank", "team", "slug", "abbr", "logo", "color", "alt_color", "power", "wins", "losses")
    tops = {lg: sorted((_load(lg, "ratings.json") or {}).get("teams") or [], key=lambda t: t["rank"])[:5] for lg in HOME_ORDER}
    return {"leagues": [{"league": lg, "top": [{k: t.get(k) for k in keys} for t in tops[lg]]}
                        for lg in sorted(HOME_ORDER, key=lambda lg: lg not in on) if tops[lg]]}


# The data files the first view needs, requested from the page head (before the stylesheets, which would hold a script
# back) instead of after the modules load. data.js get() takes these responses. Team pages also need teams/<slug>.json.
EARLY_FILES = {"ratings": ["style.json"], "compare": ["compare.json"], "players": ["players.json"], "player": ["players.json"],
               "prospects": ["prospects.json"], "matchup": ["model.json", "vectors.json", "style.json", "seasons.json"],
               "team": ["style.json", "seasons.json"], "games": ["games.json"], "game": ["games.json", "live_model.json"],
               "bracket": ["bracket.json"], "playoffs": ["playoffs.json"], "styles": ["seasons.json"]}
EARLY_DATA = ('''
  <script>
    (() => {
      const [lg, ...rest] = location.pathname.split("/").filter(Boolean), F = %s;
      if (!%s.includes(lg)) return;
      const h = location.hash.startsWith("#/") ? location.hash.slice(2).split("?")[0] : rest.join("/");
      const [view, arg] = h.split("/").filter(Boolean);
      const want = ["meta.json", "ratings.json", ...(F[view || "ratings"] || [])];
      if (view === "team" && arg) want.push(`teams/${arg}.json`);
      window.EARLY = {};
      for (const n of want) EARLY[n] = fetch(`/${lg}/data/${n}`, { cache: "no-cache" }).catch(() => null);
    })();
  </script>''' % (json.dumps(EARLY_FILES, separators=(",", ":")), json.dumps(["mens", "womens", "nba", "wnba"])))


ABOUT = {"mens": "NCAA Division I men's basketball", "womens": "NCAA Division I women's basketball",
         "nba": "National Basketball Association", "wnba": "Women's National Basketball Association"}


def structured(*, title: str, desc: str, url: str, image: str | None, S: dict, league: str | None) -> dict:
    """schema.org graph: the site, this page (exact update time, image, what it's about) and, on a league page,
    today's top five as a ranked list of teams. The app rewrites the time and the list from the data it loads."""
    from .share import SITE_URL
    site_id = f"{SITE_URL}/#website"
    graph_extra: list[dict] = []
    page = {"@type": "WebPage", "@id": f"{url}#webpage", "url": url, "name": title, "description": desc,
            "inLanguage": "en", "isPartOf": {"@id": site_id}}
    if S.get("iso"):
        page["dateModified"] = S["iso"]
    if image:
        page["primaryImageOfPage"] = {"@type": "ImageObject", "url": image, "width": 1200, "height": 630}
    if league:
        page["about"] = {"@type": "SportsOrganization", "name": ABOUT[league]}
        data_url = f"{SITE_URL}/{league}/data/ratings.json"
        graph_extra.append({"@type": "Dataset", "@id": f"{url}#ratings", "name": f"hoop2vec {ABOUT[league]} power ratings",
                            "description": f"Daily power ratings for every team in {ABOUT[league]}: power, offensive and defensive "
                                           "efficiency, tempo, roster strength, injuries, and strength of schedule.",
                            "url": url, "isAccessibleForFree": True, "creator": {"@id": site_id},
                            **({"dateModified": S["iso"]} if S.get("iso") else {}),
                            "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": data_url}]})
        if S.get("top"):
            page["mainEntity"] = {"@type": "ItemList", "name": "Power ratings: top 5", "itemListOrder": "https://schema.org/ItemListOrderAscending",
                                  "numberOfItems": len(S["top"]), "itemListElement": [
                                      {"@type": "ListItem", "position": t["rank"], "item": {"@type": "SportsTeam", "name": t["team"]}}
                                      for t in S["top"]]}
    else:
        page["about"] = [{"@type": "SportsOrganization", "name": n} for n in ABOUT.values()]
    site = {"@type": "WebSite", "@id": site_id, "url": f"{SITE_URL}/", "name": "hoop2vec",
            "description": "Free basketball ratings and forecasts built from play-by-play and box score data.", "inLanguage": "en"}
    return {"@context": "https://schema.org", "@graph": [site, page, *graph_extra]}


THEME_COLOR = ('\n  <meta name="theme-color" content="#f6f6f4" media="(prefers-color-scheme: light)">'
               '\n  <meta name="theme-color" content="#000000" media="(prefers-color-scheme: dark)">')
THEME_COLOR_LIGHT = '\n  <meta name="theme-color" content="#f6f6f4">'


def head(*, title: str, desc: str, path: str, root: str, img: str | None, stamp: str | None, img_alt: str,
         modified: str | None = None, home: bool = False, S: dict | None = None, league: str | None = None,
         app: bool = False, light: bool = False, index: bool = True, look: bool = False) -> str:
    """<head> with everything link previews and browsers read: description, canonical URL, Open Graph and Twitter
    card tags, icons, theme color and a small schema.org record. ``stamp`` versions the share image's URL: it's a
    hash of the image itself, so the URL changes whenever the picture does and apps that cache previews by image URL
    fetch the new one. ``light`` keeps the page in the light theme whatever the reader's setting (the top 25).
    ``index=False`` (the 404 shell) has no canonical URL and asks search engines to skip it."""
    from .share import SITE_URL
    def e(x: str) -> str:  # attributes are double-quoted: escape &, <, > and " (apostrophes stay readable)
        return html.escape(x, quote=False).replace('"', "&quot;")
    url = f"{SITE_URL}/{path}"
    image = f"{SITE_URL}/{img}" + (f"?v={stamp}" if stamp else "") if img else None
    ld = structured(title=title, desc=desc, url=url, image=image, S=S or {}, league=league)
    og_img = (f'''
  <meta property="og:image" content="{e(image)}">
  <meta property="og:image:type" content="image/png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{e(img_alt)}">
  <meta name="twitter:image" content="{e(image)}">
  <meta name="twitter:image:alt" content="{e(img_alt)}">''' if image else "")
    return f'''<!doctype html>
<html lang="en"{' data-theme="light"' if light else ""}>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}</title>
  <meta name="description" content="{e(desc)}">
  {f'<link rel="canonical" href="{e(url)}">' if index else ""}
  <meta name="robots" content="{"index, follow, max-image-preview:large" if index else "noindex"}">
  <script>document.documentElement.classList.add("js")</script>{EARLY_DATA if app else ""}{THEME_COLOR_LIGHT if light else THEME_COLOR}
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="hoop2vec">
  <meta property="og:locale" content="en_US">
  <meta property="og:title" content="{e(title)}">
  <meta property="og:description" content="{e(desc)}">
  <meta property="og:url" content="{e(url)}">{f"""
  <meta property="og:updated_time" content="{e(S["iso"])}">""" if (S or {}).get("iso") else ""}
  <meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">
  <meta name="twitter:title" content="{e(title)}">
  <meta name="twitter:description" content="{e(desc)}">{og_img}
  <link rel="icon" href="{ICON}" type="image/svg+xml">
  <link rel="icon" href="{root}assets/icon-32.png?v={asset_v("icon-32.png")}" sizes="32x32" type="image/png">
  <link rel="apple-touch-icon" href="{root}assets/apple-touch-icon.png?v={asset_v("apple-touch-icon.png")}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="{FONTS_CSS}" rel="stylesheet">
  <link rel="stylesheet" href="{root}assets/style.css?v={asset_v("style.css")}">{next_look() if app or look else ""}
  {import_map(root)}{module_preloads(root) if app else ""}
  <script type="application/ld+json" id="ld">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
  {ANALYTICS}
</head>
'''


GITHUB = ('<a class="gh" href="https://github.com/mkearney/hoop2vec"><svg viewBox="0 0 16 16" width="14" height="14" '
          'aria-hidden="true"><path fill="currentColor" d="M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 '
          '0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 '
          '0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 '
          '1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38'
          '.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 '
          '3.58-8 8-8Z"/></svg>GitHub</a>')
ARROW = ('<svg class="go-arrow" viewBox="0 0 16 16" width="18" height="18" aria-hidden="true"><path d="M3 8h9.5M8.5 4l4 4-4 4" '
         'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>')
THEME_BTN = ('<button class="icon-btn" id="theme" title="Toggle theme" aria-label="Toggle dark mode"><svg viewBox="0 0 24 24" '
             'width="16" height="16" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/>'
             '<path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/></svg></button>')
LEAGUES = {
    "mens": {"name": "Men's", "full": "men's college basketball", "pro": "NBA",
             "blurb": "Ratings, players, NBA prospects, forecasts, and the 2027 bracket."},
    "womens": {"name": "Women's", "full": "women's college basketball", "pro": "WNBA",
               "blurb": "Ratings, players, WNBA prospects, forecasts, and the 2027 bracket."},
    "nba": {"name": "NBA", "full": "the NBA",
            "blurb": "Ratings, players, forecasts, and playoff odds with the play-in."},
    "wnba": {"name": "WNBA", "full": "the WNBA",
             "blurb": "Ratings, players, forecasts, and playoff odds."},
}
PRO_LEAGUES = ("nba", "wnba")
HOME_ORDER = ["nba", "mens", "womens", "wnba"]
# each view's key (its route and folder) and its tab. Teams is the league's front page, /<league>/, and its key is ratings
NAV = [("ratings", "Teams"), ("players", "Players"), ("prospects", "Prospects"), ("bracket", "Bracket"),
       ("playoffs", "Playoffs"), ("matchup", "Matchups"), ("games", "Games"), ("record", "Track record"),
       ("styles", "Styles"), ("method", "Method")]


def nav(league: str) -> str:
    skip = {"prospects", "bracket"} if league in PRO_LEAGUES else {"playoffs"}
    return "\n".join(f'        <a href="/{league}/{"" if k == "ratings" else k + "/"}" data-route="{k}">{v}</a>'
                     for k, v in NAV if k not in skip)


def switcher(league: str) -> str:
    """The league menu: a row of four on wide screens, and on a phone (style.css) one button that opens the list, so
    the logo, the menu, and the theme switch share a row."""
    links = "".join(f'<a href="/{lg}/"{" class=\"on\" aria-current=\"page\"" if lg == league else ""}>{L["name"]}</a>'
                    for lg, L in LEAGUES.items())
    return (f'<nav class="leagues" aria-label="League">{links}</nav>'
            f'<details class="lg-pick"><summary aria-label="League: {LEAGUES[league]["name"]}">{LEAGUES[league]["name"]}'
            '<svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" '
            'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></summary>'
            f'<nav class="lg-menu" aria-label="League">{links}</nav></details>')


def _modified(S: dict) -> str | None:
    return f"{S['stamp'][:4]}-{S['stamp'][4:6]}-{S['stamp'][6:]}" if S.get("stamp") else None


# conference names as fans say them, from Torvik's codes (men's) and ESPN's (women's); the same table as app.js
CONF_NAME = {"A10": "A-10", "ATL10": "A-10", "ASun": "ASUN", "AE": "America East", "AEAST": "America East", "Amer": "American", "B12": "Big 12", "BIG12": "Big 12", "BE": "Big East", "BIGE": "Big East", "BSKY": "Big Sky", "BSky": "Big Sky", "BSOU": "Big South", "BSth": "Big South", "B10": "Big Ten", "BIG10": "Big Ten", "BIGW": "Big West", "BW": "Big West", "CUSA": "C-USA", "USA": "C-USA", "COL": "CAA", "HOR": "Horizon", "Horz": "Horizon", "IVY": "Ivy", "METRO": "MAAC", "MIDAM": "MAC", "MWC": "Mountain West", "MWEST": "Mountain West", "NEAST": "NEC", "PAC12": "Pac-12", "pac12": "Pac-12", "PAT": "Patriot", "Pat": "Patriot", "SC": "SoCon", "SOUTH": "SoCon", "LAND": "Southland", "Slnd": "Southland", "SUMM": "Summit", "Sum": "Summit", "BELT": "Sun Belt", "SB": "Sun Belt"}


def conf_name(c) -> str:
    return CONF_NAME.get(c, c) or ""


def updated_label(league: str) -> str:
    """The footer's "Updated ..." line, written the way app.js writes it from meta.json, so readers without JavaScript
    see it too."""
    from .share import _load
    m = _load(league, "meta.json") or {}
    return f"Updated {et_time(m['updated'])}" if m.get("updated") else ""


def app_body(league: str, crawl: str = "", updated: str = "") -> str:
    """The app: header, the view (crawl holds plain HTML for readers without JavaScript until the app draws), footer."""
    return f'''<body data-league="{league}">
  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="/" aria-label="hoop2vec home">{LOGO}</a>
      <nav class="nav" id="nav" aria-label="Sections">
{nav(league)}
      </nav>
      <div class="top-right">
        {switcher(league)}
        {THEME_BTN}
      </div>
    </div>
  </header>
  <main class="wrap" id="app">{crawl}<div class="loading">Loading…</div></main>
  <footer class="wrap footer">
    <span class="updated" id="updated">{html.escape(updated)}</span>
    <a href="/bets/">Simulated bets</a>
    {GITHUB}
  </footer>
  <div id="tooltip" class="tooltip" role="tooltip"></div>
  {brand.templates()}
  <script type="module">{app_import()}</script>
</body>
</html>
'''


# the fixed views that get their own page (docs/<league>/<view>/), and the words after the league in their titles
VIEW_TITLES = {"compare": "ratings compared across sites", "players": "players", "prospects": "draft prospects", "bracket": "tournament bracket", "playoffs": "playoff odds",
               "matchup": "matchups", "games": "games and forecasts", "record": "forecast track record",
               "styles": "team styles", "guide": "style guide", "method": "method"}
LEAGUE_TITLE = {"mens": "Men's college basketball", "womens": "Women's college basketball", "nba": "NBA", "wnba": "WNBA"}


def views(league: str) -> list[str]:
    skip = {"prospects", "bracket"} if league in PRO_LEAGUES else {"playoffs"}
    if league != "mens":  # other sites' ratings (hoop2vec/compare.py) are men's only
        skip |= {"compare"}
    return [k for k in VIEW_TITLES if k not in skip]


def league_page(league: str, S: dict | None = None, view: str = "ratings") -> str:
    """The app at one of its fixed views: docs/<league>/index.html (teams) or docs/<league>/<view>/index.html."""
    from .share import summary, version
    L = LEAGUES[league]
    S = S or summary(league)
    pro = league in PRO_LEAGUES
    if view == "ratings":
        title = (f"{L['name']} power ratings and playoff odds · hoop2vec" if pro
                 else f"{L['name']} college basketball ratings and forecasts · hoop2vec")
    else:
        words = f"{L['pro']} draft prospects" if view == "prospects" else VIEW_TITLES[view]
        title = f"{LEAGUE_TITLE[league]} {words} · hoop2vec"
    v = S.get("v") or version(SITE_ROOT / league / "share.png")
    alt = (f"hoop2vec {L['name']} {'power ratings' if pro else 'college basketball ratings'}"
           + (f", updated {S['updated']}" if S.get("updated") else "") + (f". {S['headline']}." if S.get("headline") else "")
           + (" Top 5: " + ", ".join(t["team"] for t in S["top"]) + "." if S.get("top") else ""))
    path = f"{league}/" if view == "ratings" else f"{league}/{view}/"
    return head(title=title, desc=S["desc"], path=path, root="/", img=f"{league}/share.png" if v else None,
                stamp=v, img_alt=alt, modified=_modified(S), S=S, league=league, app=True) + app_body(
                    league, crawl_summary(league, S) if view == "ratings" else "", updated_label(league))


def fallback_page() -> str:
    """docs/404.html. GitHub Pages serves it for any path with no file, which is how player and game pages open (there
    are too many to write out). Under a league's folder it becomes that league's app, and the app reads the view from
    the path. Anywhere else it says the page doesn't exist."""
    shells = {lg: {"nav": nav(lg), "sw": switcher(lg)} for lg in LEAGUES}
    return head(title="hoop2vec", desc="Basketball ratings and forecasts.", path="", root="/", img=None, stamp=None,
                img_alt="", app=True, index=False) + f'''<body data-league="">
  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="/" aria-label="hoop2vec home">{LOGO}</a>
      <nav class="nav" id="nav" aria-label="Sections"></nav>
      <div class="top-right"><span id="sw"></span>{THEME_BTN}</div>
    </div>
  </header>
  <main class="wrap" id="app"><div class="loading">Loading…</div></main>
  <footer class="wrap footer">
    <span class="updated" id="updated"></span>
    <a href="/bets/">Simulated bets</a>
    {GITHUB}
  </footer>
  <div id="tooltip" class="tooltip" role="tooltip"></div>
  {brand.templates()}
  <script>
    (() => {{
      const S = {json.dumps(shells).replace("</", "<\\/")}, lg = location.pathname.split("/")[1];
      if (!S[lg]) {{
        document.getElementById("app").innerHTML = '<div class="card">No page here. <a href="/">hoop2vec home</a></div>';
        return;
      }}
      document.body.dataset.league = lg;
      document.getElementById("nav").innerHTML = S[lg].nav;
      document.getElementById("sw").outerHTML = S[lg].sw;
      {app_import()};
    }})();
  </script>
</body>
</html>
'''


COLLEGE = ("mens", "womens")
T25_NAME = {"mens": "Men's college basketball", "womens": "Women's college basketball"}


def top25_page(league: str, S: dict | None = None) -> str:
    """docs/<league>/top25/ (hoop2vec.net/mens/top25/): today's top 25 on one screen, made for a phone screenshot.
    It's always in the light theme, with the logo, the league, and the date, and the rows stretch to fill the screen.
    assets/js/top25.js draws it from data/ratings.json; the plain list here is for crawlers and readers without
    JavaScript."""
    from .share import _load, summary, version
    S = S or summary(league)
    e, name = html.escape, T25_NAME[league]
    r = _load(league, "ratings.json") or {}
    top = sorted(r.get("teams") or [], key=lambda t: t["rank"])[:25]
    sg = lambda v: "" if v is None else (lambda x: f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.1f}")(round(v, 1))  # noqa: E731
    items = "".join(f"<li>{e(t['team'])}, {t.get('wins', 0)}-{t.get('losses', 0)}, {sg(t.get('power'))}</li>" for t in top)
    v = S.get("v") or version(SITE_ROOT / league / "share.png")
    title = f"{name} top 25 · hoop2vec"
    desc = f"{name} top 25 by hoop2vec power rating" + (f", {S['updated']}" if S.get("updated") else "") + "."
    alt = f"hoop2vec {name.lower()} top 25" + (". Top 5: " + ", ".join(t["team"] for t in S["top"]) + "." if S.get("top") else "")
    return head(title=title, desc=desc, path=f"{league}/top25/", root="../../", img=f"{league}/share.png" if v else None,
                stamp=v, img_alt=alt, modified=_modified(S), S=S, league=league, light=True, look=True) + f'''<body class="t25-page" data-league="{league}">
  <main class="t25" id="t25">
    <header class="t25-top"><a class="brand" href="../" aria-label="hoop2vec {LEAGUES[league]['name']} teams">{LOGO}</a>
      <p class="stamp"><span>{e(name)}</span><span>{e(S.get("updated") or "")}</span></p></header>
    <section class="crawl"><h1>{e(name)} top 25</h1><ol>{items}</ol></section>
  </main>
  <script type="module">import(document.documentElement.dataset.look ? "/assets/next/top25.js?v={asset_v("next/top25.js")}" : "/assets/js/top25.js?v={asset_v("js/top25.js")}")</script>
</body>
</html>
'''


def crawl_summary(league: str, S: dict) -> str:
    """Today's full ratings table as plain HTML, for crawlers and AI agents that don't run JavaScript (most don't).
    The app replaces it on load, and the "js" class hides it before then, so readers never see it flash."""
    from .share import _load
    r = _load(league, "ratings.json")
    if not r or not r.get("teams"):
        return ""
    L, e = LEAGUES[league], html.escape
    f = lambda v, d=1: "" if v is None else f"{v:.{d}f}"  # noqa: E731
    sg = lambda v: "" if v is None else (lambda x: f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.1f}")(round(v, 1))  # noqa: E731
    rows = "".join(
        f"<tr><td>{t['rank']}</td><td>{e(t['team'])}</td><td>{e(conf_name(t.get('conf')))}</td>"
        f"<td>{t.get('wins', '')}-{t.get('losses', '')}</td><td>{sg(t.get('power'))}</td><td>{f(t.get('eff_o'))}</td>"
        f"<td>{f(t.get('eff_d'))}</td><td>{f(t.get('adjt'))}</td><td>{sg(t.get('sos'))}</td></tr>"
        for t in sorted(r["teams"], key=lambda t: t["rank"]))
    pro = league in PRO_LEAGUES
    return f'''<section class="crawl">
    <h1>{L['name']} {"power ratings" if pro else "college basketball power ratings"}</h1>
    <p>{e(S.get("desc", ""))}</p>
    <p>Updated {e(et_time(r.get("updated", "")))}. Power is how many points per 100 possessions a team would beat an average {"team" if pro else "Division I team"} by on a neutral floor (0 = average). Offense and defense are adjusted points scored and allowed per 100 possessions, tempo is possessions per {"48" if league == "nba" else "40"} minutes, and SOS is the average Power of the opponents faced.</p>
    <table><thead><tr><th>Rank</th><th>Team</th><th>Conf</th><th>W-L</th><th>Power</th><th>Offense</th><th>Defense</th><th>Tempo</th><th>SOS</th></tr></thead>
    <tbody>{rows}</tbody></table>
    <p>Data: <a href="/{league}/data/ratings.json">ratings.json</a>. Method: <a href="/{league}/method/">how it works</a>.</p>
  </section>'''


def _top5_html(S: dict) -> str:
    """Today's top five, written into the page (crawlers and no-JS readers see it; the app refreshes it)."""
    if not S.get("top"):
        return ""
    e = html.escape
    return "".join(
        f'<span class="row">{f"<img class=\"logo\" src=\"{e(site_logo(t["logo"]) or t["logo"])}\" alt=\"\" loading=\"lazy\">" if t.get("logo") else ""}'
        f'<span>{t["rank"]}. {e(t["team"])}</span></span>' for t in S["top"])


def chooser_page(summaries: dict | None = None) -> str:
    from .share import build_summaries
    summaries = summaries or build_summaries()

    def card(lg):
        L = LEAGUES[lg]
        return f'''
        <a class="choice card" href="{lg}/" data-league="{lg}">
          <span class="choice-head"><span class="big">{L['name']}</span>{ARROW}</span>
          <span class="top5" id="top-{lg}">{_top5_html(summaries.get(lg, {}))}</span>
        </a>'''
    group = lambda title, lgs: (f'\n      <div class="group"><h2 class="choices-head">{title}</h2><div class="group-cards">'
                                + "".join(card(lg) for lg in lgs) + "\n      </div></div>")
    cards = group("College", ("mens", "womens")) + group("Pro", PRO_LEAGUES)
    H = summaries.get("home", {})
    alt = "hoop2vec: basketball ratings and forecasts for men's and women's college, the NBA, and the WNBA" + "".join(
        f". {LEAGUES[lg]['name']} top 3: " + ", ".join(t["team"] for t in summaries[lg]["top"][:3])
        for lg in LEAGUES if summaries.get(lg, {}).get("top"))
    from .share import version
    hv = H.get("v") or version(SITE_ROOT / "share.png")
    return head(title="hoop2vec · Basketball ratings and forecasts", desc=H.get("desc", ""), path="", root="/",
                img="share.png" if hv else None, stamp=hv, img_alt=alt + ".",
                modified=_modified(H), home=True, S=H, look=True) + f'''<body class="chooser">
  <header class="topbar"><div class="wrap topbar-inner"><a class="brand" href="./" aria-label="hoop2vec home">{LOGO}</a>
    <div class="top-right" style="margin-left:auto">{THEME_BTN}</div></div></header>
  <main class="wrap">
    <section class="choose-hero">
      {brand.mark("hero-mark")}
      <h1>Basketball ratings and forecasts</h1>
    </section>
    <section class="choices">{cards}
    </section>
  </main>
  <footer class="wrap footer"><a href="bets/">Simulated bets</a>{GITHUB}</footer>
  {next_start()}
  <script>
  (() => {{
    const root = document.documentElement;
    if (root.dataset.look) return;
    try {{ const t = localStorage.getItem("hoop2vec-theme"); if (t) root.dataset.theme = t; }} catch (e) {{}}
    document.getElementById("theme").addEventListener("click", () => {{
      const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
      root.dataset.theme = dark ? "light" : "dark";
      try {{ localStorage.setItem("hoop2vec-theme", root.dataset.theme); }} catch (e) {{}}
      relogo();
    }});
    // logos: the site's small copies, dark-background version on a dark page, ESPN's if the site has none (as in colors.js)
    const isDark = () => root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    const LOGO_URL = /^https:\\/\\/a\\.espncdn\\.com\\/i\\/teamlogos\\/([a-z]+)\\/500\\/([\\w-]+)\\.png$/;
    const logoSrc = (u) => {{ const m = LOGO_URL.exec(u); return m ? `/logos/${{m[1]}}/${{m[2]}}${{isDark() ? "-dark" : ""}}.webp` : u; }};
    const relogo = () => document.querySelectorAll("img[data-logo]").forEach((i) => {{ i.style.visibility = ""; i.src = logoSrc(i.dataset.logo); }});
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", relogo);
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({{"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}}[c]));
    for (const lg of ["mens", "womens", "nba", "wnba"]) {{
      fetch(lg + "/data/ratings.json", {{ cache: "no-cache" }}).then((r) => r.ok ? r.json() : null).then((d) => {{
        if (!d) return;
        document.getElementById("top-" + lg).innerHTML = d.teams.slice(0, 5).map((t) =>
          `<span class="row">${{t.logo ? `<img class="logo" src="${{esc(logoSrc(t.logo))}}" data-logo="${{esc(t.logo)}}" alt="" loading="lazy" onerror="if(this.src!==this.dataset.logo){{this.src=this.dataset.logo}}else{{this.style.visibility='hidden'}}">` : ""}}<span>${{t.rank}}. ${{esc(t.team)}}</span></span>`).join("");
        // structured data follows the freshest league data (the page itself may be a cached copy)
        const m = /^(\\d{{4}}-\\d{{2}}-\\d{{2}}) (\\d{{2}}:\\d{{2}})/.exec(d.updated || ""), el = document.getElementById("ld");
        if (m && el) {{
          try {{
            const ld = JSON.parse(el.textContent), page = ld["@graph"].find((x) => x["@type"] === "WebPage"), iso = `${{m[1]}}T${{m[2]}}:00Z`;
            if (!page.dateModified || iso > page.dateModified) {{ page.dateModified = iso; el.textContent = JSON.stringify(ld).replace(/<\\//g, "<\\\\/"); }}
          }} catch (e) {{}}
        }}
      }}).catch(() => {{}});
    }}
  }})();
  </script>
</body>
</html>
'''


def team_page(league: str, t: dict, updated: str | None = None, img_v: str | None = None) -> str:
    """The app's team page (docs/<league>/team/<slug>/), with the team's own title, description and share image, so a
    shared link shows the team's numbers. The team's line from today's ratings sits in plain HTML for search engines
    and readers without JavaScript; the app draws the full page over it."""
    L, e = LEAGUES[league], html.escape
    pro = league in PRO_LEAGUES
    f = lambda v, d=1: "" if v is None else f"{v:.{d}f}"  # noqa: E731
    sg = lambda v: "" if v is None else (lambda x: f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.1f}")(round(v, 1))  # noqa: E731
    rk = lambda k: f" (#{int(t[k])})" if t.get(k) else ""  # noqa: E731
    name, slug = t["team"], t["slug"]
    n_teams = {"mens": "Division I", "womens": "Division I"}.get(league, L["name"])
    record = f"{t.get('wins', 0)}-{t.get('losses', 0)}"
    desc = (f"{name} {'' if pro else L['full'] + ' '}power rating: #{t['rank']} in {n_teams}, {sg(t.get('power'))} Power, "
            f"{record}. Offense, defense, tempo, strength of schedule, roster, and forecasts, updated as games finish.").replace("  ", " ")
    title = f"{name} {'' if pro else L['name'].lower() + ' basketball '}ratings and forecasts · hoop2vec".replace("  ", " ")
    rows = [("Rank", f"#{t['rank']} in {n_teams}"), ("Record", record), ("Conference", conf_name(t.get("conf"))),
            ("Power", sg(t.get("power"))), ("Offense", f(t.get("eff_o")) + rk("eff_o_rank")),
            ("Defense", f(t.get("eff_d")) + rk("eff_d_rank")), ("Tempo", f(t.get("adjt")) + rk("adjt_rank")),
            ("Strength of schedule", sg(t.get("sos")) + rk("sos_rank")), ("Roster", sg(t.get("roster")) + rk("roster_rank"))]
    tips = {"Power": f"Points per 100 possessions better than an average {'team' if pro else 'Division I team'} on a neutral floor. 0 is average.",
            "Offense": "Adjusted points scored per 100 possessions.", "Defense": "Adjusted points allowed per 100 possessions.",
            "Tempo": "Possessions per game.", "Strength of schedule": "Average Power of the opponents faced."}
    table = "".join(f"<tr><th{f' title=\"{tips[k]}\"' if k in tips else ''}>{k}</th><td>{e(str(v))}</td></tr>"
                    for k, v in rows if v not in ("", None))
    from .share import _iso
    alt = (f"{name} {'' if pro else L['full'] + ' '}power rating: #{t['rank']} in {n_teams}, {sg(t.get('power'))} "
           f"Power, {record}" + (f", updated {et_time(updated)}" if updated else "") + ".").replace("  ", " ")
    crawl = f'''<section class="crawl">
    <h1>{e(name)}</h1>
    <table><tbody>{table}</tbody></table>
  </section>'''
    return head(title=title, desc=desc, path=f"{league}/team/{slug}/", root="/",
                img=f"{league}/team/{slug}/share.png" if img_v else None, stamp=img_v, img_alt=alt,
                S={"iso": _iso(updated)} if updated else {}, league=league, app=True) + app_body(
                    league, crawl, f"Updated {et_time(updated)}" if updated else "")


BETS_DESC = ("A public record of simulated bets: our basketball and football forecasts against a sportsbook's lines. "
             "No money is involved. Every pick is saved before its game starts.")
BETS_LEDGER = "https://github.com/mkearney/hoop2vec/commits/bets/"


def bets_record(d: dict | None) -> str:
    """The record so far as one plain sentence, for readers without JavaScript (the page's script draws the rest)."""
    row = next((r for r in (d or {}).get("summary", []) if r["league"] == "all" and r["market"] == "all"), None)
    if not row or not row["bets"]["n"]:
        return "No bets have settled yet."
    b, p = row["bets"], row["picks"]
    usd = lambda u: ("up" if u > 0 else "down") + f" ${abs(round(u * 100)):,}" if round(u * 100) else "even"  # noqa: E731
    return (f"Our {b['n']} bets went {b['w']}-{b['l']}. With $100 on each, that's {usd(b['units'])}. "
            f"Our pick in every game went {p['w']}-{p['l']}, {usd(p['units'])}.")


def bets_page(d: dict | None = None) -> str:
    """docs/bets/: the simulated-bet record (hoop2vec/bets.py). assets/bets.js draws it from bets.json."""
    return head(title="Simulated bets · hoop2vec", desc=BETS_DESC, path="bets/", root="../", img="share.png",
                stamp=None, img_alt="hoop2vec simulated bets", look=True) + f'''<body class="bets-page">
  <header class="topbar"><div class="wrap topbar-inner"><a class="brand" href="../" aria-label="hoop2vec home">{LOGO}</a>
    <nav class="nav" aria-label="Sections"><a href="../">Leagues</a><a class="active" href="./" aria-current="page">Simulated bets</a></nav>
    <div class="top-right">{THEME_BTN}</div></div></header>
  <main class="wrap">
    <div class="page-head"><div>
      <h1>Simulated bets</h1>
    </div></div>
    <div id="bets-app"><p class="note">{html.escape(bets_record(d))}</p></div>
    <section class="card section rules">
      <h2>How it works</h2>
      <dl class="mc-dl">
        <dt>Picks</dt><dd>A sportsbook posts a point spread for each game, its guess at the final margin. Our forecast,
          which never sees that number, picks a side. In football we also pick over or under the total points.</dd>
        <dt>Spreads</dt><dd>"BOS −4.5" wins if Boston wins by 5 or more. "BOS +4.5" wins if Boston wins, or loses by 4
          or fewer.</dd>
        <dt>Bets</dt><dd>A second, smaller model estimates each pick's chance of winning. When that chance is high enough
          to make money at the posted odds, the pick becomes a bet. Every pick is still tracked.</dd>
        <dt>Timing</dt><dd>Picks are saved 12 hours before a basketball game and 48 hours before a football game, at the
          line and odds posted then. They're never edited.</dd>
        <dt>Money</dt><dd>At typical odds, a $100 bet wins $91 or loses $100. So you need to win 52.4 percent of the
          time just to break even.</dd>
        <dt>Sizes</dt><dd>The flat line puts $100 on every bet. The sized line risks more when our edge is bigger. It uses
          the Kelly formula, which weighs the chance of winning against the odds, with a fixed $2,500 bankroll. We added
          it on December 25, 2026, using the chance and odds already saved with each pick.</dd>
      </dl>
      <p class="rules-links"><a href="{BETS_LEDGER}">Ledger</a><a href="https://hike2vec.com/">Football forecasts</a></p>
    </section>
  </main>
  <footer class="wrap footer">{GITHUB}</footer>
  {next_start()}
  <script type="module">if (!document.documentElement.dataset.look) import("/assets/bets.js?v={asset_v("bets.js")}")</script>
</body>
</html>
'''


def write_bets_page():
    """docs/bets/index.html, plus the copy of bets.json that the page falls back to when it can't reach the bets
    branch (data/bets/bets.json, there after scripts/bets_data.sh pull). The league pages' Track record tab falls back
    to the copy of track.json here."""
    import shutil
    from .config import ROOT
    src, out = ROOT / "data" / "bets" / "bets.json", SITE_ROOT / "bets"
    (out / "data").mkdir(parents=True, exist_ok=True)
    if (track := src.with_name("track.json")).exists():    # the Track record tab's fallback copy
        shutil.copyfile(track, out / "data" / "track.json")
    d = None
    if src.exists():
        shutil.copyfile(src, out / "data" / "bets.json")
        try:
            d = json.loads(src.read_text())
        except ValueError:
            d = None
    (out / "index.html").write_text(bets_page(d))


def write_team_pages() -> dict[str, list[str]]:
    """Writes docs/<league>/team/<slug>/index.html, and its share image, for every team in each league's ratings.
    Returns the slugs."""
    import shutil
    from .share import _load, render_teams
    out = {}
    for lg in LEAGUES:
        r = _load(lg, "ratings.json") or {}
        base = SITE_ROOT / lg / "team"
        shutil.rmtree(base, ignore_errors=True)
        try:
            versions = render_teams(lg)
        except Exception as e:  # images are optional: the pages still go out without them
            print(f"  team share images ({lg}) skipped: {e!r}")
            versions = {}
        out[lg] = []
        for t in r.get("teams") or []:
            if not t.get("slug") or not t.get("team"):
                continue
            d = base / t["slug"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.html").write_text(team_page(lg, t, r.get("updated"), versions.get(t["slug"])))
            out[lg].append(t["slug"])
    return out


def write():
    from .share import build
    from . import logos
    logos.write()  # docs/logos: small copies of the team logos, before any page links to them
    summaries = build()  # also redraws the share images
    (SITE_ROOT / "index.html").write_text(chooser_page(summaries))
    (SITE_ROOT / "home.json").write_text(json.dumps(home_data(), ensure_ascii=False))
    for lg in LEAGUES:
        d = SITE_ROOT / lg
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(league_page(lg, summaries.get(lg)))
        for v in views(lg):
            (d / v).mkdir(exist_ok=True)
            (d / v / "index.html").write_text(league_page(lg, summaries.get(lg), v))
        if lg in COLLEGE:
            (d / "top25").mkdir(exist_ok=True)
            (d / "top25" / "index.html").write_text(top25_page(lg, summaries.get(lg)))
    (SITE_ROOT / "404.html").write_text(fallback_page())
    (SITE_ROOT / ".nojekyll").touch()
    write_bets_page()
    write_crawl_files(summaries, write_team_pages())
    from . import model_cards
    model_cards.write_all()  # docs/<league>/data/models.json: the Method page's model cards
    copy_live_models()


def copy_live_models():
    """The live game page's model (in-game win probability, as plain trees) goes from artifacts/<league>/
    live_model.json, where the retrain commits it, to docs/<league>/data/."""
    import shutil
    from .config import ROOT
    for lg in LEAGUES:
        src, dst = ROOT / "artifacts" / lg / "live_model.json", SITE_ROOT / lg / "data"
        if src.exists() and dst.is_dir():
            shutil.copyfile(src, dst / "live_model.json")


def write_crawl_files(summaries: dict, teams: dict[str, list[str]] | None = None):
    """robots.txt, sitemap.xml (with each page's data update time: every league's views and team pages) and llms.txt (a plain-text
    guide for AI tools)."""
    from .share import SITE_URL
    (SITE_ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    pages = [("", summaries.get("home", {}))] + [(f"{lg}/", summaries.get(lg, {})) for lg in LEAGUES]
    pages += [(f"{lg}/{v}/", summaries.get(lg, {})) for lg in LEAGUES for v in views(lg)]
    pages += [(f"{lg}/top25/", summaries.get(lg, {})) for lg in COLLEGE]
    pages.append(("bets/", {}))
    pages += [(f"{lg}/team/{slug}/", summaries.get(lg, {})) for lg, slugs in (teams or {}).items() for slug in slugs]
    urls = "".join(f"  <url><loc>{SITE_URL}/{p}</loc>" + (f"<lastmod>{S['iso']}</lastmod>" if S.get("iso") else "")
                   + ("<changefreq>hourly</changefreq>" if "/team/" not in p else "<changefreq>daily</changefreq>")
                   + "</url>\n" for p, S in pages)
    (SITE_ROOT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')
    lines = ["# hoop2vec", "",
             "> Daily power ratings, game forecasts, player values and team style identities for men's and women's "
             "college basketball, the NBA and the WNBA, built from play-by-play and box score data. Every forecast uses only what "
             "was known before tip-off, and the models are graded on seasons they never saw, against closing betting lines. "
             "Free, no ads, and open source.",
             "", "## Leagues", ""]
    for lg, L in LEAGUES.items():
        S = summaries.get(lg, {})
        top = ", ".join(f"{t['rank']}. {t['team']}" for t in S.get("top", []))
        lines.append(f"- [{L['name']}]({SITE_URL}/{lg}/): {L['blurb']}" + (f" Top 5 on {S['updated']}: {top}." if top else ""))
    lines += ["", "## Simulated bets", "",
              f"- [Simulated bets]({SITE_URL}/bets/): {BETS_DESC} [Data]({SITE_URL}/bets/data/bets.json)."]
    lines += ["", "## Data (static JSON, rebuilt every morning and updated as games finish)", ""]
    for lg, L in LEAGUES.items():
        base = f"{SITE_URL}/{lg}/data"
        lines.append(f"- {L['name']}: [ratings]({base}/ratings.json) (every team: power, offense, defense, tempo, roster, "
                     f"SOS), [players]({base}/players.json), [games]({base}/games.json) (forecasts and results), "
                     f"[backtest]({base}/backtest.json)")
    lines += ["", "## Definitions", "",
              "- Power: points per 100 possessions better than an average team in the league on a neutral floor (0 = average), "
              "from a blend of a matchup neural network and a dynamic-rating linear model.",
              "- SOS: the average Power of the opponents a team has faced.",
              "- Win probabilities: P(win) = Φ(predicted margin / σ), with a game-specific σ.", "",
              "## Source", "", "- [Open source: code and full method](https://github.com/mkearney/hoop2vec)", ""]
    (SITE_ROOT / "llms.txt").write_text("\n".join(lines))
