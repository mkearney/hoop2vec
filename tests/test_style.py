"""Writing rules for everything a reader sees: the site's text and the README (CLAUDE.md has the full guide).

Checks the user-facing strings in the app, the page shells, share text, and model cards, plus the README. Code
comments and docstrings are skipped, so they can name sources and use any punctuation."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "hoop2vec"
PY_FILES = [PKG / "site.py", PKG / "share.py", PKG / "cards.py", PKG / "model_cards.py"]
# the front end: app.js and bets.js, the ES modules they import from docs/assets/js/, and the new look's in next/
JS_FILES = [ROOT / "docs/assets/app.js", ROOT / "docs/assets/bets.js", *sorted((ROOT / "docs/assets").glob("js/*.js")), *sorted((ROOT / "docs/assets").glob("next/*.js"))]

BANNED = ["delve", "journey", "landscape", "navigate", "tapestry", "realm", "crucial", "robust", "leverage",
          "unlock", "game-changer", "seamless", "testament", "nuanced", "profound", "vibrant", "in today's world",
          "at the end of the day", "it's worth noting", "here's the thing", "spoiler", "the kicker"]
# The site describes its data by type (play-by-play, box scores) and never names where it came from. The men's Ratings
# Compared page does name the other rating sites it shows (kmw, Dec 2026), but those names come from compare.json
# (hoop2vec/compare.py SITES), not from the text checked here.
SOURCES = ["ESPN", "Torvik", "T-Rank", "barttorvik", "Basketball-Reference", "basketball-reference", "nflverse",
           "Rotowire", "Covers.com", "DraftKings", "free public data", "public data"]


def py_strings(path: Path) -> list[str]:
    """String constants in a Python file, minus docstrings."""
    tree = ast.parse(path.read_text())
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def strip_js_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(re.split(r"(?:^|\s)//\s", line)[0] for line in text.split("\n"))


def site_text() -> list[tuple[str, str]]:
    out = [(p.name, strip_js_comments(s)) for p in PY_FILES for s in py_strings(p)]
    return out + [(f.name, strip_js_comments(f.read_text())) for f in JS_FILES]


def all_text() -> list[tuple[str, str]]:
    return site_text() + [("README.md", (ROOT / "README.md").read_text())]


def hits(pattern: str, texts) -> list[str]:
    rx = re.compile(pattern)
    return [f"{name}: ...{t[max(0, m.start() - 40):m.end() + 40]}..." for name, t in texts for m in rx.finditer(t)]


def test_no_em_dashes():
    assert not hits("—", all_text()), "use a period, comma, colon, semicolon, or parentheses"


def test_no_banned_words():
    pat = r"(?i)\b(" + "|".join(re.escape(w) for w in BANNED) + r")\b"
    assert not hits(pat, all_text())


def test_no_exclamation_points():
    assert not hits(r"[A-Za-z]!(?!=)", all_text())


def test_site_names_no_sources():
    pat = r"(?<![\w.])(" + "|".join(re.escape(s) for s in SOURCES) + r")(?![\w])"
    assert not hits(pat, site_text()), "describe the type of data instead (the README can name sources)"


def test_update_times_shown_in_eastern():
    """Update times are stored in UTC. Every one the site shows goes through etTime, which prints Eastern (Detroit), or
    stamp (util.js), which shows how long ago it was with the Eastern time on hover."""
    js = "\n".join(strip_js_comments(f.read_text()) for f in JS_FILES if f.name != "bets.js")   # the league pages
    raw = [m.group(0) for m in re.finditer(r"\$\{[^{}]*\.updated\b[^{}]*\}", js) if "etTime(" not in m.group(0) and "stamp(" not in m.group(0)]
    assert not raw, raw
