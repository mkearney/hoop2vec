# Do the college conferences' availability reports help?

Seven conferences make their teams say who's out before each conference game: the SEC, ACC, Big 12, Big Ten, Big East,
Atlantic 10, and Missouri Valley. They do it for men's and women's games, and last season's reports are still online.
So we could check them against who played, and then see if they'd have made last season's forecasts better.

## Are they right

There were 4,651 men's rows and 3,798 women's rows in 2025–26. Every one fell on a day the team played. The table counts
the players who got into at least one game that season.

| Last status before the game | Men's, played | Cases | Women's, played | Cases |
|---|---|---|---|---|
| Out | 1.3% | 2,684 | 1.4% | 2,048 |
| Questionable | 59.0% | 393 | 68.8% | 189 |
| Game time decision | 53.6% | 153 | 63.8% | 138 |
| Available | 78.9% | 209 | 91.2% | 137 |

"Questionable" means something different here than on the news site we use for the men's game. There, listed players have
played 38 percent of the time this season. So each source gets its own measured rates.

## Do they help

Models trained on the seasons before 2026 predicted the 2025–26 games twice. The only difference was who we thought
would play: a guess from recently missed games, or the reports. We wrote the rule down before running it
(`research/conference_reports.py`). The reports go in for a league if log loss falls over the games where a team filed one.
Log loss scores the win chances, and lower is better.

| Games with a report | Without | With | Difference | 95 percent interval |
|---|---|---|---|---|
| Women's, 941 | 0.4473 | 0.4434 | −0.0040 | −0.0081 to +0.0001 |
| Men's, 978 | 0.5555 | 0.5552 | −0.0004 | −0.0037 to +0.0030 |

Both pass. The women's gain is large for one input, and its interval just touches zero. The men's result is close to no
change at all: the win chances got slightly better, and the average miss got slightly worse (8.98 to 9.03 points).

A second version also raised the odds for players who'd missed games but weren't on their team's report. Across both
leagues it scored 0.00003 worse, so it stayed out.

There are two limits. This is one season. And the men's test had no other injury list to compare with, because we don't
have last season's.
