"""Box scores in the browser: college plus-minus (docs/assets/js/floor.js) puts the same five on the floor as hoop2vec/floor.py."""
import json
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from hoop2vec import floor as FL

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "tests/smoke/fixtures/nba_game.json"
JS = """
import { readFileSync } from "node:fs";
globalThis.document = { documentElement: { dataset: { league: "nba" }, classList: { contains: () => false } }, body: { dataset: {} }, querySelector: () => null, querySelectorAll: () => [], addEventListener() {} };
globalThis.window = globalThis; globalThis.location = { pathname: "/", search: "" }; globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
const [root, game, who] = process.argv.slice(1), { readGame } = await import(`${root}/live.js`), { plusMinus } = await import(`${root}/floor.js`);
const G = readGame(JSON.parse(readFileSync(game)), null);
console.log(JSON.stringify([...plusMinus(G.plays, new Map(JSON.parse(who)), G.home.id, G.away.id)]));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_plus_minus_matches_the_lineups_in_python():
    d = json.loads(GAME.read_text())
    home, away = (next(str(c["team"]["id"]) for c in d["header"]["competitions"][0]["competitors"] if c["homeAway"] == s) for s in ("home", "away"))
    who, starters = {}, defaultdict(list)
    for b in d["boxscore"]["players"]:
        team = str(b["team"]["id"])
        for a in b["statistics"][0]["athletes"]:
            pid, mins = str(a["athlete"]["id"]), float((a["stats"] or ["0"])[0] or 0)
            who[pid] = {"team": team, "min": mins, "starter": a["starter"]}
            if a["starter"]:
                starters[team].append(pid)
    want, h, a = Counter(), 0, 0
    for r in FL.plays(d["plays"], home, away, starters, {p: (w["team"], w["min"]) for p, w in who.items()}, "nba"):
        by, h, a = (r["hs"] - h) - (r["as_"] - a), r["hs"], r["as_"]
        for i in range(1, 6):
            want[str(r[f"h{i}"])] += by
            want[str(r[f"a{i}"])] -= by
    out = subprocess.run(["node", "--input-type=module", "-e", JS, str(ROOT / "docs/assets/js"), str(GAME), json.dumps(list(who.items()))],
                         check=True, capture_output=True, text=True).stdout
    got = {p: v for p, v in json.loads(out) if v}
    assert got == {p: v for p, v in want.items() if v}
    assert sum(v for p, v in got.items() if who[p]["team"] == home) == 5 * (h - a)
