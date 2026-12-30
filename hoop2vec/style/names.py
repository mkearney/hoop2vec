"""What each style scale is called, and the words for its two ends.

A name says what a team does or allows, in words you could check against a box score. It never names a scheme (zone,
pack-line, drop), a play type (isolation, motion, post-ups), or how good a team is: the play-by-play doesn't record the
first two, and the model takes the third out. tests/test_team_styles.py checks the words.

A scale is looked up by the stat that weighs the most on it, so a refit that puts the scales in another order, or turns
one around, can't leave a name on the wrong numbers. Where a scale really is one stat against another (threes or shots at
the rim), the key has both: the stat at its high end, then the one at its low end.
"""
from __future__ import annotations

import numpy as np

OPPOSED = -0.7   # a stat that weighs this much against the scale is its other end
CLEAR = 0.5      # with no stat that weighs this much, a scale is too mixed to describe a team by

SCALES = {
    "offense": {
        "trans_rate": ("Pace", "Slow", "Fast",
                       "How often shots come early in the clock, after a steal, a rebound, or an opponent’s basket."),
        "ast_fgm": ("Assists", "Few assists", "Lots of assists", "Share of made baskets that came off an assist."),
        "three_rate mid_rate": ("Threes or mid-range", "Shoots mid-range", "Shoots threes",
                                "Which jump shots the team takes: threes, or two-point jumpers."),
        "mid_rate three_rate": ("Threes or mid-range", "Shoots threes", "Shoots mid-range",
                                "Which jump shots the team takes: threes, or two-point jumpers."),
        "fouled": ("Fouls drawn", "Draws few fouls", "Draws fouls", "Fouls drawn and free throws taken."),
        "ft_rate": ("Fouls drawn", "Draws few fouls", "Draws fouls", "Fouls drawn and free throws taken."),
        "tov_rate": ("Turnovers", "Few turnovers", "Turnover-prone",
                     "How often the team loses the ball, most of all on steals."),
        "press_tov": ("Early turnovers", "Few early turnovers", "Turns it over early",
                      "Turnovers in the backcourt or early in the clock."),
        "rim_rate": ("Rim shots", "Few rim shots", "Gets to the rim", "Share of shots taken at the rim."),
        "shotclock_tov": ("Shot clock", "Shoots early", "Runs the clock down",
                          "Long possessions, late shots, and shot-clock violations."),
    },
    "defense": {
        "ast_fgm": ("Assists allowed", "Allows few assists", "Allows lots of assists",
                    "Share of opponents’ baskets that came off an assist."),
        "tov_rate": ("Turnovers forced", "Forces few turnovers", "Forces turnovers",
                     "How often opponents lose the ball, most of all on steals."),
        "fouled": ("Fouls", "Rarely fouls", "Fouls a lot", "Fouls committed and free throws allowed."),
        "trans_rate": ("Fast breaks allowed", "Allows few fast breaks", "Allows fast breaks",
                       "How often opponents shoot early in the clock, after a steal, a rebound, or a made basket."),
        "rim_rate three_rate": ("Threes or rim shots allowed", "Allows threes", "Allows rim shots",
                                "Which shots opponents get more of: threes, or shots at the rim."),
        "rim_rate": ("Rim shots allowed", "Allows few rim shots", "Allows rim shots",
                     "Share of opponents’ shots taken at the rim."),
        "three_rate": ("Threes allowed", "Allows few threes", "Allows threes", "Share of opponents’ shots taken from three."),
        "poss_len": ("Opponents’ possessions", "Short possessions", "Long possessions",
                     "How long opponents take to shoot."),
        "mid_rate": ("Mid-range allowed", "Allows few mid-range shots", "Allows mid-range shots",
                     "Share of opponents’ shots that are two-point jumpers."),
    },
    "roster": {
        "eff_rotation": ("Rotation", "Short rotation", "Deep bench", "How many players share the minutes."),
        "guard_usage": ("Forwards or guards", "Forward-led", "Guard-led", "Share of the shots and rebounds that go to guards."),
        "guard_reb": ("Forwards or guards", "Forward-led", "Guard-led", "Share of the shots and rebounds that go to guards."),
        "big_share wing_share": ("Wings or bigs", "Wing-heavy", "Big-heavy",
                                 "Who gets the frontcourt minutes: wings, or centers and power forwards."),
        "big_share": ("Bigs", "Few bigs", "Big-heavy", "Share of the minutes that go to centers and power forwards."),
        "front_height": ("Frontcourt height", "Short frontcourt", "Tall frontcourt", "Height of the top two bigs."),
        "top_usage": ("Shot sharing", "Shares the shots", "One main option", "How much of the offense goes through one player."),
    },
}


def stat(col: str) -> str:
    """off_tov_rate -> tov_rate"""
    return col[4:] if col.startswith(("off_", "def_")) else col


def key(cols: list[str], loadings) -> tuple[str, str]:
    """The stat at a scale's high end, and the one at its low end if there's a strong one."""
    w = np.asarray(loadings, float)
    hi, lo = int(w.argmax()), int(w.argmin())
    return stat(cols[hi]), stat(cols[lo]) if w[lo] <= OPPOSED else ""


def name_scale(block: str, cols: list[str], loadings) -> dict:
    """{name, low, high, desc, clear}. ``clear`` is whether the scale can be a team's label."""
    hi, lo = key(cols, loadings)
    names = SCALES[block]
    found = names.get(f"{hi} {lo}") or names.get(hi)
    if found is None:   # a refit found something new: it's on the charts until someone names it here
        found = (hi.replace("_", " ").capitalize(), "Low", "High", "")
    name, low, high, desc = found
    clear = hi in {k.split()[0] for k in names} and float(np.max(loadings)) >= CLEAR
    return dict(name=name, low=low, high=high, desc=desc, clear=clear)


# ------------------------------------------------------------------ a team's labels
STRONG = 0.3   # how far from the middle a team has to be: the top or bottom 20 percent. docs/assets/js/data.js has it too.
MOST = 2


def leans(pct, scales: list[dict]) -> list[list[int]]:
    """The scales a team leans on hardest, strongest first, each [scale, 1 for the high end or 0 for the low one]."""
    far = sorted((-abs(p - 0.5), i) for i, p in enumerate(pct) if scales[i]["clear"] and abs(p - 0.5) >= STRONG)
    return [[i, int(pct[i] > 0.5)] for _, i in far[:MOST]]
