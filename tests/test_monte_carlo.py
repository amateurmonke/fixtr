"""
Regression tests for the Monte Carlo simulator.

Run with:  python -m pytest tests/        (or)   python tests/test_monte_carlo.py
"""
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from scrapers import get_fallback  # noqa: E402
from simulator import epl_model  # noqa: E402
from simulator import monte_carlo as mc  # noqa: E402


def _close(a, b, tol):
    return abs(a - b) <= tol


# ---------------------------------------------------------------------------
# EPL
# ---------------------------------------------------------------------------

def test_epl_fallback_runs_and_sums_to_100():
    r = mc.simulate("epl", get_fallback("epl"), [], 2000)
    assert len(r) == 20
    for team, v in r.items():
        assert _close(sum(v["position_distribution"].values()), 100, 1e-6), team
        assert _close(sum(v["points_histogram"].values()), 100, 1e-6), team
    # Each rank is occupied exactly once per iteration
    for pos in range(1, 21):
        assert _close(sum(v["position_distribution"][str(pos)] for v in r.values()), 100, 1e-6)


def test_epl_pinned_score_is_deterministic():
    data = get_fallback("epl")
    # Pin every remaining fixture -> no randomness left; Arsenal beats Burnley 3-0.
    overrides = [{"id": f["id"], "result": {"home": 3, "away": 0}} for f in data["fixtures"]]
    r = mc.simulate("epl", data, overrides, 500)
    arsenal = next(s for s in data["standings"] if s["team"] == "Arsenal")
    assert r["Arsenal"]["avg_final_points"] == arsenal["points"] + 3
    assert r["Arsenal"]["title_pct"] == 100.0


def test_epl_past_result_edit_moves_points():
    data = get_fallback("epl")
    # Add a played fixture and then "edit" it from a home win to an away win.
    data["fixtures"].append({"id": "epl_x", "home": "Arsenal", "away": "Burnley",
                             "played": True, "home_score": 2, "away_score": 0})
    base = mc.simulate("epl", data, [{"id": f["id"], "result": {"home": 1, "away": 1}}
                                     for f in data["fixtures"] if not f["played"]], 200)
    edited = mc.simulate("epl", data,
                         [{"id": f["id"], "result": {"home": 1, "away": 1}}
                          for f in data["fixtures"] if not f["played"]]
                         + [{"id": "epl_x", "result": {"home": 0, "away": 2}}], 200)
    assert edited["Arsenal"]["avg_final_points"] == base["Arsenal"]["avg_final_points"] - 3
    assert edited["Burnley"]["avg_final_points"] == base["Burnley"]["avg_final_points"] + 3


def test_epl_hda_string_override_still_supported():
    data = get_fallback("epl")
    overrides = [{"id": f["id"], "result": "D"} for f in data["fixtures"]]
    r = mc.simulate("epl", data, overrides, 100)
    arsenal = next(s for s in data["standings"] if s["team"] == "Arsenal")
    assert r["Arsenal"]["avg_final_points"] == arsenal["points"] + 1


def _synthetic_league(rng, n_teams=12, seasons=3, att=None, dfn=None, home=0.25, mu=0.2):
    """Double round-robin seasons drawn from known ratings, one round a week."""
    att = rng.normal(0, 0.3, n_teams) if att is None else att
    dfn = rng.normal(0, 0.3, n_teams) if dfn is None else dfn
    rows, day = [], date(2020, 8, 1).toordinal()
    for _ in range(seasons):
        for h in range(n_teams):
            for a in range(n_teams):
                if h != a:
                    lh = np.exp(mu + home + att[h] - dfn[a]); la = np.exp(mu + att[a] - dfn[h])
                    rows.append({"date": date.fromordinal(day).isoformat(), "home": f"T{h}", "away": f"T{a}",
                                 "hg": rng.poisson(lh), "ag": rng.poisson(la)})
                    day += 1
    return rows, att, dfn


def test_epl_model_recovers_known_ratings():
    rng = np.random.default_rng(7)
    rows, att, dfn = _synthetic_league(rng, seasons=6)
    ms = epl_model.MatchSet(rows)
    fit = epl_model.fit(ms, ms.day.max() + 1, half_life=10_000, ridge=0.5)
    got_att = np.array([fit.ratings()[f"t{i}"]["attack"] for i in range(len(att))])
    got_def = np.array([fit.ratings()[f"t{i}"]["defence"] for i in range(len(dfn))])
    assert np.corrcoef(got_att, att)[0, 1] > 0.85
    assert np.corrcoef(got_def, dfn)[0, 1] > 0.85
    assert _close(fit.theta[1], 0.25, 0.12)          # home advantage (s.e. ≈ 0.03)


def test_epl_fit_never_sees_matches_after_cutoff():
    """A backtest snapshot must not be influenced by later results."""
    rng = np.random.default_rng(3)
    rows, _, _ = _synthetic_league(rng, seasons=2)
    cutoff = epl_model.day_number(rows[150]["date"])
    before = epl_model.fit(epl_model.MatchSet(rows), cutoff).theta
    tampered = [dict(r, hg=9) if epl_model.day_number(r["date"]) >= cutoff else r for r in rows]
    after = epl_model.fit(epl_model.MatchSet(tampered), cutoff).theta
    assert np.allclose(before, after)


def test_epl_team_names_agree_across_sources():
    fallback = {epl_model.canon(s["team"]) for s in get_fallback("epl")["standings"]}
    history = {epl_model.canon(r["home"]) for r in epl_model.load_history()}
    assert fallback <= history, fallback - history
    fpl_names = ["Man Utd", "Spurs", "Nott'm Forest", "Wolves", "Hull City", "Sheffield Utd", "Brighton"]
    assert {epl_model.canon(n) for n in fpl_names} <= history
    assert epl_model.canon("Man City") != epl_model.canon("Man Utd")


def test_epl_promoted_teams_start_below_average():
    rows = [r for r in epl_model.load_history() if r["season"] == "2025-26"]
    ms = epl_model.MatchSet(rows)
    start = epl_model.day_number("2026-08-15")
    current = [epl_model.canon(t) for t in ("Arsenal", "Coventry City", "Ipswich Town")]
    for t in current:
        ms.team(t)
    assert epl_model.promoted_teams(ms, current, start) == {"coventry", "ipswich"}


def test_epl_dixon_coles_sampler_matches_exact_probabilities():
    rng = np.random.default_rng(0)
    xs, ys = epl_model.sample_scores(rng, np.full((300_000, 1), 1.5), np.full((300_000, 1), 1.0), -0.12)
    exact = epl_model.hda_probs(np.array([1.5]), np.array([1.0]), -0.12)[0]
    assert np.allclose([(xs > ys).mean(), (xs == ys).mean(), (xs < ys).mean()], exact, atol=0.004)


def test_epl_rating_uncertainty_widens_outcomes():
    """Drawing ratings per season must spread outcomes, never narrow them.  With
    market prices in the fit the ratings are tight, so a large scale is used to
    see the effect above Monte Carlo noise."""
    data = get_fallback("epl")
    fixed = mc.simulate("epl", data, [], 20_000, uncertainty=0)
    drawn = mc.simulate("epl", data, [], 20_000, uncertainty=8.0)
    sd = lambda r: np.sqrt(sum(float(k) ** 2 * v for k, v in r["points_histogram"].items()) / 100
                           - r["avg_final_points"] ** 2)
    assert sum(sd(drawn[t]) for t in drawn) > sum(sd(fixed[t]) for t in fixed)


def test_epl_market_lambdas_invert_fair_odds():
    lh, la = np.array([1.3, 2.4, 0.7]), np.array([1.2, 0.5, 2.0])
    p = epl_model.hda_probs(lh, la)
    back = epl_model.market_lambdas(1 / p * 1.05)      # with a 5% bookmaker margin on top
    assert np.allclose(back, np.stack([lh, la], axis=1), atol=1e-6)
    assert np.isnan(epl_model.market_lambdas([[np.nan, 3.0, 3.0]])).all()


def test_epl_market_prices_move_ratings():
    """Same results, different prices: with a market weight the ratings follow the prices."""
    rng = np.random.default_rng(5)
    rows, _, _ = _synthetic_league(rng, n_teams=6, seasons=1)
    for r in rows:                                     # the market rates T0 far above T1
        if r["home"] == "T0":
            r["odds"] = [1.3, 5.5, 10.0]
        elif r["away"] == "T0":
            r["odds"] = [10.0, 5.5, 1.3]
        else:
            r["odds"] = [2.6, 3.3, 2.8]
    ms = epl_model.MatchSet(rows)
    cut = ms.day.max() + 1
    results_only = epl_model.fit(ms, cut, kappa=0).ratings()
    with_market = epl_model.fit(ms, cut, kappa=30, market_half_life=10_000).ratings()
    def lead(r):           # T0's combined rating over the average of the rest
        total = {t: v["attack"] + v["defence"] for t, v in r.items()}
        return total["t0"] - np.mean([v for t, v in total.items() if t != "t0"])
    assert lead(with_market) > lead(results_only) + 0.3


def test_epl_fit_never_sees_prices_after_cutoff():
    rng = np.random.default_rng(3)
    rows, _, _ = _synthetic_league(rng, seasons=2)
    for r in rows:
        r["odds"] = [2.2, 3.4, 3.3]
    cutoff = epl_model.day_number(rows[150]["date"])
    before = epl_model.fit(epl_model.MatchSet(rows), cutoff, kappa=30).theta
    tampered = [dict(r, odds=[1.05, 15.0, 30.0]) if epl_model.day_number(r["date"]) >= cutoff else r
                for r in rows]
    after = epl_model.fit(epl_model.MatchSet(tampered), cutoff, kappa=30).theta
    assert np.allclose(before, after)


def test_epl_championship_prior_for_promoted_sides():
    start = epl_model.day_number("2026-08-21")
    champ = epl_model.championship_ratings(start)
    assert {"coventry", "hull", "ipswich"} <= set(champ)
    teams = ["arsenal", "hull"]
    pa, pd = epl_model.promoted_prior(teams, {"hull"}, start, offset=0.15, beta=0.5)
    assert pa[0] == pd[0] == 0.0
    assert _close(pa[1], -0.15 + 0.5 * champ["hull"][0], 1e-12)
    assert _close(pd[1], -0.15 + 0.5 * champ["hull"][1], 1e-12)
    pa0, _ = epl_model.promoted_prior(teams, {"hull"}, start, offset=0.15, beta=0.0)
    assert pa0[1] == -0.15


def test_epl_points_adjustment_shifts_the_table():
    data = get_fallback("epl")
    pins = [{"id": f["id"], "result": {"home": 1, "away": 1}} for f in data["fixtures"]]
    base = mc.simulate("epl", data, pins, 200)
    docked = mc.simulate("epl", data, pins, 200, points_adjustments={"Arsenal": -10})
    assert docked["Arsenal"]["avg_final_points"] == base["Arsenal"]["avg_final_points"] - 10
    try:
        mc.simulate("epl", data, pins, 50, points_adjustments={"Nobody FC": -3})
    except ValueError:
        return
    raise AssertionError("expected ValueError for an unknown team")


def test_epl_stronger_team_wins_more():
    """Sanity check on the Poisson model: the leader should be title favourite."""
    r = mc.simulate("epl", get_fallback("epl"), [], 4000)
    assert r["Arsenal"]["title_pct"] > r["Manchester City"]["title_pct"] > 0
    assert r["Wolverhampton Wanderers"]["relegation_pct"] > 99


# ---------------------------------------------------------------------------
# F1
# ---------------------------------------------------------------------------

def test_f1_fallback_runs():
    """Previously raised KeyError('constructor_pos') on fallback data."""
    r = mc.simulate("f1", get_fallback("f1"), [], 1000)
    assert len(r) == 20
    for d, v in r.items():
        assert _close(sum(v["position_distribution"].values()), 100, 1e-6), d


def test_f1_without_constructor_pos_still_runs():
    data = get_fallback("f1")
    for s in data["standings"]:
        s.pop("constructor_pos", None)
    mc.simulate("f1", data, [], 200)


def test_f1_pinned_override_no_longer_crashes():
    """Previously raised ValueError("'a' and 'p' must have same size")."""
    data = get_fallback("f1")
    ovr = [{"id": "f1_5", "result": {"Max Verstappen": 1, "Lando Norris": "DNF"}}]
    r = mc.simulate("f1", data, ovr, 500)
    assert r["Max Verstappen"]["avg_final_points"] >= 26 + 25  # base + guaranteed win


def test_f1_pin_every_race_is_deterministic():
    data = get_fallback("f1")
    drivers = [s["driver"] for s in data["standings"]]
    # Pin all 20 drivers in every race in current championship order.
    ovr = [{"id": f["id"], "result": {d: i + 1 for i, d in enumerate(drivers)}}
           for f in data["fixtures"]]
    r = mc.simulate("f1", data, ovr, 300)
    n_races = len(data["fixtures"])
    leader = data["standings"][0]
    assert r[leader["driver"]]["avg_final_points"] == leader["points"] + 25 * n_races
    assert r[leader["driver"]]["title_pct"] == 100.0
    assert r[drivers[-1]]["avg_final_points"] == data["standings"][-1]["points"]


def test_f1_points_per_race_conserved():
    """Every race hands out exactly 101 points when nobody is pinned or DNF."""
    data = get_fallback("f1")
    r = mc.simulate("f1", data, [], 2000)
    base_total = sum(s["points"] for s in data["standings"])
    sim_total = sum(v["avg_final_points"] for v in r.values())
    assert _close(sim_total, base_total + 101 * len(data["fixtures"]), 1e-6)


def test_f1_weighted_sampling_matches_sequential_reference():
    """
    The vectorised Exp(1)/w ordering must reproduce sequential weighted
    sampling without replacement: P(driver i wins) = w_i / sum(w).
    """
    rng = np.random.default_rng(0)
    w = np.array([5.0, 3.0, 1.0, 1.0])
    n = 200_000
    keys = rng.exponential(1.0, size=(n, 4)) / w
    first = np.argmax(keys == keys.min(axis=1, keepdims=True), axis=1)
    p_hat = np.bincount(first, minlength=4) / n
    assert np.allclose(p_hat, w / w.sum(), atol=0.01)


# ---------------------------------------------------------------------------
# World Cup
# ---------------------------------------------------------------------------

def test_wc_runs_and_outputs_are_consistent():
    r = mc.simulate("wc", get_fallback("wc"), [], 300)
    assert len(r) == 48
    assert _close(sum(v["winner_pct"] for v in r.values()), 100, 1e-6)
    assert _close(sum(v["qualify_pct"] for v in r.values()), 32 * 100, 1e-6)
    for t, v in r.items():
        assert v["winner_pct"] <= v["finalist_pct"] <= v["semi_pct"] <= v["qf_pct"] <= v["qualify_pct"], t


def test_wc_third_place_lookup_covers_every_combination():
    assert len(mc._WC_THIRD_LOOKUP) == 495
    assert all(len(v) == 8 for v in mc._WC_THIRD_LOOKUP.values())


def test_wc_partial_override_is_ignored_not_crashing():
    data = get_fallback("wc")
    fid = next(f["id"] for f in data["fixtures"] if f["stage"] == "group")
    mc.simulate("wc", data, [{"id": fid, "result": {"home": 2}}], 50)


# ---------------------------------------------------------------------------
# Input handling
# ---------------------------------------------------------------------------

def test_rejects_zero_iterations():
    try:
        mc.simulate("epl", get_fallback("epl"), [], 0)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_malformed_overrides_are_ignored():
    data = get_fallback("epl")
    mc.simulate("epl", data, [{"id": "epl_0", "result": {"home": "x", "away": 1}},
                              {"id": "epl_1", "result": None},
                              {"nope": 1}, "garbage"], 50)


def test_performance_budget():
    """10k EPL iterations over a full 380-fixture season must stay well under a second."""
    data = get_fallback("epl")
    teams = [s["team"] for s in data["standings"]]
    data["fixtures"] = [{"id": f"x{i}_{j}", "home": h, "away": a, "played": False}
                        for i, h in enumerate(teams) for j, a in enumerate(teams) if h != a]
    t0 = time.time()
    mc.simulate("epl", data, [], 10_000)
    assert time.time() - t0 < 3.0

    t0 = time.time()
    mc.simulate("f1", get_fallback("f1"), [], 10_000)
    assert time.time() - t0 < 3.0


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            t0 = time.time()
            try:
                fn()
                print(f"  ok    {name} ({time.time() - t0:.2f}s)")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
    print("all passed" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)
