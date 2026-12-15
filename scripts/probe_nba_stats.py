"""One-off check: can this machine reach stats.nba.com's tracking tables?"""
import time
import requests

H = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
BASE = "https://stats.nba.com/stats/"
Q = dict(College="", Conference="", Country="", DateFrom="", DateTo="", Division="", DraftPick="", DraftYear="",
         GameScope="", Height="", LastNGames=0, LeagueID="00", Location="", Month=0, OpponentTeamID=0, Outcome="",
         PORound=0, PerMode="Totals", PlayerExperience="", PlayerOrTeam="Player", PlayerPosition="",
         SeasonSegment="", SeasonType="Regular Season", StarterBench="", TeamID=0, VsConference="", VsDivision="",
         Weight="")
tests = [
    ("leaguedashptstats", dict(Q, PtMeasureType="SpeedDistance", Season="2024-25")),
    ("leaguedashptstats", dict(Q, PtMeasureType="Drives", Season="2013-14")),
    ("leaguedashptstats", dict(Q, PtMeasureType="Drives", Season="2024-25", DateFrom="11/01/2024", DateTo="11/01/2024")),
    ("boxscoreplayertrackv3", dict(GameID="0022400100")),
    ("leaguedashptdefend", dict(Q, DefenseCategory="Overall", Season="2024-25")),
]
for ep, params in tests:
    t = time.time()
    try:
        r = requests.get(BASE + ep, params=params, headers=H, timeout=60)
        body = r.text[:300].replace("\n", " ")
        print(f"{ep}: HTTP {r.status_code} in {time.time()-t:.1f}s, {len(r.content)} bytes: {body}")
    except Exception as e:
        print(f"{ep}: FAILED in {time.time()-t:.1f}s: {e!r}")
    time.sleep(2)
