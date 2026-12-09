"""
The EPL strength model the app used before Dixon–Coles, kept verbatim so the
backtest can score it against the replacement.

Expected goals blend FPL's squad ratings with this season's goals per game
(weight GOALS_ALPHA, shrunk by games played), times a last-5 form multiplier
and a fixed home advantage; scores are independent Poisson.
"""

HOME_GOALS_ADV = 1.15
GOALS_ALPHA = 0.20
GOALS_PRIOR_GAMES = 10
FORM_WEIGHTS = [0.10, 0.15, 0.20, 0.25, 0.30]
FORM_VALUES = {"W": 1.0, "D": 0.5, "L": 0.0}
FORM_MIN, FORM_MAX = 0.85, 1.15


def form_factor(form):
    """Multiplier from the last five results, oldest first: 5 wins → 1.15, 5 losses → 0.85."""
    if not form:
        return 1.0
    weights = FORM_WEIGHTS[-len(form):]
    score = sum(w * FORM_VALUES.get(r, 0.5) for w, r in zip(weights, form)) / sum(weights)
    return FORM_MIN + score * (FORM_MAX - FORM_MIN)


def team_strengths(standings):
    """team → {att_h, att_a, def_h_vuln, def_a_vuln, form} from standings rows."""
    played_teams = [s for s in standings.values() if s.get("played", 0) > 0]
    league_avg_gf = (
        sum(s.get("gf", 0) for s in played_teams) / sum(s["played"] for s in played_teams)
    ) if played_teams else 1.35
    league_avg_gf = league_avg_gf or 1.35

    fpl_data = {t: s.get("fpl_strength") or {} for t, s in standings.items()}

    def avg(key):
        vals = [v[key] for v in fpl_data.values() if v.get(key)]
        return sum(vals) / len(vals) if vals else 1150

    avg_att_h, avg_att_a = avg("att_home"), avg("att_away")
    avg_def_h, avg_def_a = avg("def_home"), avg("def_away")

    result = {}
    for team, s in standings.items():
        fpl = fpl_data.get(team, {})
        played_raw = s.get("played", 0)
        played = max(played_raw, 1)
        alpha = GOALS_ALPHA * played_raw / (played_raw + GOALS_PRIOR_GAMES)
        att_rate = (s.get("gf", 0) / played) / league_avg_gf
        def_rate = (s.get("ga", 0) / played) / league_avg_gf
        fpl_att_h = (fpl.get("att_home") or avg_att_h) / avg_att_h
        fpl_att_a = (fpl.get("att_away") or avg_att_a) / avg_att_a
        fpl_def_h = avg_def_h / (fpl.get("def_home") or avg_def_h)
        fpl_def_a = avg_def_a / (fpl.get("def_away") or avg_def_a)
        result[team] = {
            "att_h": (1 - alpha) * fpl_att_h + alpha * att_rate,
            "att_a": (1 - alpha) * fpl_att_a + alpha * att_rate,
            "def_h_vuln": (1 - alpha) * fpl_def_h + alpha * def_rate,
            "def_a_vuln": (1 - alpha) * fpl_def_a + alpha * def_rate,
            "form": form_factor(s.get("form") or []),
        }
    return result


def match_lambdas(home, away):
    league_avg = 1.35
    lh = home["att_h"] * away["def_a_vuln"] * home["form"] * HOME_GOALS_ADV * league_avg
    la = away["att_a"] * home["def_h_vuln"] * away["form"] * league_avg
    return max(lh, 0.3), max(la, 0.2)
