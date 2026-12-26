"""Keeps the files hoop2vec and hike2vec share the same in both repos: the front end's, and the ones that draw the pictures
people see when a page is shared.

Run it after changing one of the files below, with the two repos checked out side by side:

    python scripts/share_ui.py

It copies them to the other repo and writes each file's hash to tests/shared_ui.json in both. tests/test_shared.py
fails when a shared file no longer matches its hash, which catches an edit that never made it to the other site.
"""
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ["cards.py", "teamcolors.py", "fonts/archivo.woff2", "fonts/archivo-ext.woff2", "fonts/OFL.txt"] + [
    f"next/{f}" for f in ("ui.css", "colors.js", "parts.js", "shell.js", "table.js", "board.js", "homepage.js", "gamepage.js", "profile.js", "recordpage.js",
                          "methodpage.js", "stylespage.js", "plot.js", "top25.js")]


def path(repo: Path, f: str) -> Path:
    """Where a shared file is: the package, which has its own name in each repo, or docs/assets."""
    return next(repo.glob("*2vec")) / f if f.endswith(".py") else repo / "docs/assets" / f


def hashes(repo: Path) -> dict[str, str]:
    return {f: hashlib.sha1(path(repo, f).read_bytes()).hexdigest() for f in SHARED}


if __name__ == "__main__":
    other = ROOT.parent / {"hoop2vec": "hike2vec", "hike2vec": "hoop2vec"}[ROOT.name]
    if not other.exists():
        raise SystemExit(f"check out {other.name} beside {ROOT.name} first")
    now = json.dumps(hashes(ROOT), indent=1) + "\n"
    same = [(path(ROOT, f), path(other, f)) for f in SHARED] + [
        (ROOT / f, other / f) for f in ("scripts/share_ui.py", "tests/test_shared.py", "tests/test_cards.py")]
    for source, to in same:
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, to)
    for repo in (ROOT, other):
        (repo / "tests/shared_ui.json").write_text(now)
    print(f"{len(SHARED)} files match in {ROOT.name} and {other.name}")
