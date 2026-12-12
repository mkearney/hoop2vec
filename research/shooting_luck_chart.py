"""Render research/shooting_luck.py output as a ranked chart (HTML; screenshot it for an image).

    python research/shooting_luck_chart.py OUT_DIR chart.html total_next "Dec. 12"
"""
import json
import sys

import pandas as pd

src, out_html, next_col, asof = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
cur = pd.read_csv(f"{src}/shooting_luck_current.csv")
co = pd.read_csv(f"{src}/shooting_luck_carryover.csv").set_index("part")["slope"]

COLS = [("rim", "At the rim"), ("smid", "Short 2s"), ("lmid", "Long 2s"), ("c3", "Corner 3s"),
        ("ab3", "Other 3s"), ("ft", "Free throws")]
SHORT = {"Portland Trail Blazers": "Portland", "Los Angeles Lakers": "LA Lakers", "LA Clippers": "LA Clippers"}

def short(n):
    if n in SHORT:
        return SHORT[n]
    w = n.split()
    city = " ".join(w[:-1])
    return {"Golden State": "Golden State", "Oklahoma City": "Oklahoma City", "San Antonio": "San Antonio",
            "New Orleans": "New Orleans", "New York": "New York"}.get(city, city)

GREEN, RED = "#118a5c", "#d24a3c"
GREEN_T, RED_T = (17, 138, 92), (210, 74, 60)
SURF = (252, 252, 251)

def fmt(v):
    return '0.0' if abs(v) < 0.05 else f'{v:+.1f}'

def tile(v, cap=3.5):
    a = min(abs(v) / cap, 1.0) ** 0.9 * 0.85
    c = GREEN_T if v > 0 else RED_T
    rgb = tuple(round(SURF[i] + (c[i] - SURF[i]) * a) for i in range(3))
    ink = "#ffffff" if a > 0.55 else "#0b0b0b"
    return f"rgb{rgb}", ink

XMAX = 9.6
W = 380  # main panel width
def xp(v):
    return W / 2 + v / XMAX * (W / 2 - 14)

rows = []
cur = cur.sort_values("total", ascending=False).reset_index(drop=True)
RH = 30
for i, r in cur.iterrows():
    v, n = r["total"], r[next_col]
    col = GREEN if v > 0 else RED
    x0, x1, x2 = xp(0), xp(v), xp(n)
    y = RH / 2
    # faded bar for what should fade, solid for what sticks
    svg = (f'<svg width="{W}" height="{RH}" viewBox="0 0 {W} {RH}">'
           f'<line x1="{x0}" y1="0" x2="{x0}" y2="{RH}" stroke="#bdbcb5" stroke-width="1"/>'
           f'<rect x="{min(x0, x2)}" y="{y - 5}" width="{abs(x2 - x0)}" height="10" fill="{col}" rx="2"/>'
           f'<rect x="{min(x2, x1)}" y="{y - 5}" width="{abs(x1 - x2)}" height="10" fill="{col}" opacity="0.22" rx="2"/>'
           f'<line x1="{x1}" y1="{y - 9}" x2="{x1}" y2="{y + 9}" stroke="{col}" stroke-width="2"/>'
           f'<text x="{x1 + (8 if v > 0 else -8)}" y="{y + 4}" text-anchor="{"start" if v > 0 else "end"}" '
           f'class="val">{fmt(v)}</text>'
           f'<text x="{x0 + (-6 if v > 0 else 6)}" y="{y + 4}" text-anchor="{"end" if v > 0 else "start"}" '
           f'class="nxt">{fmt(n)}</text>'
           '</svg>')
    tiles = ""
    for k, _ in COLS:
        bg, ink = tile(r[k])
        tiles += f'<td class="tile"><div style="background:{bg};color:{ink}">{fmt(r[k])}</div></td>'
    rows.append(f'<tr><td class="rk">{i + 1}</td><td class="tm">{short(r["name"])}<span class="gp">{int(r["gp"])}</span></td>'
                f'<td class="main">{svg}</td>{tiles}</tr>')

heads = ""
for k, lab in COLS:
    s = co[k]
    heads += (f'<th class="zh"><div class="zl">{lab}</div>'
              f'<div class="stick"><span style="width:{s * 100:.0f}%"></span></div>'
              f'<div class="sp">{s * 100:.0f}% sticks</div></th>')

ticks = ""
for t in (-8, -4, 0, 4, 8):
    ticks += f'<span style="left:{xp(t)}px">{t:+d}</span>' if t else f'<span style="left:{xp(t)}px">0</span>'

total_stick = co["total"] * 100
html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body {{ margin:0; background:#f6f6f4; font-family: Inter, sans-serif; color:#0b0b0b; font-feature-settings: "tnum" 1; }}
.card {{ width: 1100px; padding: 30px 34px 24px; box-sizing: border-box; background:#fcfcfb; }}
h1 {{ font-size: 26px; font-weight: 700; margin: 0 0 4px; letter-spacing: -0.01em; }}
.sub {{ font-size: 15px; color:#52514e; margin: 0 0 18px; }}
table {{ border-collapse: separate; border-spacing: 0; }}
th {{ font-weight: 600; font-size: 13px; text-align: center; vertical-align: bottom; padding: 0 0 8px; }}
.rk {{ width: 26px; font-size: 13px; color:#6b6a65; text-align: right; padding-right: 10px; }}
.tm {{ width: 150px; font-size: 15px; font-weight: 500; white-space: nowrap; }}
.gp {{ font-size: 11px; color:#6b6a65; margin-left: 6px; }}
tr td {{ height: {RH}px; padding: 0; }}
tbody tr:nth-child(5n) td {{ border-bottom: 1px solid #e3e2de; }}
.main {{ width: {W}px; padding: 0 16px 0 6px !important; }}
.val {{ font-size: 13px; font-weight: 600; fill:#0b0b0b; }}
.nxt {{ font-size: 11px; fill:#52514e; }}
.tile {{ width: 78px; padding: 2px 2px !important; }}
.tile div {{ height: 24px; border-radius: 12px; display:flex; align-items:center; justify-content:center; font-size: 13px; font-weight: 500; }}
.zh {{ width: 78px; padding: 0 2px 8px; }}
.zl {{ font-size: 13px; font-weight: 600; margin-bottom: 6px; }}
.stick {{ height: 4px; background:#e7e6e2; border-radius: 2px; margin: 0 10px 3px; overflow:hidden; }}
.stick span {{ display:block; height:4px; background:#0b0b0b; border-radius: 2px; }}
.sp {{ font-size: 11px; color:#52514e; font-weight: 400; }}
.mh {{ text-align:left; }}
.axis {{ position: relative; height: 14px; width: {W}px; font-size: 11px; color:#6b6a65; font-weight: 400; }}
.axis span {{ position: absolute; transform: translateX(-50%); }}
.key {{ white-space:nowrap; display:flex; gap: 16px; font-size: 12px; font-weight: 500; margin-bottom: 8px; justify-content: center; }}
.key i {{ display:inline-block; width: 22px; height: 10px; border-radius: 2px; vertical-align: -1px; margin-right: 5px; }}
.grp {{ font-size: 13px; font-weight: 600; text-align:center; padding-bottom: 6px; border-bottom: 1px solid #0b0b0b; }}
.foot {{ margin-top: 16px; font-size: 12px; color:#6b6a65; display:flex; justify-content: space-between; }}
.foot b {{ color:#0b0b0b; font-weight: 600; }}
</style></head><body><div class="card">
<h1>NBA shooting luck, through {asof}</h1>
<p class="sub">Points per game above or below what each team's shots usually yield, compared with the league.</p>
<table><thead>
<tr><th></th><th></th><th class="grp" style="border:none"></th><th class="grp" colspan="6">So far, by shot type</th></tr>
<tr><th></th><th class="mh" style="text-align:left;font-size:12px;color:#6b6a65;font-weight:400">Team, games</th>
<th class="main"><div class="key"><span><i style="background:#0b0b0b;opacity:.22"></i>Should fade</span><span><i style="background:#0b0b0b"></i>Should stick, rest of season (small number)</span></div>
<div class="axis">{ticks}</div></th>
{heads}</tr></thead><tbody>
{''.join(rows)}
</tbody></table>
<div class="foot"><span></span><span>hoop2vec.net</span></div>
</div></body></html>"""
open(out_html, "w").write(html)
