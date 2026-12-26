# hoop2vec

Power ratings, game forecasts, player values, and team styles for men's and women's college basketball, the NBA, and
the WNBA. The college sites add draft prospects and NCAA bracket odds. The pro sites add playoff odds. NBA games and
the biggest college games get live pages with win probability after every play. The site is
[hoop2vec.net](https://hoop2vec.net). It's free, has no ads, and everything that runs it is in this repository.

Ratings update a few minutes after each game ends and are rebuilt from scratch every morning. Every forecast uses
only what was known before tip-off, and the models are graded on seasons they never saw.

## How it works

Each team gets an adjusted efficiency rating, an Elo rating, and a dynamic (Kalman) rating that starts each season
from its roster. Each player gets a point-in-time value: box plus/minus in college, and a box model fitted to lineup
RAPM in the pros. The NBA, the WNBA, and women's college add play credit, which is what a player's plays were worth in
points. NBA values also get credit for what a player's lineups did beyond that, pulled hard toward zero. Roster strength
is the minute-weighted sum, minus whoever is likely to sit. In the NBA, the minutes are the ones each player is expected
to get tonight, based on recent games and injury reports (`research/lineup_rating.md`). Elsewhere they're the season's.

Win probability added (WPA) is a second player number, in wins. It adds up how much each player moved the team's
chance to win, from the plays they made and from what happened while they were on the floor. Every game is scored as if
it started even, and a ridge regression on lineups takes out teammates, so playing for a good team doesn't raise it.
The play credit in player values is its credit for plays, counted in points. `research/wpa.md` has the tests.

A linear model and a matchup neural network turn all of that into a predicted margin and a win probability. Power is
a team's average predicted margin against strong opposition on a neutral floor. Bracket odds are exact, round by
round. Pro playoff odds come from playing out the season 10,000 times.

The bracket's Upsets mode picks a bracket in two steps per round. First, past tournaments set how many upsets to pick
(a win by a team seeded two or more lines worse). `hoop2vec/upsets.py` fits a strength value for each seed line from
every tournament since 2008 in ESPN's game data, and `python -m hoop2vec upsets` rebuilds them. Then the game model picks
which games. A level slider sets how unusual a year to plan for, and five versions show different draws.

The site's Method page has a card for every model, with its version, how it was tested, and how it did. The text and
change logs live in `hoop2vec/model_cards.py`, and the numbers come from the stored backtests. To change a model, add
a line to its change log. `tests/test_model_cards.py` checks the cards against the backtests. `research/` has the
experiments.

## Live games

Every NBA game has its own page with the score, win probability through the game, the biggest swings, team and
player numbers, and every play. Men's and women's college games get the same page when either team is in the top 25
by Power going into the game, and so does every conference tournament and NCAA tournament game. The pipeline decides
which games qualify (`live_events` in `hoop2vec/pipeline.py`) and gives only those an ESPN id in the site data. The
reader's browser polls ESPN's live game feed every 20 seconds while the game is on. No server is involved, so there's
nothing to scale on a busy night. The Games page cards update the same way, from the scoreboard feed. The WNBA
doesn't have game pages yet.

Win probability comes from the site's own model. It's a gradient-boosted classifier (scikit-learn's
HistGradientBoosting) on the score, the time left, who has the ball, home court, and the pregame forecast. Two inputs
combine these the way a simple model of a basketball game would: the margin the home team can expect at the end,
divided by the square root of the time left, and the ball's worth on the same scale. Monotonic constraints keep it
sensible: a bigger lead, a better forecast, or the ball can only help.

Each league has its own model, since the clock and the rules differ. The men's college game has two 20-minute
halves, the women's has four 10-minute quarters, and the NBA has four 12-minute quarters. In the NBA the rules say who
gets the ball at the start of each quarter. College uses a possession arrow that held balls also turn, so a college
period starts with nobody's ball until its first play.

It learns from game states. The play-by-play ingest keeps the score, the clock, and who has the ball after every
moment of every game (`game_states` in `hoop2vec/sources/pbp.py`). `hoop2vec/winprob.py` trains on every game with
play-by-play and a season-ahead pregame forecast: NBA seasons since 2012, men's since 2015, and women's since 2022.
Each game is paired with its forecast from the season-ahead backtest. The model is exported as plain decision trees in
`artifacts/<league>/live_model.json`. `docs/assets/js/live.js` builds the same states from the live feed and walks the trees.
`tests/test_winprob.py` checks the state rules and that the exported trees match the fitted model.

In a season-ahead backtest from 2016 to 2026 (4,474,612 moments in 14,041 games), the NBA model's log loss is 0.460
per moment. A coin flip scores 0.693. Holding the pregame forecast all game scores 0.609, and the same model without
the forecast scores 0.493. The forecast matters most early: in the first quarter the model scores 0.589, against
0.609 for the forecast alone and 0.653 without it. Its stated chances are off by 0.4 percentage points on average.

The men's model, graded from 2019 to 2026 (9,017,754 moments in 40,823 games), scores 0.384. The pregame forecast
alone scores 0.522, and the model without it scores 0.439. In the first half it scores 0.470, against 0.520 for the
forecast alone and 0.559 without it. Its stated chances are off by 0.2 percentage points on average.

The women's model, graded from 2024 to 2026 (3,903,242 moments in 16,251 games), scores 0.323. The pregame forecast
alone scores 0.450, and the model without it scores 0.395. In the first quarter it scores 0.427, against 0.448 for
the forecast alone. Its stated chances are off by 0.3 percentage points on average. College games are more lopsided
than NBA games, so every score is lower.

## How it does

Season-ahead backtests: each season is predicted by models trained only on earlier seasons. Log loss scores each
win probability, and confident misses cost the most. Lower is better:

| | All games | hoop2vec, games with a line | Sportsbook line, same games |
|---|---|---|---|
| Men's, 2012 to 2026 | 0.5143 | 0.5424 | 0.5410 |
| Women's, 2022 to 2026 | 0.4558 | 0.3864 | 0.3956 |
| NBA, 2012 to 2026 | 0.6031 | 0.5861 | 0.5823 |
| WNBA, 2012 to 2025 | 0.6097 | | |

A sharp sportsbook still beats it in the men's game and the NBA. On 65,392 men's games since 2015, it beats T-Rank's
stored pre-game odds in all 12 seasons (0.5187 against 0.5275).

`tests/test_leakage.py` checks that no input knows about a later game. It builds a small made-up league twice, once with
the later games taken out, and every input has to match. `research/model_review.md` has the same check on real data. It
also covers missing data, outliers, and overfitting. `research/player_review.md` does the same for player ratings and the
draft models.

## Data

Men's college games, box scores, and player stats come from [barttorvik.com](https://barttorvik.com).
Its T-Rank pre-game odds are a benchmark, never an input. ESPN's public API covers the women's game and the pros. It
also supplies women's recruiting ranks, play-by-play, lineups, shot locations, standings, closing lines, the bracket, and
the newest men's games.
Completed NBA seasons use the league's own play-by-play, from the public
[nba_data](https://github.com/shufinskiy/nba_data) archive. ESPN's is missing plays, and its box scores are blank for
every Bulls and Pelicans game from 2012–13 to 2017–18. In the pros, ESPN's team rosters move a traded player to the new
team the day of the deal. Box scores that don't add up to the final score are fixed before anything reads them
(`hoop2vec/boxes.py`).
[Basketball-Reference](https://www.basketball-reference.com) has NBA and WNBA careers and drafts. Men's college
injury reports come from Covers.com. A listing there ends once the player gets back on the floor, because the page can
go days without an update. Seven conferences (the SEC, ACC, Big 12, Big Ten, Big East, Atlantic 10, and Missouri Valley)
also make their teams report who's out before each conference game, men's and women's. Those reports come from
[HD Intelligence](https://www.hdintelligence.com)'s public pages, and they win when the two lists disagree. The archive
starts with 2025–26 (`python -m hoop2vec injuries 2026 --womens`), and `research/conference_reports.md` has the test
results. The NBA uses the league's official injury reports, with ESPN's list behind them. Past seasons
from 2021–22 on take the last report posted at least 30 minutes before each tip-off (`python -m hoop2vec injuries
2022-2026 --nba`). The [US Cities Database](https://github.com/kelvins/US-Cities-Database)
gives coordinates for travel distance, and [OpenTopoData](https://www.opentopodata.org) gives each men's team's
altitude for home court. Men's head coaches back to 1950 come from
[Sports-Reference](https://www.sports-reference.com/cbb/)'s school pages (`python -m hoop2vec coaches`).

The men's Ratings Compared page puts Power next to six other sites' ratings, pulled once a day by
`hoop2vec/compare.py`. They are [KenPom](https://kenpom.com), T-Rank, ESPN's BPI, [Haslametrics](https://haslametrics.com),
[TeamRankings](https://www.teamrankings.com)' predictive ratings, and [Silver Bulletin](https://www.natesilver.net)'s
COOPER. KenPom comes from its paid API, so it shows up only when a key is set in the `KENPOM_API_KEY` repository
secret. COOPER's full table is for subscribers, so the page shows only its free top 25. None of them feeds the models.
EvanMiya isn't there because it builds its tables in the browser. Each site uses its own scale, so the page places
every site by rank on Power's scale: a site's fifth-best team sits at Power's fifth-best value.

Requests identify themselves as `hoop2vec-research/1.0`. Calls to barttorvik.com and teamrankings.com are at least 10
seconds apart, as their robots.txt files ask, and calls to sports-reference.com at least 6.

## Running it

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python -m hoop2vec daily       # refresh the season and rebuild the site data
python -m hoop2vec live        # the same, as games finish and before pro games start
python -m hoop2vec train       # retrain the game models (and, NBA, in-game win probability)
python -m hoop2vec backtest    # season-ahead backtest of every model
python -m hoop2vec site        # page shells, team pages, and crawl files
python -m hoop2vec states 2012-2026 --nba   # game states for in-game win probability (once; train fetches any missing)
```

Add `--womens`, `--nba`, or `--wnba` for the other leagues (men's is the default). Hand edits for injuries and the
bracket go in `overrides/<league>/`.

Big downloads get a copy in our own S3 bucket, so a backfill reads from there before asking the source again.
`scripts/s3_data.sh pull` and `push` do the copying, and `design/s3_data.md` has the details.

Every live check also saves the betting lines and our published forecasts for all six leagues (basketball here,
football from hike2vec) to the same bucket. It also logs each status change on the NBA, WNBA, and NFL injury lists, with
the time we first saw it. `design/market.md` explains what's in both and how to use them.

The same check keeps a public record of simulated bets, with no money involved. A small edge model
(`hoop2vec/edge.py`) estimates how often our side of a line wins, from the gap between our forecast and the line. The
game models never see a line. `hoop2vec/bets.py` saves a pick for each game before it starts, flags the ones the edge
model expects to make money, and grades them. The record lives on the `bets` branch, one commit per change, and the
site shows it at `/bets/`. `design/market.md` has the rules.

Each league's Track record tab reads the same picks. It compares the forecast we locked about 12 hours before each
game with the line posted at that moment. It shows how often ours was closer to the final margin, the average miss for
each, and our side against the spread. A model update can't change a past result, because the picks are never
edited. `bets.py` writes the summary to `track.json` on the `bets` branch, and hike2vec's tab reads the football
leagues from the same file.

Site data changes several times a day, so it lives on the `site-data` branch instead of `main`. To preview locally,
run `scripts/site_data.sh pull`, then `python -m hoop2vec site`, then `cd docs && python -m http.server`.

GitHub Actions handles the rest (`.github/workflows/`): the morning refresh, live updates every 10 minutes, a monthly
retrain, tests, a browser smoke test, and the Pages deploy. A live update runs when games finish. NBA and WNBA forecasts
also refresh about 75 and 35 minutes before tip-off, and when a team's injury list changes in the 3 hours before a game.
College games with conference reports refresh about 85 and 45 minutes before tip-off, once the last report is out.

## Origin

I've built college basketball models for more than a decade. hoop2vec is where that work landed: a final push with
Claude Code scaled the ideas to four leagues and put a real front end on them.
