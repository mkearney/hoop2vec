"""Temporary check (not merged): today's rosters on the real NBA data, before and after."""
import json
import pandas as pd
from hoop2vec import pipeline as P
from hoop2vec import players as PL

before = {t["team"]: t for t in json.load(open("docs/nba/data/ratings.json"))["teams"]}
games, meta, pg, ps, conf = P.stage_data(refresh=False)
feat, snaps, live, extras, inj = P.stage_features(games, meta, pg, ps, conf)
pf = extras["player_feats"]
names = pg.drop_duplicates("pid", keep="last").set_index("pid")["player"]
for t in ("Nuggets", "Clippers", "Pelicans", "Nets", "Suns"):
    lp = live[t].assign(name=lambda x: x["pid"].map(names)).sort_values("share", ascending=False)
    print(f"\n== {t}")
    print(lp[["name", "games", "minutes", "share", "value", "avail", "participation"]].round(3).to_string())
    print(pf[(pf["gid"] == "__live__") & (pf["team"] == t)].round(3).to_string())
P.stage_publish(games, meta, pg, conf, feat, snaps, live, extras, inj)
after = {t["team"]: t for t in json.load(open("docs/nba/data/ratings.json"))["teams"]}
rows = [{"team": t, **{f"{c}_{w}": d[t].get(c) for c in ("roster", "avail_delta", "power", "rank") for w, d in
                     (("before", before), ("after", after))}} for t in after]
print(pd.DataFrame(rows).sort_values("power_after", ascending=False).round(2).to_string())
pl = pd.DataFrame(json.load(open("docs/nba/data/players.json"))["players"])
print("duplicate players:", int(pl["pid"].duplicated().sum()))
print(pl[pl["name"].isin(["Rui Hachimura", "Kris Dunn", "Derrick Jones Jr.", "Aaron Gordon", "Michael Porter Jr.",
                          "Jalen Green"])][["name", "team", "g", "mpg", "min_pct", "value", "ppg", "avail"]].to_string())
