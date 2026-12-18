# Coaches, home court, and player values: ideas from COOPER and SBPM

Written 2026-12-18. Men's college only. Code: `hoop2vec/coaching.py`, `hoop2vec/sources/coaches.py`,
`hoop2vec/homecourt.py`, the home-edge state in `hoop2vec/ratings/kalman.py`, `hoop2vec/lineup_values.py`, and
`research/cooper/lineup_values.py`.

Silver Bulletin's college ratings (COOPER, with player ratings called SBPM) do three things our men's model didn't.
They rate coaches and use the rating when a team changes coaches. They give each team its own home-court edge, built
from attendance and altitude. And they weight box-score stats by fitting them to college lineup data. We built our
own version of each and tested it the usual way.

Every number below is from `research/experiment.py`: the season-ahead backtest, 2012 to 2026, where each season is
predicted by models fit only on earlier seasons. Dev seasons are 2012 to 2024 and the holdout is 2025 and 2026. Log
loss is lower when better; each change is compared with the same run without it, on the same games, with a 95
percent interval. For scale, the men's blend sits at 0.5158, and the whole spread between our model and a sharp
closing line is about 0.002.

## Per-team home court

COOPER sets a prior for each team's home edge from attendance and altitude, then lets teams keep part of how much
better they play at home than on the road.

Ours lives inside the dynamic (Kalman) rating. Each team gets a home-edge state next to its offense and defense. In a
home game, the rating's surprise is split between the two teams' offense and defense and the home team's edge, in
proportion to how uncertain each is. Road games don't touch the edge, so a team that plays much better at home than
away builds one up over time. Between seasons the edge keeps 95 percent of its gap from the team's prior. The prior
is 0.3 points per 100 possessions (per side) for each standard deviation of last season's average home crowd, plus
0.5 per 1,000 meters of altitude above the average arena. 2020-21 attendance is skipped, since arenas were empty.
The league-wide edge also drifts slowly with home teams' results, which lets it shrink in eras of smaller crowds.

The edge goes into the dynamic rating's margin, which the linear model and the dynamic rating's own forecast use,
and the network gets it as an input (a team's edge when it's at home, else 0). Attendance comes from ESPN's game
summaries since 2014-15. Elevations come from OpenTopoData at each team's home city (`artifacts/mens/elevation.csv`).
Wyoming sits at 2,196 meters and Air Force at 1,832.

| Version | Dynamic rating (dev) | Linear (dev) | Linear (holdout) |
|---|---|---|---|
| Learned edge, no prior | -0.0003 | -0.0003 | -0.0001 |
| Prior only (attendance and altitude, edge barely learns) | -0.0006 | -0.0004 | -0.0001 |
| Both | -0.0008 | -0.0006 (-0.0009 to -0.0004) | -0.0000 |

With the network, the blend improved by 0.0004 on dev seasons (interval -0.0006 to -0.0001) and moved +0.0001 on
the holdout. The linear model improved in 13 of 15 seasons. An altitude term alone, tested in November, was worth
about 0.0001, so most of the gain comes from crowds and from learning each team's edge.

## Coaches

Sports-Reference's school pages list every coach of every program by season, back to 1950. A coach keeps the same id
at every school. ESPN's API was tried first, but its team-season coach lists only start in 2013-14. The team names
were matched to ours and checked against our win-loss records: 98 percent of team-seasons agree within three games.

A coach's rating is how far that coach's teams finished above or below expectations, at any school, weighted toward
recent seasons and shrunk toward zero when there are few. There are two versions. One measures teams against our
own preseason prior since 2008-09, offense and defense separately, so it only keeps what the roster and program
history miss. The other measures them against a program-only expectation from SRS (last two seasons) back to 1950,
so a coach hired after 15 years elsewhere arrives with a record. The preseason prior then gets a new-coach flag, the
incoming coach's ratings, the coach's experience, and a new coach times last season's rating (a new coach can break
some of the program's carryover). The dynamic rating also starts a new-coach team with more uncertainty, so its
first games move it faster. About 16 percent of teams start a season with a new coach.

| Version | Dynamic rating (dev / holdout) | Linear (dev / holdout) |
|---|---|---|
| All coach inputs in the prior | -0.0001 / -0.0003 | -0.0001 (-0.0003 to +0.0000) / -0.0003 |
| Only the flag and our-prior ratings | -0.0001 / -0.0002 | -0.0001 / -0.0002 |
| Only the flag, SRS ratings, and experience | -0.0001 / -0.0003 | -0.0001 / -0.0003 |
| All, plus extra start uncertainty (8) | -0.0002 / -0.0002 | -0.0002 (-0.0003 to -0.0000) / -0.0002 |
| All, plus extra start uncertainty (15) | -0.0002 / -0.0000 | -0.0002 / -0.0001 |
| All, plus extra start uncertainty (40) | -0.0001 / +0.0004 | -0.0001 / +0.0004 |

The plan also had a new coach's old pace carry over to the new team. Starting a new-coach team's tempo partway
toward the tempo of the coach's last team moved forecast margins by 0.007 points on average and left log loss
unchanged, so it was dropped.

The gain is small but shows up in both periods. Coach ratings are only a little persistent: a coach rated 1 point
above expectations beats the next season's expectation by about 0.2. Most of what a good coach does is already in the
prior through the program's last three seasons and the roster.

## Player values

SBPM weights box-score stats by regressing college lineup results (RAPM) on them. We did that for men's college with
ESPN's play-by-play lineups since 2014-15, matched to T-Rank's player ids, and added play-by-play shot inputs SBPM
doesn't use: attempts at the rim, from mid-range, and from three, unassisted makes, and dunks. The shot inputs raise
the share of RAPM the box model explains from 31 to 34 percent on offense and from 18 to 22 percent on defense.

`research/cooper/lineup_values.py` asks how well each set of player values, known before a season, predicts that
season's lineup results (every five-man stint, opponent-adjusted). The lineup-fitted values with shot inputs beat
T-Rank's box plus/minus in all nine seasons from 2017-18 to 2025-26, explaining 15 percent more of the variance on
average. Raw RAPM did about as well early on and worse lately. Forcing each team's values to add up to its season
rating (SBPM's "whole equals the sum of its parts") made them worse at this.

Better player values didn't make better game forecasts, though. Swapped into returning players' preseason priors:

| Version | Linear (dev / holdout) |
|---|---|
| Lineup values in place of T-Rank's | +0.0012 / +0.0017 |
| Same, but each team's total kept at T-Rank's | +0.0003 / +0.0008 |
| Half lineup values, half T-Rank's | -0.0000 / +0.0001 |

T-Rank's values carry each team's whole season result, which is what the team prior needs most. Lineup values
judge players against teammates better, but the team prior doesn't gain from that. The switch stays off
(`players.PRIOR_LINEUP`).

SBPM's projections also grow taller and high-usage players more, and regress shooting luck. Both are real in our
data: next season, a player beats the usual prior by about 0.05 BPM per inch and 0.04 per usage point, and three-point
shooting above what free throws suggest mostly doesn't repeat. Adding them cut the player-prior error from 2.51 to
2.46 BPM. Game forecasts improved by 0.0002 on dev seasons and got worse by 0.0003 on the holdout, so that switch
stays off too (`players.PRIOR_GROWTH`). Earlier tests of transfer and recruiting refinements ended the same way:
team ratings learn from games within weeks, so a better guess about individual players fades fast.

## What ships

The site's men's player values switch to the lineup-fitted ones (`players.display_values`), since they describe
players better. Each player's prior is updated by this season's minutes at the lineup-fitted value instead of box
plus/minus, with the same prior weight, and centered so 0 is the minute-weighted average player. This season's box
weights come from the three completed seasons before it. Career lines use the same values from 2014-15 on
(`history/mens/lineup_values.parquet`). Game forecasts, roster ratings, and availability keep box plus/minus.

Per-team home court and coaches (prior inputs and extra start uncertainty) go into the forecasts, with the settings
in `artifacts/mens/rating_params.json`. Together, against the same runs without either:

| Model | Dev (2012-2024) | Holdout (2025-2026) |
|---|---|---|
| Dynamic rating | -0.0010 (-0.0014 to -0.0007) | -0.0004 |
| Linear | -0.0008 (-0.0011 to -0.0005) | -0.0003 |
| Network | -0.0005 | -0.0001 |
| Blend | -0.0006 (-0.0009 to -0.0003) | -0.0001 |

The production backtest (`python -m hoop2vec all --mens`, three networks per season) was run against main's code on
the same data and compared game by game. The blend's log loss over all 81,758 games went from 0.5158 to 0.5153
(-0.0005, interval -0.0008 to -0.0002), and it improved in 12 of 15 seasons. On the 2025 and 2026 holdout it moved
-0.0001 (interval -0.0008 to +0.0006). RMSE fell by 0.013 points. On games with a closing line, log loss went from
0.5258 to 0.5254. The share of winners picked fell from 73.6 to 73.5 percent.

## Reproducing

The play-by-play tables live in the Actions data cache; `.github/workflows/mens-export.yml` copies them into an
artifact for a local run. The coach list is in `history/mens/coaches.parquet` (`python -m hoop2vec coaches` rebuilds
it in about 40 minutes at Sports-Reference's crawl limit; the raw pages are in S3). `python -m hoop2vec elevation`
rebuilds the elevations.

    python research/experiment.py ship --nets 0
    python research/experiment.py none --nets 0 --param hv=0 --param coach_var=0 --set features.COACHING=0 --baseline ship
    python research/experiment.py no_home --nets 0 --param hv=0 --baseline ship
    python research/experiment.py no_coach --nets 0 --param coach_var=0 --set features.COACHING=0 --baseline ship
    python research/experiment.py lineup --nets 0 --set players.PRIOR_LINEUP=1 --baseline ship
    python research/experiment.py growth --nets 0 --set players.PRIOR_GROWTH=1 --baseline ship
    python research/cooper/lineup_values.py OUT_DIR
