# hoop2vec

Basketball ratings and forecasts: men's and women's college, NBA, WNBA. [hoop2vec.net](https://hoop2vec.net)

## Run

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# men's by default; add --womens, --nba, or --wnba
python -m hoop2vec daily       # refresh the season, rebuild site data
python -m hoop2vec live        # same, as games finish
python -m hoop2vec train       # retrain the game models
python -m hoop2vec backtest    # season-ahead backtest
python -m hoop2vec site        # build the pages
```

## Preview

```bash
scripts/site_data.sh pull
python -m hoop2vec site
cd docs && python -m http.server
```

## Where things are

- `hoop2vec/`: pipeline and models
- `docs/`: site
- `overrides/`: hand edits for injuries and the bracket
- `supabase/`: database setup for signing in and the bracket challenge
- `design/`: [betting record](design/market.md), [S3 data](design/s3_data.md)
- `research/`: experiments
- `site-data` branch: site data
- `bets` branch: betting record

## Data

- [ESPN](https://www.espn.com)
- [Bart Torvik](https://barttorvik.com)
- [nba_data](https://github.com/shufinskiy/nba_data)
- [Basketball-Reference](https://www.basketball-reference.com)
- [Sports-Reference](https://www.sports-reference.com/cbb/)
- [Covers](https://www.covers.com)
- [HD Intelligence](https://www.hdintelligence.com)
- NBA injury reports
- [US Cities Database](https://github.com/kelvins/US-Cities-Database)
- [OpenTopoData](https://www.opentopodata.org)
- Ratings Compared page only: [KenPom](https://kenpom.com) (needs `KENPOM_API_KEY`), [Haslametrics](https://haslametrics.com), [TeamRankings](https://www.teamrankings.com), [Silver Bulletin](https://www.natesilver.net)
