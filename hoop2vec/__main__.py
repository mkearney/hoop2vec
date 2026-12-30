"""CLI: python -m hoop2vec [daily|live|train|backtest|all|publish|offline|history|ingest SEASONS|site] [--mens|--womens|--nba|--wnba]

--mens (default) / --womens picks the league: data/<league>, artifacts/<league>, docs/<league>.

daily     refresh the current season -> ratings, identities, predictions, bracket, site JSON
train     same + retrain the matchup networks and the linear game model
backtest  same + rerun the season-ahead backtest (re-chooses the blend weight)
all       train + backtest + publish
publish   re-export the site from cached features (fast)
offline   like daily, but without any network refresh (uses local caches)
live      daily as games finish during the day: only new games, completed seasons from the cache, no prospects;
          keeps the league's site data under live/ for the Pages deploy (see hoop2vec/live.py)
history   after a season ends: refresh the committed history/ bundle
ingest    play-by-play ingest for seasons, e.g. `ingest 2015-2026` (needed to refit identities)
shots     one-time backfill of shot locations for seasons ingested before they were kept, e.g. `shots 2008-2026`
          (player shot charts; the daily job does the current season by itself). Then `publish` to re-export.
states    one-time backfill of game states (score, clock, possession) for in-game win probability, e.g.
          `states 2012-2026 --nba` or `states 2015-2026` (men's). Then `train` refits the model.
floor     one-time backfill of who was on the floor for every play, for win probability added in past seasons, e.g.
          `floor 2012-2026 --nba`, then `wpa`. In the NBA, completed seasons use the league's own play-by-play, and box
          scores ESPN has wrong are fixed (sources/nba_pbp.py). Run it for each season once it's over
wpa       refresh history/<league>/wpa.parquet: completed seasons' win probability added, for the site's career lines.
          Pros: play_credit.parquet too, which their player values need for completed seasons
injuries  backfill official injury reports into history/: the NBA's for past seasons (`injuries 2022-2026 --nba`), or the
          college conferences' for last season and this one (`injuries 2026-2027 --womens`)
style     refit the team-identity model from the league's play-by-play seasons (`--rename` re-derives names)
tune      tune the dynamic (Kalman) rating parameters for the league (checked on held-out recent seasons)
upsets    rebuild the historical upset rates by seed matchup the bracket's upset mode uses
public-picks  how people fill out brackets, from past contests, for the chance of winning a pool (both college leagues).
          Run it after each tournament
coaches   men's only: refresh history/mens/coaches.parquet from every school's page (about 40 minutes)
lineup-values  men's only: refresh history/mens/lineup_values.parquet, completed seasons' lineup-fitted player values
          (the site's career lines; `history` does it too)
elevation refresh artifacts/<league>/elevation.csv (each team's home elevation, for the home-court prior)
site      rewrite the static page shells (docs/index.html chooser + docs/<league>/index.html)
"""
import os
import sys

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    for lg in ("mens", "womens", "nba", "wnba"):
        if f"--{lg}" in sys.argv:
            os.environ["HOOP2VEC_LEAGUE"] = lg
    sys.argv = [sys.argv[0]] + args
    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    if mode == "history":
        from .history import export
        export()
        raise SystemExit(0)
    if mode == "style":
        from .style.fit import run as fit_style
        fit_style(rename="--rename" in flags)
        raise SystemExit(0)
    if mode == "tune":
        from .ratings.tune import tune
        print(tune())
        raise SystemExit(0)
    if mode == "upsets":
        from .upsets import build
        print(build())
        raise SystemExit(0)
    if mode == "public-picks":
        from .publicpicks import build
        print(build())
        raise SystemExit(0)
    if mode == "coaches":
        from .sources.coaches import build, save_history
        save_history(build())
        raise SystemExit(0)
    if mode == "lineup-values":
        from .lineup_values import save_history
        save_history()
        raise SystemExit(0)
    if mode == "elevation":
        from .homecourt import fetch_elevations
        print(fetch_elevations().describe())
        raise SystemExit(0)
    if mode == "site":
        from .site import write
        write()
        raise SystemExit(0)
    if mode == "injuries":
        if os.environ.get("HOOP2VEC_LEAGUE") == "nba":
            from .sources.nba_official import run as injuries_run
        else:
            from .sources.conference_reports import run as injuries_run
        a, _, b = (sys.argv[2] if len(sys.argv) > 2 else "").partition("-")
        injuries_run(int(a), int(b or a))
        raise SystemExit(0)
    if mode == "wpa":
        from .wpa import save_history
        save_history()
        raise SystemExit(0)
    if mode in ("ingest", "shots", "states", "floor"):
        from .ingest import ingest_season
        arg = sys.argv[2] if len(sys.argv) > 2 else ""
        a, _, b = arg.partition("-")
        for s in range(int(a), int(b or a) + 1):
            if mode == "shots":
                ingest_season(s, shots=True)
            elif mode == "states":
                ingest_season(s, states=True)
            elif mode == "floor":
                ingest_season(s, floor=True)
            else:
                ingest_season(s)
        if mode == "floor" and os.environ.get("HOOP2VEC_LEAGUE") == "nba":
            from .config import current_season
            from .sources.nba_pbp import run as nba_run
            nba_run(range(int(a), min(int(b or a), current_season() - 1) + 1))
        raise SystemExit(0)
    if mode == "live":
        from .live import run as live_run
        live_run()
        raise SystemExit(0)
    if mode not in ("daily", "train", "backtest", "all", "publish", "offline"):
        raise SystemExit(__doc__)
    from .pipeline import run
    run(mode)
