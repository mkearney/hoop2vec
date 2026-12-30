import numpy as np
import pandas as pd


def test_womens_ncaa_rounds_all_note_formats():
    from hoop2vec.games import WNCAA_RE, _womens_round
    cases = {
        "NCAA Women's Championship - Regional 4 in Spokane - 1st Round": 1,
        "NCAA Women's Championship - Regional 3 in Birmingham - First Four": 0,
        "NCAA WOMEN'S CHAMPIONSHIP PRES. BY CAPITAL ONE - ALBANY REGION - 2nd ROUND": 2,
        "NCAA Women's Championship pres. by Capital One - Alamo Region - Semifinal": 3,   # 2021 bubble naming
        "NCAA Women's Championship pres. by Capital One - Alamo Region - Final": 4,
        "NCAA Women's Basketball Championship - Regional 1 in Albany - Elite 8": 4,
        "NCAA Women's Championship - Final Four": 5,
        "NCAA Women's Championship - National Championship": 6,
    }
    for note, rnd in cases.items():
        assert WNCAA_RE.search(note), note
        assert _womens_round(note.upper()) == rnd, note
    # conference tournaments and early-season events are not the NCAA tournament
    for note in ("ATLANTIC 10 WOMEN'S CHAMPIONSHIP - QUARTERFINAL", "Baha Mar Women's Championship - Championship Game"):
        assert not WNCAA_RE.search(note)


def test_height_shift_keeps_team_totals():
    from hoop2vec.espn_data import _height_neutralize
    rng = np.random.default_rng(0)
    rows = []
    for g in range(60):
        for team in ("A", "B"):
            for p in range(8):
                rows.append({"season": 2026, "muid": f"g{g}", "team": team, "athlete_id": f"{team}{p}",
                             "min": 25.0 if p < 5 else 5.0, "inches": 66 + 2 * p + (np.nan if p == 7 else 0)})
    pb = pd.DataFrame(rows)
    pb["obpm"] = 0.6 * (pb["inches"].fillna(70) - 72) + rng.normal(0, 2, len(pb))  # value tied to height
    pb["dbpm"] = rng.normal(0, 2, len(pb))
    tot = lambda d: (d["obpm"] * d["min"]).groupby([d["muid"], d["team"]]).sum()
    before = tot(pb)
    gam = _height_neutralize(pb)
    assert gam["obpm"] > 0                                        # credit moves away from height
    assert np.allclose(before.to_numpy(), tot(pb).to_numpy())     # each team-game total is unchanged
    assert np.allclose(pb["bpm"], pb["obpm"] + pb["dbpm"])


def _height_rows(seasons, rng, slope=0.6):
    rows = []
    for s in seasons:
        for g in range(60):
            for team in ("A", "B"):
                for p in range(8):
                    rows.append({"season": s, "muid": f"{s}g{g}", "team": team, "athlete_id": f"{s}{team}{p}",
                                 "min": 25.0 if p < 5 else 5.0, "inches": 66 + 2 * p})
    pb = pd.DataFrame(rows)
    pb["obpm"] = slope * (pb["inches"] - 72) + rng.normal(0, 2, len(pb))
    pb["dbpm"] = rng.normal(0, 2, len(pb))
    return pb


def test_height_shift_is_season_ahead(monkeypatch):
    """A season's shift is fit on earlier seasons only: changing a later season leaves earlier values alone."""
    from hoop2vec import espn_data as E
    monkeypatch.setattr(E, "BOX_SEASON_AHEAD", True)
    a = _height_rows([2021, 2022, 2023], np.random.default_rng(1))
    b = a.copy()
    later = b["season"] == 2023
    b.loc[later, "obpm"] = 3.0 * (b.loc[later, "inches"] - 72)    # a very different last season
    E._height_neutralize(a)
    E._height_neutralize(b)
    early = (a["season"] < 2023).to_numpy()
    assert np.allclose(a.loc[early, "obpm"], b.loc[early, "obpm"])
    monkeypatch.setattr(E, "BOX_SEASON_AHEAD", False)               # one pooled fit: the last season leaks back
    a2, b2 = _height_rows([2021, 2022, 2023], np.random.default_rng(1)), None
    b2 = a2.copy()
    b2.loc[later, "obpm"] = 3.0 * (b2.loc[later, "inches"] - 72)
    E._height_neutralize(a2)
    E._height_neutralize(b2)
    assert not np.allclose(a2.loc[early, "obpm"], b2.loc[early, "obpm"])


def test_box_fit_rows(monkeypatch):
    from hoop2vec import espn_data as E
    s = np.array([2020, 2020, 2021, 2022])
    monkeypatch.setattr(E, "BOX_SEASON_AHEAD", True)
    assert E._fit_rows(s, 2020).tolist() == [True, True, False, False]   # first season: its own (training only)
    assert E._fit_rows(s, 2022).tolist() == [True, True, True, False]    # later ones: earlier seasons only
    monkeypatch.setattr(E, "BOX_SEASON_AHEAD", False)
    assert E._fit_rows(s, 2020).all()


def test_site_pages(tmp_path, monkeypatch):
    import json

    from hoop2vec import share, site
    monkeypatch.setattr(site, "SITE_ROOT", tmp_path)
    monkeypatch.setattr(share, "SITE_ROOT", tmp_path)
    d = tmp_path / "nba" / "data"
    d.mkdir(parents=True)
    (d / "ratings.json").write_text(json.dumps({"updated": "2026-11-25 17:25 UTC", "teams": [
        {"rank": i + 1, "team": t, "power": 7.0 - i, "logo": None} for i, t in enumerate(["Spurs", "Celtics", "Rockets"])]}))
    (d / "playoffs.json").write_text(json.dumps({"phase": "regular", "teams": [{"team": "Celtics", "p_title": 0.2},
                                                                              {"team": "Spurs", "p_title": 0.1}]}))
    site.write()
    nba = (tmp_path / "nba" / "index.html").read_text()
    import hashlib
    v = hashlib.sha1((tmp_path / "nba" / "share.png").read_bytes()).hexdigest()[:10]
    assert f'property="og:image" content="https://hoop2vec.net/nba/share.png?v={v}"' in nba  # versioned by its bytes
    assert 'property="og:updated_time" content="2026-11-25T17:25:00Z"' in nba
    assert "No. 1 today: Spurs. Title favorite: Celtics (20%)." in nba and 'name="twitter:card" content="summary_large_image"' in nba
    assert (tmp_path / "nba" / "share.png").exists() and (tmp_path / "share.png").exists()
    import re
    ld = json.loads(re.search(r'<script type="application/ld\+json" id="ld">(.*?)</script>', nba).group(1))
    page = next(x for x in ld["@graph"] if x["@type"] == "WebPage")
    assert page["dateModified"] == "2026-11-25T17:25:00Z" and page["about"]["name"] == "National Basketball Association"
    assert [x["item"]["name"] for x in page["mainEntity"]["itemListElement"]] == ["Spurs", "Celtics", "Rockets"]
    from PIL import Image
    assert Image.open(tmp_path / "nba" / "share.png").size == (1200, 630)
    home = (tmp_path / "index.html").read_text()
    assert 'rel="canonical" href="https://hoop2vec.net/"' in home and "<li>Spurs, +7.0</li>" in home
    for lg in ("mens", "womens", "nba", "wnba"):
        assert f'href="/{lg}/"' in home
        page = (tmp_path / lg / "index.html").read_text()
        assert f'data-league="{lg}"' in page and '"/assets/app.js' in page
        assert all(f'href="/{o}/"' in page for o in ("mens", "womens", "nba", "wnba"))
        pro = lg in ("nba", "wnba")
        assert (f'href="/{lg}/playoffs/"' in page) == pro and (f'href="/{lg}/prospects/"' in page) != pro
        assert (f'href="/{lg}/bracket/"' in page) != pro
        # each view has a page of its own at its address, with its own canonical URL
        for v in ("players", "games", "method", *(("playoffs",) if pro else ("prospects", "bracket"))):
            pg = (tmp_path / lg / v / "index.html").read_text()
            assert f'rel="canonical" href="https://hoop2vec.net/{lg}/{v}/"' in pg and f'data-league="{lg}"' in pg
        assert not (tmp_path / lg / ("bracket" if pro else "playoffs")).exists()
    fallback = (tmp_path / "404.html").read_text()
    assert 'content="noindex"' in fallback and 'rel="canonical"' not in fallback


def test_team_pages(tmp_path, monkeypatch):
    import json

    from hoop2vec import share, site
    monkeypatch.setattr(site, "SITE_ROOT", tmp_path)
    monkeypatch.setattr(share, "SITE_ROOT", tmp_path)
    d = tmp_path / "mens" / "data"
    d.mkdir(parents=True)
    (d / "ratings.json").write_text(json.dumps({"updated": "2026-11-28 15:23 UTC", "teams": [
        {"rank": 1, "team": "Illinois", "slug": "illinois", "power": 41.1, "wins": 7, "losses": 1, "conf": "B10",
         "eff_o": 132.9, "eff_o_rank": 1.0, "eff_d": 94.6, "eff_d_rank": 15.0},
        {"rank": 2, "team": "Texas A&M", "slug": "texas-a-m", "power": -3.0}]}))
    stale = tmp_path / "mens" / "team" / "gone" / "index.html"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    slugs = site.write_team_pages()
    assert slugs["mens"] == ["illinois", "texas-a-m"] and not stale.exists()
    page = (tmp_path / "mens" / "team" / "illinois" / "index.html").read_text()
    assert 'rel="canonical" href="https://hoop2vec.net/mens/team/illinois/"' in page
    assert '"/assets/app.js' in page and "<td>132.9 (#1)</td>" in page and "#1 in Division I" in page
    assert "Texas A&amp;M" in (tmp_path / "mens" / "team" / "texas-a-m" / "index.html").read_text()
    from PIL import Image
    img = tmp_path / "mens" / "team" / "illinois" / "share.png"
    assert Image.open(img).size == (1200, 630)                    # each team page gets its own card
    assert f'content="https://hoop2vec.net/mens/team/illinois/share.png?v={share.version(img)}"' in page
    assert 'name="twitter:card" content="summary_large_image"' in page
    site.write_crawl_files({}, slugs)
    assert "<loc>https://hoop2vec.net/mens/team/texas-a-m/</loc>" in (tmp_path / "sitemap.xml").read_text()
    from urllib.robotparser import RobotFileParser
    robots = RobotFileParser()
    robots.parse((tmp_path / "robots.txt").read_text().splitlines())
    assert not any(robots.can_fetch(b, "https://hoop2vec.net/") for b in ("GPTBot", "CCBot", "PetalBot"))
    assert all(robots.can_fetch(b, "https://hoop2vec.net/") for b in ("Googlebot", "bingbot", "Applebot", "Twitterbot", "Claude-SearchBot"))
