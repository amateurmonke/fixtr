"""
EPL scraper — uses the official Fantasy Premier League public API.

Bootstrap: https://fantasy.premierleague.com/api/bootstrap-static/   (teams, gameweeks)
Fixtures:  https://fantasy.premierleague.com/api/fixtures/           (all 380 fixtures w/ gameweek + scores)
"""
import logging

import requests

from scrapers.football_data import fetch_season
from simulator.epl_model import canon

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FIXTURES_URL  = "https://fantasy.premierleague.com/api/fixtures/"


def _get_json(url):
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.json()


def scrape_epl():
    boot = _get_json(BOOTSTRAP_URL)
    raw  = _get_json(FIXTURES_URL)

    if not isinstance(boot, dict) or "teams" not in boot:
        raise ValueError("FPL bootstrap response missing 'teams'.")
    if not isinstance(raw, list):
        raise ValueError("FPL fixtures response was not a list.")

    team_by_id    = {t["id"]: t["name"]       for t in boot["teams"]}
    short_by_name = {t["name"]: t["short_name"] for t in boot["teams"]}
    if len(team_by_id) != 20:
        raise ValueError(f"FPL bootstrap returned {len(team_by_id)} teams, expected 20.")

    fixtures = []
    for f in raw:
        hid = f.get("team_h")
        aid = f.get("team_a")
        home = team_by_id.get(hid)
        away = team_by_id.get(aid)
        if not home or not away:
            continue

        played = bool(f.get("finished"))
        kick   = f.get("kickoff_time") or ""
        date   = kick[:10] if kick else ""

        fix = {
            "id":     f"epl_{f['id']}",
            "home":   home,
            "away":   away,
            "date":   date,
            "week":   f.get("event"),
            "played": played,
        }
        if played:
            hs = f.get("team_h_score")
            as_ = f.get("team_a_score")
            if hs is not None and as_ is not None:
                fix["home_score"] = int(hs)
                fix["away_score"] = int(as_)
                if hs > as_:   fix["result"] = "H"
                elif as_ > hs: fix["result"] = "A"
                else:          fix["result"] = "D"
        fixtures.append(fix)

    fixtures.sort(key=lambda f: ((f.get("week") or 0), f.get("date") or ""))
    _attach_closing_odds(fixtures)

    standings = _compute_standings(fixtures, list(team_by_id.values()), short_by_name)

    played_n = sum(1 for f in fixtures if f["played"])
    logger.info("[EPL] FPL: %d fixtures (%d played) across %d teams",
                len(fixtures), played_n, len(team_by_id))

    return {"standings": standings, "fixtures": fixtures}


def _attach_closing_odds(fixtures):
    """
    Add football-data.co.uk's closing odds ([home, draw, away]) to played
    fixtures; the model reads them as the market's view of each side.  Matched
    on the home/away pairing, which occurs once a season.  Missing odds are
    fine: those matches count on their result alone.
    """
    dates = [f["date"] for f in fixtures if f.get("date")]
    if not dates:
        return
    start_year = int(min(dates)[:4])
    try:
        rows = fetch_season("E0", start_year, timeout=10)
    except Exception as exc:  # network or format problem: results-only for this season
        logger.warning("[EPL] closing odds unavailable (%s); rating on results only", exc)
        return
    odds = {(canon(r["home"]), canon(r["away"])): [r["odds_h"], r["odds_d"], r["odds_a"]]
            for r in rows if r["odds_src"]}
    matched = 0
    for f in fixtures:
        o = odds.get((canon(f["home"]), canon(f["away"]))) if f.get("played") else None
        if o:
            f["odds"] = [float(x) for x in o]
            matched += 1
    played = sum(1 for f in fixtures if f.get("played"))
    logger.info("[EPL] closing odds for %d of %d played fixtures", matched, played)


def _compute_standings(fixtures, team_names, short_by_name=None):
    short_by_name = short_by_name or {}
    table = {
        name: {
            "team": name,
            "short": short_by_name.get(name, name[:3].upper()),
            "played": 0, "won": 0, "drawn": 0, "lost": 0,
            "gf": 0, "ga": 0, "gd": 0, "points": 0,
            "form": [],
        }
        for name in team_names
    }

    chronological = sorted(
        (f for f in fixtures if f.get("played")),
        key=lambda f: f.get("date") or "",
    )

    for f in chronological:
        hs = f.get("home_score")
        as_ = f.get("away_score")
        if hs is None or as_ is None:
            continue
        h = table[f["home"]]
        a = table[f["away"]]
        h["played"] += 1; a["played"] += 1
        h["gf"] += hs; h["ga"] += as_; h["gd"] += hs - as_
        a["gf"] += as_; a["ga"] += hs; a["gd"] += as_ - hs
        if hs > as_:
            h["points"] += 3; h["won"] += 1;  a["lost"] += 1
            h["form"].append("W"); a["form"].append("L")
        elif as_ > hs:
            a["points"] += 3; a["won"] += 1;  h["lost"] += 1
            a["form"].append("W"); h["form"].append("L")
        else:
            h["points"] += 1; a["points"] += 1
            h["drawn"] += 1;  a["drawn"] += 1
            h["form"].append("D"); a["form"].append("D")

    for t in table.values():
        t["form"] = t["form"][-5:]

    standings = sorted(
        table.values(),
        key=lambda s: (-s["points"], -s["gd"], -s["gf"], s["team"]),
    )
    for i, s in enumerate(standings):
        s["position"] = i + 1
    return standings
