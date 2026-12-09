"""2026 FIFA World Cup – hardcoded team data and fixture list.
Tournament starts June 11, 2026. All fixtures start as unplayed.
"""
from __future__ import annotations

FIFA_POINTS: dict[str, float] = {
    "Mexico": 1687.48, "South Korea": 1591.63, "Czech Republic": 1505.74, "South Africa": 1428.38,
    "Switzerland": 1650.06, "Canada": 1559.48, "Bosnia-Herz.": 1387.22, "Qatar": 1450.31,
    "Brazil": 1765.86, "Morocco": 1755.10, "Scotland": 1503.34, "Haiti": 1293.10,
    "USA": 1671.23, "Turkey": 1605.73, "Paraguay": 1505.35, "Australia": 1579.34,
    "Germany": 1735.77, "Ivory Coast": 1540.87, "Ecuador": 1598.52, "Curacao": 1294.77,
    "Netherlands": 1751.10, "Japan": 1661.58, "Sweden": 1509.79, "Tunisia": 1476.41,
    "Belgium": 1742.24, "Egypt": 1562.37, "Iran": 1619.58, "New Zealand": 1275.58,
    "Spain": 1873.01, "Uruguay": 1673.07, "Saudi Arabia": 1421.54, "Cape Verde": 1371.11,
    "France": 1869.43, "Senegal": 1686.41, "Norway": 1557.44, "Iraq": 1451.15,
    "Argentina": 1876.12, "Austria": 1597.40, "Algeria": 1571.03, "Jordan": 1387.74,
    "Portugal": 1766.18, "Colombia": 1698.35, "Uzbekistan": 1461.21, "Congo DR": 1479.68,
    "England": 1827.05, "Croatia": 1714.87, "Ghana": 1346.88, "Panama": 1539.16,
}

GROUPS: dict[str, list[str]] = {
    "A": ["Mexico", "South Korea", "Czech Republic", "South Africa"],
    "B": ["Switzerland", "Canada", "Bosnia-Herz.", "Qatar"],
    "C": ["Brazil", "Morocco", "Scotland", "Haiti"],
    "D": ["USA", "Turkey", "Paraguay", "Australia"],
    "E": ["Germany", "Ivory Coast", "Ecuador", "Curacao"],
    "F": ["Netherlands", "Japan", "Sweden", "Tunisia"],
    "G": ["Belgium", "Egypt", "Iran", "New Zealand"],
    "H": ["Spain", "Uruguay", "Saudi Arabia", "Cape Verde"],
    "I": ["France", "Senegal", "Norway", "Iraq"],
    "J": ["Argentina", "Austria", "Algeria", "Jordan"],
    "K": ["Portugal", "Colombia", "Uzbekistan", "Congo DR"],
    "L": ["England", "Croatia", "Ghana", "Panama"],
}

# Round-robin pairings within a group: (home_idx, away_idx, matchday)
_PAIRINGS = [(0, 1, 1), (2, 3, 1), (0, 2, 2), (1, 3, 2), (0, 3, 3), (1, 2, 3)]

# Approximate dates: MD1=June12-16, MD2=June17-21, MD3=June22-26 (2 groups/day)
_LETTERS = sorted(GROUPS.keys())
_MD_DATES: dict[str, dict[int, str]] = {
    g: {
        1: f"2026-06-{12 + (_LETTERS.index(g) // 2):02d}",
        2: f"2026-06-{17 + (_LETTERS.index(g) // 2):02d}",
        3: f"2026-06-{22 + (_LETTERS.index(g) // 2):02d}",
    }
    for g in _LETTERS
}

# ---------------------------------------------------------------------------
# Knockout bracket definition (from official FIFA announcement)
# Encoding: (match_id, home_type, home_val, away_type, away_val)
#   type "1" = 1st-place group, "2" = 2nd-place group
#   type "3" = 3rd-place slot (val = match_id of that slot)
#   type "w" = winner of a prior match
# ---------------------------------------------------------------------------

WC_R32 = [
    ("m73", "2","A",   "2","B"),
    ("m74", "1","E",   "3","m74"),
    ("m75", "1","F",   "2","C"),
    ("m76", "1","C",   "2","F"),
    ("m77", "1","I",   "3","m77"),
    ("m78", "2","E",   "2","I"),
    ("m79", "1","A",   "3","m79"),
    ("m80", "1","L",   "3","m80"),
    ("m81", "1","D",   "3","m81"),
    ("m82", "1","G",   "3","m82"),
    ("m83", "2","K",   "2","L"),
    ("m84", "1","H",   "2","J"),
    ("m85", "1","B",   "3","m85"),
    ("m86", "1","J",   "2","H"),
    ("m87", "1","K",   "3","m87"),
    ("m88", "2","D",   "2","G"),
]

WC_R16 = [
    ("m89",  "w","m74", "w","m77"),
    ("m90",  "w","m73", "w","m75"),
    ("m91",  "w","m76", "w","m78"),
    ("m92",  "w","m79", "w","m80"),
    ("m93",  "w","m83", "w","m84"),
    ("m94",  "w","m81", "w","m82"),
    ("m95",  "w","m86", "w","m88"),
    ("m96",  "w","m85", "w","m87"),
]

WC_QF = [
    ("m97",  "w","m89", "w","m90"),
    ("m98",  "w","m93", "w","m94"),
    ("m99",  "w","m91", "w","m92"),
    ("m100", "w","m95", "w","m96"),
]

WC_SF = [
    ("m101", "w","m97",  "w","m98"),
    ("m102", "w","m99",  "w","m100"),
]

WC_FINAL = ("m103", "w","m101", "w","m102")

# 3rd-place slot → eligible source groups (frozenset)
WC_THIRD_SLOTS: dict[str, frozenset] = {
    "m74": frozenset("ABCDF"),
    "m77": frozenset("CDFGH"),
    "m79": frozenset("CEFHI"),
    "m80": frozenset("EHIJK"),
    "m81": frozenset("BEFIJ"),
    "m82": frozenset("AEHIJ"),
    "m85": frozenset("EFGIJ"),
    "m87": frozenset("DEIJL"),
}

# Human-readable labels for bracket slot display
_BRACKET_LABELS: dict[str, str] = {
    "m73": "2nd A vs 2nd B",
    "m74": "1st E vs 3rd (ABCDF)",
    "m75": "1st F vs 2nd C",
    "m76": "1st C vs 2nd F",
    "m77": "1st I vs 3rd (CDFGH)",
    "m78": "2nd E vs 2nd I",
    "m79": "1st A vs 3rd (CEFHI)",
    "m80": "1st L vs 3rd (EHIJK)",
    "m81": "1st D vs 3rd (BEFIJ)",
    "m82": "1st G vs 3rd (AEHIJ)",
    "m83": "2nd K vs 2nd L",
    "m84": "1st H vs 2nd J",
    "m85": "1st B vs 3rd (EFGIJ)",
    "m86": "1st J vs 2nd H",
    "m87": "1st K vs 3rd (DEIJL)",
    "m88": "2nd D vs 2nd G",
}


def scrape_wc() -> dict:
    """Return WC 2026 data — all group fixtures unplayed."""
    standings: list[dict] = []
    group_standings: dict[str, list[dict]] = {}

    for g, teams in GROUPS.items():
        g_list: list[dict] = []
        for t in teams:
            entry = {
                "team": t, "group": g, "fifa_points": FIFA_POINTS[t],
                "played": 0, "won": 0, "drawn": 0, "lost": 0,
                "gf": 0, "ga": 0, "gd": 0, "points": 0,
            }
            standings.append(entry)
            g_list.append(entry)
        group_standings[g] = g_list

    fixtures: list[dict] = []

    # Group stage — 72 fixtures
    for g, teams in GROUPS.items():
        for h_idx, a_idx, md in _PAIRINGS:
            fixtures.append({
                "id": f"wc_{g}_{h_idx}{a_idx}",
                "stage": "group",
                "group": g,
                "matchday": md,
                "home": teams[h_idx],
                "away": teams[a_idx],
                "date": _MD_DATES[g][md],
                "played": False,
                "home_score": None,
                "away_score": None,
            })

    # Knockout placeholders
    _KO_DATES = {
        "m73":"2026-06-28","m74":"2026-06-29","m75":"2026-06-29","m76":"2026-06-29",
        "m77":"2026-06-30","m78":"2026-06-30","m79":"2026-06-30","m80":"2026-07-01",
        "m81":"2026-07-01","m82":"2026-07-01","m83":"2026-07-02","m84":"2026-07-02",
        "m85":"2026-07-02","m86":"2026-07-03","m87":"2026-07-03","m88":"2026-07-03",
        "m89":"2026-07-04","m90":"2026-07-04","m91":"2026-07-05","m92":"2026-07-05",
        "m93":"2026-07-06","m94":"2026-07-06","m95":"2026-07-07","m96":"2026-07-07",
        "m97":"2026-07-09","m98":"2026-07-10","m99":"2026-07-11","m100":"2026-07-11",
        "m101":"2026-07-14","m102":"2026-07-15",
        "m103":"2026-07-19",
    }
    _KO_STAGES = {
        **{m[0]: "r32" for m in WC_R32},
        **{m[0]: "r16" for m in WC_R16},
        **{m[0]: "qf"  for m in WC_QF},
        **{m[0]: "sf"  for m in WC_SF},
        WC_FINAL[0]: "final",
    }
    _ALL_KO = WC_R32 + WC_R16 + WC_QF + WC_SF + [WC_FINAL]

    def _src_label(t, v):
        if t == "1": return f"1st Grp {v}"
        if t == "2": return f"2nd Grp {v}"
        if t == "3":
            grps = WC_THIRD_SLOTS.get(v, frozenset())
            return f"3rd ({''.join(sorted(grps))})"
        if t == "w": return f"W {v.upper()}"
        return "TBD"

    for mid, ht, hv, at, av in _ALL_KO:
        fixtures.append({
            "id": mid,
            "stage": _KO_STAGES.get(mid, "ko"),
            "home": _src_label(ht, hv),
            "away": _src_label(at, av),
            "home_src": [ht, hv],
            "away_src": [at, av],
            "date": _KO_DATES.get(mid, ""),
            "played": False,
            "home_score": None,
            "away_score": None,
        })

    return {
        "standings": standings,
        "group_standings": group_standings,
        "fixtures": fixtures,
        "fifa_points": FIFA_POINTS,
        "groups": GROUPS,
    }
