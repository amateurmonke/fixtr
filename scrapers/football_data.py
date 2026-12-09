"""
football-data.co.uk results files: one CSV per division and season with the
score and bookmaker odds of every match.  Used for the bundled history
(backtest/fetch_history.py) and, live, for this season's closing odds.

Divisions: E0 = Premier League, E1 = Championship.
"""
import csv
import io
from datetime import datetime

import requests

FD_URL = "https://www.football-data.co.uk/mmz4281/{code}/{division}.csv"
HEADERS = {"User-Agent": "fixtr/1.0"}

# Odds columns in order of preference: Pinnacle closing, Pinnacle pre-match,
# market-average closing, market average (older files call it BbAv).
ODDS_SOURCES = [
    ("pinnacle_close", ("PSCH", "PSCD", "PSCA")),
    ("pinnacle", ("PSH", "PSD", "PSA")),
    ("avg_close", ("AvgCH", "AvgCD", "AvgCA")),
    ("avg", ("AvgH", "AvgD", "AvgA")),
    ("avg", ("BbAvH", "BbAvD", "BbAvA")),
]
FIELDS = ["season", "date", "home", "away", "hg", "ag", "odds_h", "odds_d", "odds_a", "odds_src"]


def season_label(start_year):
    return f"{start_year}-{str(start_year + 1)[2:]}"


def season_code(start_year):
    return f"{str(start_year)[2:]}{str(start_year + 1)[2:]}"


def _date(s):
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unparseable date {s!r}")


def _odds(row):
    for src, cols in ODDS_SOURCES:
        try:
            vals = [float(row[c]) for c in cols]
        except (KeyError, TypeError, ValueError):
            continue
        if all(v > 1.0 for v in vals):
            return src, vals
    return "", ["", "", ""]


def parse(text, season):
    """Played matches of one football-data CSV as rows with FIELDS."""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        if not row.get("HomeTeam") or row.get("FTHG") in (None, ""):
            continue
        src, (oh, od, oa) = _odds(row)
        out.append({
            "season": season, "date": _date(row["Date"]),
            "home": row["HomeTeam"].strip(), "away": row["AwayTeam"].strip(),
            "hg": int(row["FTHG"]), "ag": int(row["FTAG"]),
            "odds_h": oh, "odds_d": od, "odds_a": oa, "odds_src": src,
        })
    return out


def fetch_season(division, start_year, timeout=20):
    resp = requests.get(FD_URL.format(code=season_code(start_year), division=division),
                        headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    return parse(resp.content.decode("utf-8-sig", errors="replace"), season_label(start_year))
