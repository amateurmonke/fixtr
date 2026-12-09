import json
import logging
import re

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.8",
    "Referer": "https://www.espncricinfo.com/",
}

STANDINGS_URL = "https://www.espncricinfo.com/series/ipl-2025/points-table"
FIXTURES_URL  = "https://www.espncricinfo.com/series/ipl-2025/match-schedule-fixtures-and-results"


def scrape_ipl():
    standings = _scrape_standings()
    fixtures  = _scrape_fixtures()
    return {"standings": standings, "fixtures": fixtures}


# ---------------------------------------------------------------------------
# Standings
# ---------------------------------------------------------------------------

def _scrape_standings():
    resp = requests.get(STANDINGS_URL, headers=HEADERS, timeout=12)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    # ESPN Cricinfo embeds data in window.__NEXT_DATA__ or a JSON script
    for tag in soup.find_all("script"):
        if tag.string and "__NEXT_DATA__" in (tag.get("id") or ""):
            try:
                data = json.loads(tag.string)
                rows = _parse_standings_from_json(data)
                if rows:
                    logger.info("[IPL] parsed %d standings rows from __NEXT_DATA__", len(rows))
                    return rows
            except Exception:
                pass

    # Fallback: HTML table
    table = (
        soup.select_one("table.ds-w-full")
        or soup.select_one(".standings-table table")
        or soup.find("table")
    )
    if table is None:
        raise ValueError(
            "IPL standings: could not find a table element. "
            "Selector 'table.ds-w-full' may need updating."
        )

    rows = _parse_standings_html(table)
    if not rows:
        raise ValueError(
            "IPL standings: table found but no rows parsed. "
            "Row structure may have changed."
        )

    logger.info("[IPL] parsed %d standings rows from HTML", len(rows))
    return rows


def _parse_standings_from_json(data):
    try:
        content = data["props"]["appPageProps"]["data"]
        points_table = (
            content.get("pointsTable")
            or content.get("standings")
            or content.get("table")
        )
        if isinstance(points_table, list):
            out = []
            for i, row in enumerate(points_table):
                team_info = row.get("team") or row.get("teamInfo") or {}
                out.append({
                    "position": int(row.get("rank") or row.get("position") or i + 1),
                    "team":     str(team_info.get("shortName") or team_info.get("name") or row.get("teamName") or ""),
                    "played":   int(row.get("matchesPlayed") or row.get("played") or row.get("mat") or 0),
                    "won":      int(row.get("matchesWon") or row.get("won") or row.get("w") or 0),
                    "lost":     int(row.get("matchesLost") or row.get("lost") or row.get("l") or 0),
                    "nr":       int(row.get("noResult") or row.get("nr") or 0),
                    "nrr":      float(row.get("netRunRate") or row.get("nrr") or 0),
                    "points":   int(row.get("points") or row.get("pts") or 0),
                })
            return out
    except (KeyError, TypeError, ValueError):
        pass
    return []


def _parse_standings_html(table):
    out = []
    rows = table.select("tbody tr")
    if not rows:
        rows = table.select("tr")[1:]

    for i, row in enumerate(rows):
        cells = row.select("td")
        if len(cells) < 6:
            continue
        try:
            texts = [c.get_text(strip=True) for c in cells]
            team_cell = cells[0] if len(cells) > 0 else None
            team = ""
            if team_cell:
                abbr = team_cell.select_one("abbr") or team_cell.select_one("span")
                team = abbr.get_text(strip=True) if abbr else texts[0]

            out.append({
                "position": i + 1,
                "team":     team,
                "played":   _safe_int(texts[1] if len(texts) > 1 else ""),
                "won":      _safe_int(texts[2] if len(texts) > 2 else ""),
                "lost":     _safe_int(texts[3] if len(texts) > 3 else ""),
                "nr":       _safe_int(texts[4] if len(texts) > 4 else ""),
                "nrr":      _safe_float(texts[5] if len(texts) > 5 else ""),
                "points":   _safe_int(texts[6] if len(texts) > 6 else ""),
            })
        except Exception as exc:
            logger.warning("[IPL] HTML row %d parse error: %s", i, exc)

    return out


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _scrape_fixtures():
    resp = requests.get(FIXTURES_URL, headers=HEADERS, timeout=12)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    fixtures = []
    fid = 0

    # ESPN Cricinfo match cards
    match_cards = (
        soup.select("div.ds-mb-4 a[href*='/match/']")
        or soup.select(".match-info-card")
        or soup.select("[data-testid='match-summary']")
    )

    if not match_cards:
        raise ValueError(
            "IPL fixtures: could not find match cards. "
            "Selector 'div.ds-mb-4 a[href*='/match/']' may need updating."
        )

    for card in match_cards:
        try:
            text = card.get_text(" ", strip=True)
            # Skip completed matches
            if re.search(r"\b(won|tied|abandoned)\b", text, re.I):
                continue

            teams_el = card.select(".ds-text-tight-s, .name, .team-name")
            if len(teams_el) >= 2:
                t1 = teams_el[0].get_text(strip=True)
                t2 = teams_el[1].get_text(strip=True)
            else:
                parts = text.split(" v ")
                if len(parts) < 2:
                    continue
                t1, t2 = parts[0].strip(), parts[1].split()[0].strip()

            date_el = card.select_one("time") or card.select_one(".date")
            date = date_el.get("datetime", "") if date_el else ""

            venue_el = card.select_one(".venue, .ground")
            venue = venue_el.get_text(strip=True) if venue_el else ""

            if t1 and t2:
                fixtures.append({
                    "id":     f"ipl_{fid}",
                    "team1":  t1,
                    "team2":  t2,
                    "date":   date,
                    "venue":  venue,
                    "played": False,
                })
                fid += 1
        except Exception as exc:
            logger.warning("[IPL] fixture card parse error: %s", exc)

    if not fixtures:
        raise ValueError(
            "IPL fixtures: cards found but none parsed. "
            "Team name selectors inside match cards may have changed."
        )

    logger.info("[IPL] parsed %d fixtures", len(fixtures))
    return fixtures


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_int(val, default=0):
    try:
        return int(str(val).strip())
    except (ValueError, TypeError):
        return default


def _safe_float(val, default=0.0):
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return default
