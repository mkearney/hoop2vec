# hoop2vec

Power ratings, game forecasts, player values, and team styles for men's and women's college basketball, the NBA, and
the WNBA. The college sites add draft prospects and NCAA bracket odds. The pro sites add playoff odds. The site is
[hoop2vec.net](https://hoop2vec.net). It's free, has no ads, and everything that runs it is in this repository.

Ratings update a few minutes after each game ends and are rebuilt from scratch every morning. Every forecast uses
only what was known before tip-off, and the models are graded on seasons they never saw.

## How it works

Each team gets an adjusted efficiency rating, an Elo rating, and a dynamic (Kalman) rating that starts each season
from its roster. Each player gets a point-in-time value: box plus/minus in college, and a box model fitted to lineup
RAPM in the pros. Roster strength is the minute-weighted sum, minus whoever is likely to sit.

A linear model and a matchup neural network turn all of that into a predicted margin and a win probability. Power is
a team's average predicted margin against strong opposition on a neutral floor. Bracket odds are exact, round by
round. Pro playoff odds come from playing out the season 10,000 times.

The site's Method page has a card for every model, with its version, how it was tested, and how it did. The text and
change logs live in `hoop2vec/model_cards.py`, and the numbers come from the stored backtests. To change a model, add
a line to its change log. `tests/test_model_cards.py` checks the cards against the backtests. `research/` has the
experiments.

## How it does

Season-ahead backtests: each season is predicted by models trained only on earlier seasons. Log loss scores each
win probability, and confident misses cost the most. Lower is better:

| | All games | hoop2vec, games with a line | Sportsbook line, same games |
|---|---|---|---|
| Men's, 2012 to 2026 | 0.5160 | 0.5446 | 0.5422 |
| Women's, 2022 to 2026 | 0.4592 | 0.3890 | 0.3956 |
| NBA, 2012 to 2026 | 0.6092 | 0.5965 | 0.5812 |
| WNBA | 0.6141 | | |

A sharp sportsbook still beats it in the men's game and the NBA. On 65,392 men's games since 2015, it beats T-Rank's
stored pre-game odds in all 12 seasons (0.5203 against 0.5275).

## Data

Men's college games, box scores, player stats, and draft picks come from [barttorvik.com](https://barttorvik.com).
Its T-Rank pre-game odds are a benchmark, never an input. ESPN's public API covers the women's game and the pros. It
also supplies play-by-play, lineups, shot locations, standings, closing lines, the bracket, and the newest men's games.
[Basketball-Reference](https://www.basketball-reference.com) has NBA and WNBA careers and WNBA drafts. Men's college
injury reports come from Covers.com and Rotowire. The [US Cities Database](https://github.com/kelvins/US-Cities-Database)
gives coordinates for travel distance.

Requests identify themselves as `hoop2vec-research/1.0`. Calls to barttorvik.com are at least 10 seconds apart, as
its robots.txt asks.

## Running it

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python -m hoop2vec daily       # refresh the season and rebuild the site data
python -m hoop2vec live        # the same, as games finish
python -m hoop2vec train       # retrain the game models
python -m hoop2vec backtest    # season-ahead backtest of every model
python -m hoop2vec site        # page shells, team pages, and crawl files
```

Add `--womens`, `--nba`, or `--wnba` for the other leagues (men's is the default). Hand edits for injuries and the
bracket go in `overrides/<league>/`.

Site data changes several times a day, so it lives on the `site-data` branch instead of `main`. To preview locally,
run `scripts/site_data.sh pull`, then `python -m hoop2vec site`, then `cd docs && python -m http.server`.

GitHub Actions handles the rest (`.github/workflows/`): the morning refresh, live updates every 10 minutes, a monthly
retrain, tests, a browser smoke test, and the Pages deploy.

## Origin

I've built college basketball models for more than a decade. hoop2vec is where that work landed: a final push with
Claude Code scaled the ideas to four leagues and put a real front end on them.
