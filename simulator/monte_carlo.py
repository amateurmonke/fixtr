"""
Monte Carlo season/tournament simulator.

All three models share one design: anything that is fixed (played results,
user overrides) is folded into the base standings once, and only the genuinely
random fixtures are sampled.  The EPL and F1 models sample every iteration at
once with numpy (no per-iteration Python loop), so runtime is dominated by a
handful of large array operations rather than millions of scalar RNG calls.
"""
import math
from itertools import combinations as _combinations

import numpy as np

from simulator import epl_model

F1_POINTS_SCALE = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]

# Iterations are processed in chunks so the (chunk × fixtures) sample arrays
# stay small (a few MB) regardless of how many iterations are requested.
_CHUNK = 4096

_HDA_SCORES = {"H": (1, 0), "D": (1, 1), "A": (0, 1)}


def _rng():
    return np.random.default_rng()


def _parse_score_override(ovr):
    """Return (home, away) ints for a pinned-score override, else None."""
    if isinstance(ovr, dict) and ovr.get("home") is not None and ovr.get("away") is not None:
        try:
            hs, as_ = int(ovr["home"]), int(ovr["away"])
        except (TypeError, ValueError):
            return None
        if hs < 0 or as_ < 0:
            return None
        return hs, as_
    if isinstance(ovr, str) and ovr in _HDA_SCORES:
        return _HDA_SCORES[ovr]
    return None


def _apply_epl_delta(pts, gd, gf, hi, ai, hs, as_, sign):
    if hs is None or as_ is None:
        return
    gf[hi] += sign * hs
    gd[hi] += sign * (hs - as_)
    gd[ai] += sign * (as_ - hs)
    gf[ai] += sign * as_
    if hs > as_:
        pts[hi] += sign * 3
    elif as_ > hs:
        pts[ai] += sign * 3
    else:
        pts[hi] += sign
        pts[ai] += sign


def _rank_rows(*keys):
    """
    Rank every row of a batch.  keys are (n, T) arrays, primary key first,
    all sorted descending.  Returns ranks (n, T) with ranks[k, i] = 0-based
    finishing position of entity i in iteration k.  Ties keep input order
    (stable), matching the standings order supplied by the scraper.
    """
    order = np.lexsort(tuple(-k for k in reversed(keys)), axis=1)
    ranks = np.empty_like(order)
    np.put_along_axis(ranks, order, np.broadcast_to(np.arange(order.shape[1]), order.shape), axis=1)
    return ranks


def _points_histogram(pts_col):
    vals, counts = np.unique(pts_col, return_counts=True)
    total = pts_col.size
    return {str(int(v)): float(c) / total * 100 for v, c in zip(vals, counts)}


def simulate(league, data, overrides, iterations, **model_options):
    iterations = int(iterations)
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    override_map = {}
    for o in overrides or []:
        if isinstance(o, dict) and "id" in o:
            override_map[o["id"]] = o.get("result")
    if league == "epl":
        return _sim_epl(data, override_map, iterations, **model_options)
    if league == "f1":
        return _sim_f1(data, override_map, iterations)
    if league == "wc":
        return _sim_wc(data, override_map, iterations)
    raise ValueError(f"Unknown league: {league}")


# ---------------------------------------------------------------------------
# EPL — Poisson scores from fitted attack/defence ratings (simulator/epl_model.py)
# ---------------------------------------------------------------------------

def _sim_epl(data, override_map, n, uncertainty=None, points_adjustments=None):
    """
    uncertainty: scale on the rating covariance when drawing a fresh set of team
    strengths for each simulated season (default epl_model.UNCERTAINTY_SCALE;
    0 uses the point estimate for every season).
    points_adjustments: {team: points} added to a side's total, e.g. a sanction
    such as {"Man City": -20}; the ratings are unaffected.
    """
    standings = {s["team"]: dict(s) for s in data["standings"]}
    teams = list(standings.keys())
    num_teams = len(teams)
    team_idx  = {t: i for i, t in enumerate(teams)}

    base_pts  = np.array([standings[t]["points"] for t in teams], dtype=np.float64)
    base_gd   = np.array([standings[t].get("gd", 0) for t in teams], dtype=np.float64)
    base_gf   = np.array([standings[t].get("gf", 0) for t in teams], dtype=np.float64)
    for team, pts in (points_adjustments or {}).items():
        if team not in team_idx:
            raise ValueError(f"points adjustment for unknown team {team!r}")
        base_pts[team_idx[team]] += float(pts)

    model, model_idx = epl_model.fit_for_season(data)
    scale = epl_model.UNCERTAINTY_SCALE if uncertainty is None else float(uncertainty)

    # Fold every fixed outcome into the base arrays once; collect the
    # genuinely random fixtures (table index and model index of each side).
    hi_list, ai_list, mhi_list, mai_list = [], [], [], []
    for fix in data["fixtures"]:
        hi = team_idx.get(fix["home"])
        ai = team_idx.get(fix["away"])
        if hi is None or ai is None:
            continue   # unknown team — skip
        ovr = override_map.get(fix["id"])
        pinned = _parse_score_override(ovr)

        if fix.get("played"):
            # Editing a past result: remove the real score, add the edited one.
            if pinned is not None:
                _apply_epl_delta(base_pts, base_gd, base_gf, hi, ai,
                                 fix.get("home_score"), fix.get("away_score"), -1)
                _apply_epl_delta(base_pts, base_gd, base_gf, hi, ai, *pinned, +1)
            continue

        if pinned is not None:
            _apply_epl_delta(base_pts, base_gd, base_gf, hi, ai, *pinned, +1)
            continue

        hi_list.append(hi); ai_list.append(ai)
        mhi_list.append(model_idx[fix["home"]]); mai_list.append(model_idx[fix["away"]])

    mhi = np.array(mhi_list, dtype=np.intp)
    mai = np.array(mai_list, dtype=np.intp)
    lh_point, la_point = model.lambdas(mhi, mai)
    m = len(hi_list)

    # One-hot scatter matrices: (fixture → team) so per-fixture quantities can
    # be summed into per-team totals with a single matrix product.
    H = np.zeros((m, num_teams)); A = np.zeros((m, num_teams))
    if m:
        H[np.arange(m), hi_list] = 1.0
        A[np.arange(m), ai_list] = 1.0

    rng = _rng()
    pos_counts  = np.zeros((num_teams, num_teams), dtype=np.int64)
    pts_storage = np.empty((num_teams, n), dtype=np.int32)

    for k0 in range(0, n, _CHUNK):
        c = min(_CHUNK, n - k0)
        if m:
            if scale > 0 or model.draws_needed:
                theta = model.sample_theta(rng, c, scale)          # one rating set per season
                lh, la = model.lambdas(mhi, mai, theta)             # (c, m)
                rho = theta[:, 2:3]
            else:
                lh = np.broadcast_to(lh_point, (c, m))
                la = np.broadcast_to(la_point, (c, m))
                rho = model.theta[2]
            hs, as_ = epl_model.sample_scores(rng, lh, la, rho)
            hs, as_ = hs.astype(np.float64), as_.astype(np.float64)
            home_win = hs > as_
            away_win = as_ > hs
            draw     = hs == as_
            home_pts = 3.0 * home_win + draw
            away_pts = 3.0 * away_win + draw
            pts = base_pts + home_pts @ H + away_pts @ A
            gd  = base_gd  + (hs - as_) @ H + (as_ - hs) @ A
            gf  = base_gf  + hs @ H + as_ @ A
        else:
            pts = np.broadcast_to(base_pts, (c, num_teams))
            gd  = np.broadcast_to(base_gd,  (c, num_teams))
            gf  = np.broadcast_to(base_gf,  (c, num_teams))

        ranks = _rank_rows(pts, gd, gf)
        for i in range(num_teams):
            pos_counts[i] += np.bincount(ranks[:, i], minlength=num_teams)
        pts_storage[:, k0:k0 + c] = pts.T.astype(np.int32)

    results = {}
    for i, t in enumerate(teams):
        pc = pos_counts[i]
        total = n
        results[t] = {
            "title_pct":      float(pc[0]) / total * 100,
            "cl_pct":         float(pc[:5].sum()) / total * 100,    # 1–5
            "el_pct":         float(pc[5:7].sum()) / total * 100,   # 6–7
            "conf_pct":       float(pc[7]) / total * 100,           # 8
            "relegation_pct": float(pc[17:].sum()) / total * 100,   # 18–20
            "most_likely_position": int(pc.argmax()) + 1,
            "position_distribution": {str(p + 1): float(pc[p]) / total * 100 for p in range(num_teams)},
            "points_histogram": _points_histogram(pts_storage[i]),
            "avg_final_points": float(pts_storage[i].mean()),
        }
    return results


# ---------------------------------------------------------------------------
# F1 — blended-strength model
# ---------------------------------------------------------------------------

# Weight breakdown for F1 driver strength
_F1_W_DRIVER_STANDING = 0.30  # championship position
_F1_W_DRIVER_FORM     = 0.30  # driver's own last-N-races form
_F1_W_TEAM_STANDING   = 0.20  # constructor championship position
_F1_W_TEAM_FORM       = 0.20  # average form of both team drivers

_F1_DNF_POS = 21              # must match scrapers/f1.py DNF_POS

# ---- per-race noise (all teams) ----
# Small multiplicative jitter each race — setup hits, strategy calls, weather.
_F1_NOISE_SIGMA = 0.06          # σ of log-normal (roughly ±6% per race, 1-σ)
_F1_NOISE_FLOOR = 0.85
_F1_NOISE_CAP   = 1.20

# ---- sustained upgrade shock (McLaren / Ferrari / Red Bull only) ----
# Per race, each team independently rolls to see if they bring a genuine
# step-change upgrade.  The boost multiplies into a sustained_boost that
# persists for all subsequent races in that simulation run.
#
# "match" is a lower-case substring of the Jolpica constructor name.
_F1_UPGRADE_CONFIG = [
    # prob  = chance per race of triggering an upgrade
    # mag   = range of one-off multiplier when upgrade fires
    {"match": "mclaren",  "prob": 0.08, "mag_lo": 1.09, "mag_hi": 1.20},
    {"match": "ferrari",  "prob": 0.05, "mag_lo": 1.07, "mag_hi": 1.17},
    {"match": "red bull", "prob": 0.03, "mag_lo": 1.05, "mag_hi": 1.14},
]
_F1_UPGRADE_CAP = 1.38   # compounded ceiling — a team can at most be ~38% stronger
                          # than their base rating by end of season


def _f1_driver_form_score(form):
    """form: list of finishing positions (int), DNF_POS for non-finishes → [0, 1]."""
    if not form:
        return 0.5
    avg = sum(form) / len(form)
    return max(0.0, min(1.0, 1.0 - (avg - 1) / (_F1_DNF_POS - 1)))


def _f1_strengths(standings_list):
    """Pre-compute blended strength weights for every driver."""
    n_drivers = len(standings_list)

    # Unique constructors ranked by their best driver's standing position.
    # constructor_pos is optional (fallback data may not carry it).
    constructors = {}
    for s in standings_list:
        cp = s.get("constructor_pos")
        if cp is None:
            continue
        t = s["team"]
        constructors[t] = min(constructors.get(t, cp), cp)
    n_constructors = max(constructors.values(), default=10)

    strengths = {}
    for s in standings_list:
        d = s["driver"]
        drv_pos  = s["position"]
        cons_pos = s.get("constructor_pos") or n_constructors

        # Normalize positions to [0, 1]: P1 → 1.0, last → ~0
        drv_standing  = (n_drivers      - drv_pos  + 1) / n_drivers
        cons_standing = (n_constructors - cons_pos + 1) / max(n_constructors, 1)

        drv_form  = _f1_driver_form_score(s.get("form") or [])
        team_form = s.get("team_form_score", drv_form)  # falls back to driver form

        strength = (
            _F1_W_DRIVER_STANDING * drv_standing  +
            _F1_W_DRIVER_FORM     * drv_form       +
            _F1_W_TEAM_STANDING   * cons_standing  +
            _F1_W_TEAM_FORM       * team_form
        )
        strengths[d] = max(strength, 0.02)   # small floor so no driver has zero chance

    return strengths


def _f1_race_plan(ovr, drv_idx, num_drivers):
    """
    Turn one race's override ({driver: pos | "DNF"}) into arrays:
      fixed_pts  (D,)  points/wins granted outright to pinned drivers
      fixed_wins (D,)
      excluded   (D,)  bool — pinned or DNF drivers don't compete for free slots
      slot_pts   (D,)  points for the r-th free finisher (0 beyond the free slots)
      slot_win   (D,)  bool — whether the r-th free finisher records a win
    """
    fixed_pts  = np.zeros(num_drivers)
    fixed_wins = np.zeros(num_drivers)
    excluded   = np.zeros(num_drivers, dtype=bool)
    taken = set()

    if isinstance(ovr, dict):
        for drv, val in ovr.items():
            di = drv_idx.get(drv)
            if di is None:
                continue
            if str(val).upper() == "DNF":
                excluded[di] = True
                continue
            try:
                pos = int(val)
            except (ValueError, TypeError):
                continue
            excluded[di] = True
            taken.add(pos)
            if 1 <= pos <= 10:
                fixed_pts[di] += F1_POINTS_SCALE[pos - 1]
            if pos == 1:
                fixed_wins[di] += 1

    free_slots = [p for p in range(1, 11) if p not in taken]
    n_free     = int((~excluded).sum())
    n_fill     = min(len(free_slots), n_free)
    slot_pts = np.zeros(num_drivers)
    slot_win = np.zeros(num_drivers, dtype=bool)
    for r in range(n_fill):
        slot_pts[r] = F1_POINTS_SCALE[free_slots[r] - 1]
        slot_win[r] = free_slots[r] == 1
    return fixed_pts, fixed_wins, excluded, slot_pts, slot_win


def _sim_f1(data, override_map, n):
    standings_list = data["standings"]
    standings      = {s["driver"]: dict(s) for s in standings_list}
    races          = [f for f in data["fixtures"] if not f.get("played", False)]
    drivers        = list(standings.keys())
    num_drivers    = len(drivers)
    drv_idx        = {d: i for i, d in enumerate(drivers)}
    num_races      = len(races)

    base_pts  = np.array([standings[d]["points"] for d in drivers], dtype=np.float64)
    base_wins = np.array([standings[d].get("wins", 0) for d in drivers], dtype=np.float64)

    # Blended strength weights — computed once (baseline, before any noise)
    strength_map = _f1_strengths(standings_list)
    w_base       = np.array([strength_map[d] for d in drivers], dtype=np.float64)

    # Team index per driver (for applying team-level shocks)
    team_names = []
    team_of = np.empty(num_drivers, dtype=np.intp)
    for i, d in enumerate(drivers):
        t = standings[d]["team"]
        if t not in team_names:
            team_names.append(t)
        team_of[i] = team_names.index(t)
    num_teams = len(team_names)

    # Upgrade parameters per team (prob 0 → never fires)
    up_prob = np.zeros(num_teams); up_lo = np.ones(num_teams); up_hi = np.ones(num_teams)
    for ti, t in enumerate(team_names):
        cfg = next((c for c in _F1_UPGRADE_CONFIG if c["match"] in t.lower()), None)
        if cfg:
            up_prob[ti], up_lo[ti], up_hi[ti] = cfg["prob"], cfg["mag_lo"], cfg["mag_hi"]

    # Per-race fixed outcomes from overrides
    plans = [_f1_race_plan(override_map.get(r["id"]), drv_idx, num_drivers) for r in races]
    fixed_pts  = sum((p[0] for p in plans), np.zeros(num_drivers))
    fixed_wins = sum((p[1] for p in plans), np.zeros(num_drivers))
    excluded   = np.array([p[2] for p in plans], dtype=bool).reshape(num_races, num_drivers)
    slot_pts   = np.array([p[3] for p in plans]).reshape(num_races, num_drivers)
    slot_win   = np.array([p[4] for p in plans], dtype=bool).reshape(num_races, num_drivers)

    rng = _rng()
    pos_counts  = np.zeros((num_drivers, num_drivers), dtype=np.int64)
    pts_storage = np.empty((num_drivers, n), dtype=np.int32)

    for k0 in range(0, n, _CHUNK):
        c = min(_CHUNK, n - k0)
        pts  = np.broadcast_to(base_pts  + fixed_pts,  (c, num_drivers)).copy()
        wins = np.broadcast_to(base_wins + fixed_wins, (c, num_drivers)).copy()

        if num_races:
            # Step 1: upgrade shocks. A triggered upgrade multiplies into a
            # sustained boost that persists for every later race (cumprod),
            # capped. Because every multiplier is ≥ 1, clipping the cumulative
            # product equals applying the cap at each step.
            fire = rng.random((c, num_races, num_teams)) < up_prob
            mag  = rng.uniform(up_lo, up_hi, size=(c, num_races, num_teams))
            sustained = np.minimum(np.cumprod(np.where(fire, mag, 1.0), axis=1), _F1_UPGRADE_CAP)

            # Step 2: per-race log-normal noise for every team
            noise = np.clip(rng.lognormal(0.0, _F1_NOISE_SIGMA, size=(c, num_races, num_teams)),
                            _F1_NOISE_FLOOR, _F1_NOISE_CAP)

            # Step 3: effective per-driver weight = base × sustained × noise
            w_eff = w_base * (sustained * noise)[:, :, team_of]          # (c, R, D)

            # Step 4: finishing order. Sequential weighted sampling without
            # replacement is equivalent to sorting Exp(1)/w keys ascending
            # (Efraimidis–Spirakis), which vectorises across all iterations.
            keys = rng.exponential(1.0, size=(c, num_races, num_drivers)) / w_eff
            keys[:, excluded] = np.inf                                    # pinned/DNF don't compete
            order = np.argsort(keys, axis=2)
            ranks = np.empty_like(order)
            np.put_along_axis(ranks, order,
                              np.broadcast_to(np.arange(num_drivers), order.shape), axis=2)

            # Points for the r-th free finisher of each race, gathered per driver
            race_pts = np.take_along_axis(np.broadcast_to(slot_pts, (c, num_races, num_drivers)),
                                          ranks, axis=2)
            race_win = np.take_along_axis(np.broadcast_to(slot_win, (c, num_races, num_drivers)),
                                          ranks, axis=2)
            pts  += race_pts.sum(axis=1)
            wins += race_win.sum(axis=1)

        ranks = _rank_rows(pts, wins)
        for i in range(num_drivers):
            pos_counts[i] += np.bincount(ranks[:, i], minlength=num_drivers)
        pts_storage[:, k0:k0 + c] = pts.T.astype(np.int32)

    results = {}
    for i, d in enumerate(drivers):
        pc = pos_counts[i]
        total = n
        results[d] = {
            "title_pct":  float(pc[0]) / total * 100,
            "podium_pct": float(pc[:3].sum()) / total * 100,
            "top10_pct":  float(pc[:10].sum()) / total * 100,
            "most_likely_position": int(pc.argmax()) + 1,
            "position_distribution": {str(p + 1): float(pc[p]) / total * 100 for p in range(num_drivers)},
            "points_histogram": _points_histogram(pts_storage[i]),
            "avg_final_points": float(pts_storage[i].mean()),
        }
    return results


# ---------------------------------------------------------------------------
# World Cup 2026
# ---------------------------------------------------------------------------

_WC_BASE_GOALS = 1.30
_WC_ELO_SCALE  = 900.0

# 3rd-place slot → eligible source groups
_WC_THIRD_SLOTS: dict = {
    "m74": frozenset("ABCDF"),
    "m77": frozenset("CDFGH"),
    "m79": frozenset("CEFHI"),
    "m80": frozenset("EHIJK"),
    "m81": frozenset("BEFIJ"),
    "m82": frozenset("AEHIJ"),
    "m85": frozenset("EFGIJ"),
    "m87": frozenset("DEIJL"),
}
_WC_THIRD_SLOT_KEYS = list(_WC_THIRD_SLOTS.keys())

# Pre-compute 3rd-place bracket assignment for all C(12,8)=495 group combos.
# {frozenset of 8 qualified groups → {slot_match_id: group_letter}}
def _build_wc_third_lookup() -> dict:
    lookup: dict = {}
    all_groups = list("ABCDEFGHIJKL")

    def backtrack(slots, qset, idx, assignment, assigned):
        if idx == len(slots):
            return True
        slot = slots[idx]
        for g in sorted(_WC_THIRD_SLOTS[slot] & qset - assigned):
            assignment[slot] = g
            assigned.add(g)
            if backtrack(slots, qset, idx + 1, assignment, assigned):
                return True
            del assignment[slot]
            assigned.remove(g)
        return False

    for combo in _combinations(all_groups, 8):
        qset = frozenset(combo)
        slots_sorted = sorted(_WC_THIRD_SLOT_KEYS, key=lambda s: len(_WC_THIRD_SLOTS[s] & qset))
        assignment: dict = {}
        assigned: set = set()
        backtrack(slots_sorted, qset, 0, assignment, assigned)
        lookup[qset] = assignment

    return lookup

_WC_THIRD_LOOKUP = _build_wc_third_lookup()

# Knockout bracket: (match_id, home_type, home_val, away_type, away_val)
_WC_R32 = [
    ("m73","2","A",  "2","B"),  ("m74","1","E",  "3","m74"),
    ("m75","1","F",  "2","C"),  ("m76","1","C",  "2","F"),
    ("m77","1","I",  "3","m77"),("m78","2","E",  "2","I"),
    ("m79","1","A",  "3","m79"),("m80","1","L",  "3","m80"),
    ("m81","1","D",  "3","m81"),("m82","1","G",  "3","m82"),
    ("m83","2","K",  "2","L"),  ("m84","1","H",  "2","J"),
    ("m85","1","B",  "3","m85"),("m86","1","J",  "2","H"),
    ("m87","1","K",  "3","m87"),("m88","2","D",  "2","G"),
]
_WC_R16 = [
    ("m89", "w","m74","w","m77"), ("m90", "w","m73","w","m75"),
    ("m91", "w","m76","w","m78"), ("m92", "w","m79","w","m80"),
    ("m93", "w","m83","w","m84"), ("m94", "w","m81","w","m82"),
    ("m95", "w","m86","w","m88"), ("m96", "w","m85","w","m87"),
]
_WC_QF = [
    ("m97", "w","m89","w","m90"), ("m98", "w","m93","w","m94"),
    ("m99", "w","m91","w","m92"), ("m100","w","m95","w","m96"),
]
_WC_SF    = [("m101","w","m97","w","m98"), ("m102","w","m99","w","m100")]
_WC_FINAL =  ("m103","w","m101","w","m102")


def _wc_lambdas(elo_a: float, elo_b: float):
    diff = elo_a - elo_b
    la = _WC_BASE_GOALS * math.exp( diff / _WC_ELO_SCALE)
    lb = _WC_BASE_GOALS * math.exp(-diff / _WC_ELO_SCALE)
    return max(la, 0.10), max(lb, 0.10)


def _wc_ko_winner(elo_a: float, elo_b: float) -> int:
    """0 = team A wins, 1 = team B wins. Draw → 50/50 penalties."""
    la, lb = _wc_lambdas(elo_a, elo_b)
    ga = int(np.random.poisson(la))
    gb = int(np.random.poisson(lb))
    if ga > gb: return 0
    if gb > ga: return 1
    return int(np.random.randint(0, 2))


def _wc_resolve(t, v, g1, g2, slots, mw):
    """Resolve a bracket source reference to a team name."""
    if t == "1": return g1.get(v)
    if t == "2": return g2.get(v)
    if t == "3": return slots.get(v)
    if t == "w": return mw.get(v)
    return None


def _sim_wc(data: dict, override_map: dict, n: int) -> dict:
    groups: dict    = data["groups"]       # {group: [team, ...]}
    fifa_pts: dict  = data["fifa_points"]  # {team: float}
    fixtures: list  = data["fixtures"]

    # -----------------------------------------------------------------------
    # Build base standings from already-played fixtures (+ overrides)
    # -----------------------------------------------------------------------
    base_pts: dict = {t: 0 for g in groups.values() for t in g}
    base_gd: dict  = {t: 0 for t in base_pts}
    base_gf: dict  = {t: 0 for t in base_pts}

    # Remaining group fixtures to simulate (Poisson)
    remaining = []
    for f in fixtures:
        if f.get("stage") != "group":
            continue
        pinned = _parse_score_override(override_map.get(f["id"]))
        if pinned is not None:
            _wc_apply(base_pts, base_gd, base_gf, f["home"], f["away"], *pinned)
        elif f.get("played"):
            _wc_apply(base_pts, base_gd, base_gf, f["home"], f["away"],
                      f.get("home_score") or 0, f.get("away_score") or 0)
        else:
            la, lb = _wc_lambdas(fifa_pts[f["home"]], fifa_pts[f["away"]])
            remaining.append((f["group"], f["home"], f["away"], la, lb))

    # -----------------------------------------------------------------------
    # Team index for array tracking
    # -----------------------------------------------------------------------
    all_teams = [t for g in sorted(groups.keys()) for t in groups[g]]
    tidx: dict = {t: i for i, t in enumerate(all_teams)}
    n_teams = len(all_teams)

    # round_counts[ti, r]: eliminated at round r
    # r: 0=group_exit, 1=r32, 2=r16, 3=qf, 4=sf, 5=finalist, 6=winner
    round_counts = np.zeros((n_teams, 7), dtype=np.int32)
    # group_pos_counts[ti]: [0]=finished 1st, [1]=finished 2nd, [2]=qualified as best 3rd
    group_pos_counts = np.zeros((n_teams, 3), dtype=np.int32)

    for _ in range(n):
        # Copy base standings
        pts = dict(base_pts)
        gd  = dict(base_gd)
        gf  = dict(base_gf)

        # Simulate remaining group games
        for (_, home, away, la, lb) in remaining:
            hs  = int(np.random.poisson(la))
            as_ = int(np.random.poisson(lb))
            _wc_apply(pts, gd, gf, home, away, hs, as_)

        # Sort each group
        group_1st: dict = {}
        group_2nd: dict = {}
        all_thirds: list = []

        for g, g_teams in groups.items():
            ranked = sorted(g_teams, key=lambda t: (-pts[t], -gd[t], -gf[t]))
            group_1st[g] = ranked[0]
            group_2nd[g] = ranked[1]
            group_pos_counts[tidx[ranked[0]], 0] += 1
            group_pos_counts[tidx[ranked[1]], 1] += 1
            t3 = ranked[2]
            all_thirds.append((pts[t3], gd[t3], gf[t3], t3, g))
            # 4th always exits group stage
            round_counts[tidx[ranked[3]], 0] += 1

        # Best 8 third-place teams qualify
        all_thirds.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        qual_thirds = all_thirds[:8]
        noq_thirds  = all_thirds[8:]
        for _, _, _, t, _ in noq_thirds:
            round_counts[tidx[t], 0] += 1

        q3_by_group = {x[4]: x[3] for x in qual_thirds}
        for _, _, _, t, _ in qual_thirds:
            group_pos_counts[tidx[t], 2] += 1
        q3_groups   = frozenset(q3_by_group.keys())
        slot_assign = _WC_THIRD_LOOKUP.get(q3_groups, {})
        slot_to_team = {slot: q3_by_group[g] for slot, g in slot_assign.items()}

        # ---------------------------------------------------------------
        # Knockout
        # ---------------------------------------------------------------
        mw: dict = {}  # match_id → winner

        def _play(ta, tb):
            if ta is None and tb is None: return None
            if ta is None: return (tb, None)
            if tb is None: return (ta, None)
            w = _wc_ko_winner(fifa_pts.get(ta, 1400), fifa_pts.get(tb, 1400))
            winner = ta if w == 0 else tb
            loser  = tb if w == 0 else ta
            return winner, loser

        def _run_round(matches, elim_bucket):
            for mid, ht, hv, at, av in matches:
                ta = _wc_resolve(ht, hv, group_1st, group_2nd, slot_to_team, mw)
                tb = _wc_resolve(at, av, group_1st, group_2nd, slot_to_team, mw)
                result = _play(ta, tb)
                if result is None:
                    mw[mid] = None
                    continue
                winner, loser = result
                mw[mid] = winner
                if loser and loser in tidx:
                    round_counts[tidx[loser], elim_bucket] += 1

        _run_round(_WC_R32,  1)
        _run_round(_WC_R16,  2)
        _run_round(_WC_QF,   3)
        _run_round(_WC_SF,   4)

        # Final
        _, ht, hv, at, av = _WC_FINAL
        ta = _wc_resolve(ht, hv, group_1st, group_2nd, slot_to_team, mw)
        tb = _wc_resolve(at, av, group_1st, group_2nd, slot_to_team, mw)
        result = _play(ta, tb)
        if result is not None:
            winner, loser = result
            if winner and winner in tidx: round_counts[tidx[winner], 6] += 1
            if loser  and loser  in tidx: round_counts[tidx[loser],  5] += 1

    # -----------------------------------------------------------------------
    # Build output
    # -----------------------------------------------------------------------
    results: dict = {}
    for t in all_teams:
        rc = round_counts[tidx[t]]
        total = n
        # Cumulative "reached at least this round" percentages
        reach_r32     = float(rc[1:].sum())
        reach_r16     = float(rc[2:].sum())
        reach_qf      = float(rc[3:].sum())
        reach_sf      = float(rc[4:].sum())
        reach_final   = float(rc[5:].sum())
        gpc = group_pos_counts[tidx[t]]
        results[t] = {
            "winner_pct":   float(rc[6])  / total * 100,
            "finalist_pct": reach_final   / total * 100,
            "semi_pct":     reach_sf      / total * 100,
            "qf_pct":       reach_qf      / total * 100,
            "r16_pct":      reach_r16     / total * 100,
            "qualify_pct":  reach_r32     / total * 100,
            "group_exit_pct": float(rc[0]) / total * 100,
            "grp1_pct":  float(gpc[0]) / total * 100,
            "grp2_pct":  float(gpc[1]) / total * 100,
            "grp3q_pct": float(gpc[2]) / total * 100,
            "position_distribution": {
                "group_exit": float(rc[0]) / total * 100,
                "r32":    float(rc[1]) / total * 100,
                "r16":    float(rc[2]) / total * 100,
                "qf":     float(rc[3]) / total * 100,
                "sf":     float(rc[4]) / total * 100,
                "final":  float(rc[5]) / total * 100,
                "winner": float(rc[6]) / total * 100,
            },
        }
    return results


def _wc_apply(pts, gd, gf, home, away, hs, as_):
    gf[home] = gf.get(home, 0) + hs
    gf[away] = gf.get(away, 0) + as_
    gd[home] = gd.get(home, 0) + (hs - as_)
    gd[away] = gd.get(away, 0) + (as_ - hs)
    if hs > as_:
        pts[home] = pts.get(home, 0) + 3
    elif as_ > hs:
        pts[away] = pts.get(away, 0) + 3
    else:
        pts[home] = pts.get(home, 0) + 1
        pts[away] = pts.get(away, 0) + 1
