"""
F1 scraper — Jolpica API (Ergast successor).

Driver standings:        https://api.jolpi.ca/ergast/f1/{year}/driverstandings.json
Constructor standings:   https://api.jolpi.ca/ergast/f1/{year}/constructorstandings.json
Race calendar:           https://api.jolpi.ca/ergast/f1/{year}.json
Race results (form):     https://api.jolpi.ca/ergast/f1/{year}/results.json
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

logger = logging.getLogger(__name__)

# Jolpica answers 403 to browser-impersonating User-Agents; identify honestly.
HEADERS = {"User-Agent": "fixtr/1.0"}

BASE = "https://api.jolpi.ca/ergast/f1"

FORM_RACES   = 5    # how many recent races to use for form
DNF_POS      = 21   # penalty position for DNF/DSQ/DNS in form calc
PAGE_LIMIT   = 100  # Jolpica silently caps `limit` at 100 rows per request


def _get(url, **kw):
    resp = requests.get(url, headers=HEADERS, timeout=15, **kw)
    resp.raise_for_status()
    return resp.json()


def _get_all_results(year):
    """
    Fetch the full season's results, following Jolpica's pagination.

    A single request returns at most PAGE_LIMIT result rows (~5 races), so
    asking for `limit=1000` silently returns only the first five rounds. We
    page by `offset` until MRData.total is exhausted and merge the race lists.
    """
    first = _get(f"{BASE}/{year}/results.json", params={"limit": PAGE_LIMIT, "offset": 0})
    md = first.get("MRData", {})
    total = int(md.get("total", 0) or 0)
    races = list(md.get("RaceTable", {}).get("Races", []))

    offset = PAGE_LIMIT
    while offset < total:
        page = _get(f"{BASE}/{year}/results.json", params={"limit": PAGE_LIMIT, "offset": offset})
        races.extend(page.get("MRData", {}).get("RaceTable", {}).get("Races", []))
        offset += PAGE_LIMIT

    # A race can be split across two pages; merge its result rows by round.
    by_round = {}
    for race in races:
        r = int(race["round"])
        if r in by_round:
            by_round[r]["Results"].extend(race.get("Results", []))
        else:
            by_round[r] = {**race, "Results": list(race.get("Results", []))}

    merged = {**first}
    merged["MRData"] = {**md, "RaceTable": {**md.get("RaceTable", {}),
                                            "Races": [by_round[r] for r in sorted(by_round)]}}
    return merged


def scrape_f1():
    year = datetime.now(timezone.utc).year

    # Fire all four requests in parallel
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {
            "drivers":      ex.submit(_get, f"{BASE}/{year}/driverstandings.json"),
            "constructors": ex.submit(_get, f"{BASE}/{year}/constructorstandings.json"),
            "calendar":     ex.submit(_get, f"{BASE}/{year}.json"),
            "results":      ex.submit(_get_all_results, year),
        }
        data = {k: f.result() for k, f in futs.items()}

    standings     = _parse_standings(data["drivers"], data["constructors"], data["results"], year)
    fixtures      = _parse_fixtures(data["calendar"], data["results"])
    return {"standings": standings, "fixtures": fixtures}


# ---------------------------------------------------------------------------
# Standings  (driver + form + constructor position + team form)
# ---------------------------------------------------------------------------

def _parse_standings(drivers_json, constructors_json, results_json, year):
    try:
        driver_list = (
            drivers_json["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"]
        )
    except (KeyError, IndexError):
        raise ValueError(f"F1 driver standings: unexpected JSON structure (year={year})")

    # Constructor position map: constructor name → position
    constructor_pos = {}
    try:
        for cs in constructors_json["MRData"]["StandingsTable"]["StandingsLists"][0]["ConstructorStandings"]:
            constructor_pos[cs["Constructor"]["name"]] = int(cs["position"])
    except (KeyError, IndexError):
        pass

    # Race-by-race form: driverId → list of last N positions (int or DNF_POS)
    driver_form = _parse_form(results_json)

    # Build per-constructor form: constructor name → avg form score of its two drivers
    # (computed after building driver entries so we can look up driver form scores)
    entries = []
    for entry in driver_list:
        driver     = entry.get("Driver", {})
        constrs    = entry.get("Constructors", [{}])
        team_name  = constrs[0].get("name", "") if constrs else ""
        driver_id  = driver.get("driverId", "")
        full_name  = f"{driver.get('givenName', '')} {driver.get('familyName', '')}".strip()
        pos        = int(entry.get("position", 99))
        pts        = int(float(entry.get("points", 0)))
        wins       = int(entry.get("wins", 0))

        form = driver_form.get(driver_id, [])

        entries.append({
            "position":            pos,
            "driver":              full_name,
            "driver_id":           driver_id,
            "team":                team_name,
            "points":              pts,
            "wins":                wins,
            "form":                form,          # list of ints, DNF_POS for non-finishes
            "constructor_pos":     constructor_pos.get(team_name, 10),
        })

    entries.sort(key=lambda s: s["position"])

    # Annotate each driver with their team's combined form score (used in simulation)
    team_form_scores = _team_form_scores(entries)
    for e in entries:
        e["team_form_score"] = team_form_scores.get(e["team"], 0.5)

    logger.info("[F1] standings: %d drivers (season %s)", len(entries), year)
    return entries


def _parse_form(results_json):
    """Return driverId → last FORM_RACES finishing positions (int, DNF_POS for non-finish)."""
    try:
        races = results_json["MRData"]["RaceTable"]["Races"]
    except KeyError:
        return {}

    form = {}   # driverId → [pos, pos, ...]  chronological

    for race in sorted(races, key=lambda r: int(r["round"])):
        for result in race.get("Results", []):
            did    = result["Driver"]["driverId"]
            status = result.get("status", "")
            pos    = result.get("position")

            finished = (
                "Finished" in status
                or status.startswith("+")
                or (pos and int(pos) <= 3)
            )
            eff_pos = int(pos) if (finished and pos) else DNF_POS
            form.setdefault(did, []).append(eff_pos)

    return {did: positions[-FORM_RACES:] for did, positions in form.items()}


def _form_score(positions):
    """Convert a list of finishing positions to a 0–1 score (1 = perfect form)."""
    if not positions:
        return 0.5
    avg = sum(positions) / len(positions)
    return max(0.0, min(1.0, 1.0 - (avg - 1) / (DNF_POS - 1)))


def _team_form_scores(entries):
    """Return constructor name → average form score of its drivers."""
    from collections import defaultdict
    team_scores = defaultdict(list)
    for e in entries:
        team_scores[e["team"]].append(_form_score(e["form"]))
    return {t: sum(v) / len(v) for t, v in team_scores.items()}


# ---------------------------------------------------------------------------
# Fixtures  (remaining race calendar)
# ---------------------------------------------------------------------------

def _parse_fixtures(calendar_json, results_json):
    try:
        all_races = calendar_json["MRData"]["RaceTable"]["Races"]
    except KeyError:
        raise ValueError("F1 schedule: unexpected JSON structure from Jolpica API.")

    if not all_races:
        raise ValueError("F1 schedule: no races returned.")

    # Completed rounds
    try:
        completed = {int(r["round"]) for r in results_json["MRData"]["RaceTable"]["Races"]}
    except (KeyError, ValueError):
        completed = set()

    today    = datetime.now(timezone.utc).date()
    fixtures = []

    for race in all_races:
        round_n     = int(race["round"])
        race_date_s = race.get("date", "")
        try:
            race_date = datetime.strptime(race_date_s, "%Y-%m-%d").date()
        except ValueError:
            race_date = None

        played = round_n in completed or (race_date and race_date < today)

        circuit = race.get("Circuit", {})
        fixtures.append({
            "id":       f"f1_{round_n}",
            "round":    round_n,
            "name":     race.get("raceName", f"Round {round_n}"),
            "circuit":  circuit.get("circuitName", ""),
            "country":  circuit.get("Location", {}).get("country", ""),
            "date":     race_date_s,
            "played":   played,
        })

    remaining = sum(1 for f in fixtures if not f["played"])
    logger.info("[F1] %d races (%d remaining)", len(fixtures), remaining)
    return fixtures
