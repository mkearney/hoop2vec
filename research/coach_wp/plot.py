"""Small multiples from research/coach_wp/run.py's output: one panel per current NBA coach.

    python research/coach_wp/plot.py RUN_DIR OUT.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.colors import to_rgb  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MIN_GAMES = 20          # coaches with fewer games are left out
MIN_BIN_GAMES = 3       # a bin needs moments from at least this many games to be drawn
BG, INK, INK2, INK3, GRID = "#f6f6f4", "#0b0b0b", "#52514e", "#8a8984", "#e2e1dc"
COLS = 6

for f in fm.findSystemFonts():
    if "Inter" in Path(f).name:
        fm.fontManager.addfont(f)
plt.rcParams.update({"font.family": "Inter", "text.color": INK, "axes.labelcolor": INK2,
                     "xtick.color": INK3, "ytick.color": INK3})


def lum(c):
    r = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in to_rgb(c)]
    return 0.2126 * r[0] + 0.7152 * r[1] + 0.0722 * r[2]


def team_color(row) -> str:
    """The team's main color, or its other color when the main one is too light to read on the background."""
    for c in (row["color"], row["alt"]):
        c = "#" + str(c).lstrip("#")
        if (lum(BG) + 0.05) / (lum(c) + 0.05) >= 2.5:
            return c
    return INK


def main(run: Path, out: Path):
    B = pd.read_csv(run / "bins.csv")
    S = pd.read_csv(run / "coaches.csv")
    C = pd.read_csv(HERE / "coaches_nba.csv")
    S = S[S["games"] >= MIN_GAMES].merge(C[["coach", "team_name", "color", "alt"]], on="coach")
    S = S.sort_values("gap", ascending=False).reset_index(drop=True)
    newc = S["first_season"] == S["first_season"].max()          # first season with this team is this one
    groups = [(None, S[~newc]), ("New this season", S[newc])]
    nrows = [int(np.ceil(len(g) / COLS)) for _, g in groups]
    PW, GAP_X, PH, GAP_Y, LAB = 2.45, 0.55, 2.45, 1.15, 0.75     # inches: panel, gaps, section label
    L, R, head, foot = 0.75, 0.35, 2.05, 1.05
    W_IN = L + COLS * PW + (COLS - 1) * GAP_X + R
    H_IN = head + sum(nrows) * (PH + GAP_Y) + LAB + foot
    fig = plt.figure(figsize=(W_IN, H_IN), facecolor=BG)
    left, right = L / W_IN, 1 - R / W_IN

    fig.text(left, 1 - 0.42 / H_IN, "NBA coaches vs. in-game win probability", fontsize=28, fontweight="bold",
             va="top")
    fig.text(left, 1 - 1.0 / H_IN,
             "How often each team won from each win chance during a game, under its current coach. "
             "Above the line means more wins than the model expected.", fontsize=14, color=INK2, va="top")

    panels, y = [], head + GAP_Y - 0.45
    for (label, g), nr in zip(groups, nrows):
        if label:
            y += LAB
            fig.text(left, 1 - (y - 0.85) / H_IN, label, fontsize=15, fontweight="bold", color=INK2, va="bottom")
        for k, (_, r) in enumerate(g.iterrows()):
            row, colno = divmod(k, COLS)
            x0 = L + colno * (PW + GAP_X)
            y0 = y + row * (PH + GAP_Y)
            last = k + COLS >= len(g)
            panels.append((r, [x0 / W_IN, 1 - (y0 + PH) / H_IN, PW / W_IN, PH / H_IN], colno, last,
                           label is not None and k == 0))
        y += nr * (PH + GAP_Y)

    for r, pos, colno, last_row, labelled in panels:
        ax = fig.add_axes(pos)
        ax.set_facecolor(BG)
        col = team_color(r)
        b = B[(B["coach"] == r["coach"]) & (B["games"] >= MIN_BIN_GAMES)].sort_values("bin")
        ax.plot([0, 1], [0, 1], color=INK3, lw=1.1, zorder=1)
        ax.plot(b["p"], b["won"], color=col, lw=2.2, zorder=3, solid_capstyle="round")
        size = 10 + 50 * np.sqrt(b["games"] / max(b["games"].max(), 1))
        ax.scatter(b["p"], b["won"], s=size, color=col, edgecolor=BG, linewidth=1.2, zorder=4)
        ax.set_xlim(-0.03, 1.03)
        ax.set_ylim(-0.03, 1.03)
        ax.set_aspect("equal")
        for t in (0.25, 0.5, 0.75):
            ax.axhline(t, color=GRID, lw=0.8, zorder=0)
            ax.axvline(t, color=GRID, lw=0.8, zorder=0)
        for s in ax.spines.values():
            s.set_visible(False)
        ticks = [0, 0.5, 1]
        ax.set_xticks(ticks)
        ax.set_yticks(ticks)
        ax.set_xticklabels(["0%", "50%", "100%"] if last_row else [], fontsize=9.5)
        ax.set_yticklabels(["0%", "50%", "100%"] if colno == 0 else [], fontsize=9.5)
        ax.tick_params(length=0, pad=3)
        ax.text(0, 1.2, r["coach"], transform=ax.transAxes, fontsize=13.5, fontweight="bold", va="bottom")
        yrs = f"since {int(r['first_season']) - 1}-{str(int(r['first_season']))[2:]}" if r["games"] > 90 else "this season"
        nick = "Trail Blazers" if r["team_name"].endswith("Blazers") else r["team_name"].split()[-1]
        ax.text(0, 1.06, f"{nick}  ·  {int(r['games'])} games {yrs}", transform=ax.transAxes,
                fontsize=9.8, color=INK2, va="bottom")
        gap = 100 * r["gap"]
        ax.text(0.97, 0.05, "0.0" if abs(gap) < 0.05 else f"{gap:+.1f}", transform=ax.transAxes, ha="right", va="bottom", fontsize=12,
                fontweight="bold", color=col)
        if labelled and colno == 0:
            ax.set_xlabel("Win chance during the game", fontsize=10, labelpad=4)
            ax.set_ylabel("Share won", fontsize=10, labelpad=2)

    fig.text(left, 0.42 / H_IN,
             "Every moment of every game since 2015-16, scored by a model that had only seen earlier seasons.\n"
             "Number: average percentage points above or below the line. Coaches with under 20 games left out.",
             fontsize=10.5, color=INK3, va="center", linespacing=1.5)
    fig.text(right, 0.42 / H_IN, "hoop2vec.net", fontsize=12, fontweight="bold", color=INK2, ha="right", va="center")
    fig.savefig(out, dpi=150, facecolor=BG)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
