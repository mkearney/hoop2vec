"""Team styles: every scale's name fits the stats behind it, no name claims a scheme, and a team's labels are its own."""
import json
import re
from pathlib import Path

import numpy as np
import pytest

from hoop2vec.style.names import CLEAR, SCALES, STRONG, key, leans, name_scale, stat

ROOT = Path(__file__).resolve().parents[1]
MODELS = {lg: json.loads((ROOT / f"artifacts/{lg}/style/style_model.json").read_text()) for lg in ("mens", "womens", "nba", "wnba")}
# what the play-by-play doesn't record (defenses and play types), and praise, which the model takes out
CLAIMS = (r"(?i)\b(zones?|man.to.man|pack.?line|packs?|drop|press(es|ing)?|full.court|switch\w*|hedg\w+|blitz\w*|havoc|motion|isolation|iso|"
          r"post.?ups?|pick.and.roll|princeton|scheme|coverage|funnels?|chaos|precision|shot.?makers?|elite|good|bad|soft|leaky|"
          r"disciplined|archetypes?)\b")


def scales():
    for lg, m in MODELS.items():
        for b, s in m["blocks"].items():
            for w in np.array(s["loadings"]).T:
                yield lg, b, s["cols"], w


def test_names_make_no_claims_about_schemes():
    for block in SCALES.values():
        for words in block.values():
            assert not re.search(CLAIMS, " ".join(words)), words


@pytest.mark.parametrize("lg", MODELS)
def test_every_scale_has_a_name_of_its_own(lg):
    for b, s in MODELS[lg]["blocks"].items():
        got = [name_scale(b, s["cols"], w) for w in np.array(s["loadings"]).T]
        assert len({g["name"] for g in got}) == len(got)
        for w in np.array(s["loadings"]).T:   # after a refit, a scale nobody has named yet fails here
            hi, lo = key(s["cols"], w)
            assert hi in SCALES[b] or f"{hi} {lo}" in SCALES[b], f"{lg} {b}: name the {hi} scale in style/names.py"


def test_a_name_goes_with_the_stat_at_its_high_end():
    for lg, b, cols, w in scales():
        x = name_scale(b, cols, w)
        assert x["clear"] == (w.max() >= CLEAR), (lg, x["name"])
        if x["clear"]:
            assert w.max() == np.abs(w).max(), (lg, x["name"])   # the strongest stat is at the high end


def test_a_flipped_scale_flips_its_ends():
    cols = ["off_three_rate", "off_mid_rate", "off_ast_fgm"]
    a, b = name_scale("offense", cols, [0.9, -0.9, 0]), name_scale("offense", cols, [-0.9, 0.9, 0])
    assert (a["low"], a["high"]) == (b["high"], b["low"]) == ("Shoots mid-range", "Shoots threes")


def test_an_unknown_scale_is_no_label():
    x = name_scale("defense", ["def_blocked", "def_ast_fgm"], [0.9, 0.1])
    assert x["name"] == "Blocked" and not x["clear"]
    assert stat("def_blocked") == "blocked" and stat("height") == "height"


def test_leans():
    named = [{"clear": True}] * 4
    assert leans([0.952, 0.275, 0.88, 0.316], named) == [[0, 1], [2, 1]]      # Michigan State's defense, December 2026
    assert leans([0.01, 0.988, 0.976, 0.5], named) == [[0, 0], [1, 1]]        # the two strongest
    assert sorted(leans([0.2, 0.8, 0.5, 0.5], named)) == [[0, 0], [1, 1]]     # right at 20 percent counts
    assert leans([0.21, 0.79, 0.5, 0.5], named) == []
    assert leans([0.99, 0.9, 0.5, 0.5], [{"clear": False}] + named[1:]) == [[1, 1]]


def test_the_site_uses_the_same_rule():
    js = (ROOT / "docs/assets/js/data.js").read_text()
    assert re.search(r"STRONG = ([\d.]+), MOST = (\d+)", js).groups() == (str(STRONG), "2")


def test_cards_carry_the_labels():
    """The whole path from a season's table to the site's cards, on last season's men's teams."""
    import pandas as pd

    from hoop2vec.style.cards import build_cards, model_dict, scales as named
    from hoop2vec.style.model import StyleModel
    d = ROOT / "artifacts/mens/style"
    df = pd.read_parquet(d / "team_season_2026.parquet").head(60).reset_index(drop=True)
    model = StyleModel.load(d / "style_model.json")
    cards = build_cards(df, model.transform(df), model, None)
    words = named(model)
    assert len(cards) == 60
    for c in cards:
        for b, x in c["blocks"].items():
            assert x["leans"] == leans(x["pct"], words[b])
    assert any(c["blocks"]["defense"]["leans"] for c in cards)
    assert [f["name"] for f in model_dict(model, "")["blocks"]["defense"]["factors"]] == [f["name"] for f in words["defense"]]
