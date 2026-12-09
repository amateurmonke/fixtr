"""
Download the historical data the EPL model and its backtest use.

  data/history/epl_results.csv      every Premier League match from 2013-14 to the last
                                    completed season: date, teams, score and bookmaker
                                    odds (football-data.co.uk). The app fits its model on
                                    this plus the live season from FPL.
  data/history/championship_results.csv
                                    the same for the Championship from 2012-13, used to
                                    give newly promoted sides a starting rating.
  backtest/data/fpl_teams/*.csv     FPL's pre-season squad ratings per season (vaastav
                                    archive, 2019-20 on), used by the backtest only.
                                    The archive overwrites each season's file as FPL
                                    updates its ratings, so the current file holds
                                    END-of-season values; we fetch the file as of its
                                    first commit (July/August, before kick-off).

Run from the project root:   python backtest/fetch_history.py
"""
import csv
import os
import sys

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scrapers.football_data import FIELDS, HEADERS, fetch_season, season_label  # noqa: E402

FPL_DIR = os.path.join(ROOT, "backtest", "data", "fpl_teams")
LAST_COMPLETE = 2025         # 2025-26
DIVISIONS = {
    # division: (output file, first season, matches per season)
    "E0": (os.path.join(ROOT, "data", "history", "epl_results.csv"), 2013, 380),
    "E1": (os.path.join(ROOT, "data", "history", "championship_results.csv"), 2012, 552),
}
FPL_COMMITS_URL = "https://api.github.com/repos/vaastav/Fantasy-Premier-League/commits"
FPL_RAW_URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/{sha}/data/{season}/teams.csv"


def fetch_results(division):
    path, first, per_season = DIVISIONS[division]
    out = []
    for y in range(first, LAST_COMPLETE + 1):
        rows = fetch_season(division, y, timeout=30)
        if len(rows) != per_season:
            sys.exit(f"{division} {season_label(y)}: expected {per_season} matches, got {len(rows)}")
        print(f"  {division} {season_label(y)}: {len(rows)} matches")
        out += rows
    out.sort(key=lambda r: (r["date"], r["home"]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"wrote {len(out)} matches -> {os.path.relpath(path, ROOT)}")


def fetch_fpl_ratings():
    os.makedirs(FPL_DIR, exist_ok=True)
    for y in range(2019, LAST_COMPLETE + 1):
        season = season_label(y)
        resp = requests.get(FPL_COMMITS_URL, headers=HEADERS, timeout=30,
                            params={"path": f"data/{season}/teams.csv", "per_page": 100})
        resp.raise_for_status()
        first = min(resp.json(), key=lambda c: c["commit"]["committer"]["date"])
        resp = requests.get(FPL_RAW_URL.format(sha=first["sha"], season=season), headers=HEADERS, timeout=30)
        resp.raise_for_status()
        with open(os.path.join(FPL_DIR, f"{season}.csv"), "w", newline="") as fh:
            fh.write(resp.text)
        print(f"  FPL ratings {season} as of {first['commit']['committer']['date'][:10]}")


if __name__ == "__main__":
    for division in DIVISIONS:
        fetch_results(division)
    fetch_fpl_ratings()
