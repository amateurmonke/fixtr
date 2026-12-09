"""
Match-level walk-forward backtest for the EPL model.

Every week of every season is predicted from a model fitted only on matches
before that week, then scored against the result with the Ranked Probability
Score (RPS; lower is better) and log loss.

  python backtest/match_level.py tune     choose the Dixon–Coles settings and extras on TRAIN seasons
  python backtest/match_level.py report   score every model once on the held-out TEST seasons
"""
import itertools
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (TRAIN, TEST, FPL_SEASONS_TRAIN, RESULTS_DIR, History, em,  # noqa: E402
                    load_fpl_ratings, standings_before, summarise, rps, calibration_table)
import legacy_model as legacy  # noqa: E402

# Base model: time-weighted Poisson attack/defence ratings (Dixon-Coles without
# the low-score correction, which is tested below as an extra).
GRID = {
    "half_life": [180, 270, 365, 540, 730],
    "ridge": [0.3, 1, 3, 10, 30],
    "promoted_offset": [0.0, 0.15, 0.3],
}
# Priors from FPL's pre-season ratings (2019-20 on), tuned jointly with how hard
# the ratings are pulled toward them and how fast old matches fade.
FPL_GRID = {"fpl_beta": [1.0, 2.0, 3.0], "ridge": [10, 30, 100], "half_life": [180, 270]}
TIER_GRID = {"tier_beta": [0.1, 0.15, 0.25, 0.4], "ridge": [3, 10, 30, 100], "half_life": [180, 270, 365]}
# Market prices of past matches as extra evidence, tuned with the settings they
# interact with (the market already folds in history, so a shorter memory may win).
MARKET_GRID = {"kappa": [30, 100, 300, 1000], "market_half_life": [3, 7, 14, 30], "half_life": [180, 270]}
# Promoted sides' starting rating from their Championship season.
CHAMP_GRID = {"champ_beta": [0.25, 0.5, 0.75, 1.0], "promoted_offset": [0.0, 0.15, 0.3]}
# Promoted sides have no recent Premier League matches, so the ridge is all that
# stops a few early games from defining them: give them their own prior strength.
PROMOTED_GRID = {"promoted_ridge": [3, 10, 30, 100, 300], "promoted_offset": [0.15, 0.25, 0.35]}
# An extra is adopted only if it beats the base model on TRAIN by more than
# this many standard errors of the paired per-match RPS difference.
ADOPT_SE = 2.0
EXTRA_LABELS = {
    "market": "bookmaker prices of past matches as evidence",
    "championship": "promoted sides start from their Championship rating",
    "rho": "Dixon-Coles low-score correction (rho)",
    "form": "last-5 form multiplier",
    "tier_prior": "FPL tier prior",
    "fpl_prior": "FPL detailed-rating prior",
    "promoted_prior": "separate prior strength for promoted sides",
}
TUNING_PATH = os.path.join(RESULTS_DIR, "tuning.json")
REPORT_PATH = os.path.join(RESULTS_DIR, "match_level.json")
NAIVE = "Naive (home/draw/away base rates)"
PREVIOUS = "Previous app model (FPL ratings + goals + form)"
RESULTS_ONLY = "Ratings from results only (7 Dec model)"
APP = "New app model (results + recent market prices)"
BOOK = "Bookmaker closing odds"


# ---------------------------------------------------------------------------
# Models: each returns (match indices, (n, 3) H/D/A probabilities)
# ---------------------------------------------------------------------------

def _fpl_prior(hist, season, beta):
    """Prior means from FPL's pre-season ratings: beta × log(rating / league mean)."""
    ms = hist.ms
    ratings = load_fpl_ratings(season)
    teams = [ms.teams[t] for t in hist.season_teams(season)]
    if not ratings or any(t not in ratings for t in teams):
        missing = [t for t in teams if t not in ratings]
        raise KeyError(f"{season}: no FPL rating for {missing}")
    att = {t: (ratings[t]["att_home"] + ratings[t]["att_away"]) / 2 for t in teams}
    dfn = {t: (ratings[t]["def_home"] + ratings[t]["def_away"]) / 2 for t in teams}
    ma, md = np.mean(list(att.values())), np.mean(list(dfn.values()))
    pa, pd = np.zeros(len(ms.teams)), np.zeros(len(ms.teams))
    for t in teams:
        pa[ms.idx[t]] = beta * np.log(att[t] / ma)
        pd[ms.idx[t]] = beta * np.log(dfn[t] / md)
    return pa, pd


def _tier_prior(hist, season, beta):
    """Prior means from FPL's coarse tier: beta × (tier − league mean) on attack and defence."""
    ms = hist.ms
    ratings = load_fpl_ratings(season)
    teams = [ms.teams[t] for t in hist.season_teams(season)]
    mean = np.mean([ratings[t]["tier"] for t in teams])
    prior = np.zeros(len(ms.teams))
    for t in teams:
        prior[ms.idx[t]] = beta * (ratings[t]["tier"] - mean)
    return prior, prior.copy()


def predict_dc(hist, seasons, half_life, ridge, promoted_offset, use_rho=False, form=False,
               fpl_beta=None, tier_beta=None, promoted_ridge=None, kappa=0.0, champ_beta=0.0,
               market_half_life=60):
    ms = hist.ms
    idx_all, probs = [], []
    for season in seasons:
        promoted = {ms.teams[t] for t in hist.promoted(season)}
        if fpl_beta:
            prior_a, prior_d = _fpl_prior(hist, season, fpl_beta)
        elif tier_beta:
            prior_a, prior_d = _tier_prior(hist, season, tier_beta)
        else:
            start = int(ms.day[hist.season_idx(season)].min())
            prior_a, prior_d = em.promoted_prior(ms.teams, promoted, start, offset=promoted_offset,
                                                 beta=champ_beta, half_life=half_life, ridge=ridge, kappa=kappa,
                                                 market_half_life=market_half_life)
        ridge_vec = np.full(len(ms.teams), float(ridge))
        if promoted_ridge is not None:
            ridge_vec[list(hist.promoted(season))] = promoted_ridge
        init = None
        for cutoff, win in hist.weekly_windows(season):
            f = em.fit(ms, cutoff, half_life=half_life, ridge=ridge_vec, kappa=kappa,
                       market_half_life=market_half_life,
                       prior_a=prior_a, prior_d=prior_d, use_rho=use_rho, init=init)
            init = f.theta
            lh, la = f.lambdas(ms.hi[win], ms.ai[win])
            if form:
                table = standings_before(hist, season, cutoff)
                lh = lh * np.array([legacy.form_factor(table[ms.teams[t]]["form"]) for t in ms.hi[win]])
                la = la * np.array([legacy.form_factor(table[ms.teams[t]]["form"]) for t in ms.ai[win]])
            probs.append(em.hda_probs(lh, la, f.theta[2]))
            idx_all.append(win)
    return np.concatenate(idx_all), np.vstack(probs)


def predict_legacy(hist, seasons):
    """The app's previous model, fed the FPL ratings FPL published before each season."""
    ms = hist.ms
    idx_all, probs = [], []
    for season in seasons:
        ratings = load_fpl_ratings(season)
        if not ratings:
            continue
        for cutoff, win in hist.weekly_windows(season):
            table = standings_before(hist, season, cutoff)
            for t, row in table.items():
                row["fpl_strength"] = ratings[t]
            st = legacy.team_strengths(table)
            lam = np.array([legacy.match_lambdas(st[ms.teams[h]], st[ms.teams[a]])
                            for h, a in zip(ms.hi[win], ms.ai[win])])
            probs.append(em.hda_probs(lam[:, 0], lam[:, 1], 0.0))
            idx_all.append(win)
    return np.concatenate(idx_all), np.vstack(probs)


def predict_naive(hist, seasons):
    """Home/draw/away base rates of the three previous seasons."""
    idx_all, probs = [], []
    for season in seasons:
        k = hist.seasons.index(season)
        past = np.concatenate([hist.season_idx(s) for s in hist.seasons[max(0, k - 3):k]])
        rates = np.bincount(hist.outcome[past], minlength=3) / len(past)
        idx = hist.season_idx(season)
        idx_all.append(idx)
        probs.append(np.tile(rates, (len(idx), 1)))
    return np.concatenate(idx_all), np.vstack(probs)


def predict_bookmaker(hist, seasons):
    """Closing odds (Pinnacle; market average where Pinnacle is missing), margin removed."""
    idx = np.concatenate([hist.season_idx(s) for s in seasons])
    inv = 1.0 / hist.odds[idx]
    return idx, inv / inv.sum(axis=1, keepdims=True)


def score(hist, idx, p):
    return summarise(p, hist.outcome[idx])


# ---------------------------------------------------------------------------
# Tuning (TRAIN only)
# ---------------------------------------------------------------------------

def _paired(hist, ia, pa, ib, pb):
    """Mean per-match RPS improvement of b over a, with its standard error."""
    assert np.array_equal(ia, ib)
    d = rps(pa, hist.outcome[ia]) - rps(pb, hist.outcome[ib])
    return {"gain": float(d.mean()), "se": float(d.std(ddof=1) / np.sqrt(len(d))), "n": int(len(d))}


def tune():
    hist = History()
    t0 = time.time()

    results = []
    configs = list(itertools.product(*GRID.values()))
    for k, values in enumerate(configs, 1):
        cfg = dict(zip(GRID, values))
        idx, p = predict_dc(hist, TRAIN, **cfg)
        results.append({**cfg, **score(hist, idx, p)})
        print(f"  [{k:>2}/{len(configs)}] {cfg}  RPS {results[-1]['rps']:.5f}  ({time.time() - t0:.0f}s)", flush=True)
    best = min(results, key=lambda r: r["rps"])
    base = {k: best[k] for k in GRID}
    print("base model (results only):", best)

    # Forward selection: each extra is tuned and tested on top of the model as
    # it stands, and kept only if it clears the bar.  Order: the two that bring
    # in new information first, then the earlier ideas re-tested on top.
    def best_of(model, grid, seasons):
        rows = []
        for values in itertools.product(*grid.values()):
            cfg = dict(zip(grid, values))
            idx, p = predict_dc(hist, seasons, **dict(model, **cfg))
            rows.append({**cfg, **score(hist, idx, p)})
        top = min(rows, key=lambda r: r["rps"])
        return {k: top[k] for k in grid}, rows

    candidates = [
        ("market", TRAIN, MARKET_GRID),
        ("championship", TRAIN, CHAMP_GRID),
        ("rho", TRAIN, {"use_rho": [True]}),
        ("form", TRAIN, {"form": [True]}),
        ("promoted_prior", TRAIN, PROMOTED_GRID),
        ("tier_prior", FPL_SEASONS_TRAIN, TIER_GRID),
        ("fpl_prior", FPL_SEASONS_TRAIN, FPL_GRID),
    ]
    extras, app, steps = {}, dict(base), []
    for name, seasons, grid in candidates:
        kw, rows = best_of(app, grid, seasons)
        ib, pb = predict_dc(hist, seasons, **app)
        ie, pe = predict_dc(hist, seasons, **dict(app, **kw))
        e = _paired(hist, ib, pb, ie, pe)
        e.update(config=kw, seasons=seasons, adopted=e["gain"] > ADOPT_SE * e["se"], tested_on=dict(app))
        if len(rows) > 1:
            e["grid"] = rows
        extras[name] = e
        if e["adopted"]:
            app.update(kw)
            steps.append({"name": name, "config": dict(app)})
        print(f"  {EXTRA_LABELS[name]:<52} gain {e['gain']:+.5f} ± {e['se']:.5f}  "
              f"{'ADOPTED' if e['adopted'] else 'rejected'}  {kw}  ({time.time() - t0:.0f}s)", flush=True)

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(TUNING_PATH, "w") as fh:
        json.dump({"train_seasons": TRAIN, "grid": GRID, "results": results, "base": best,
                   "adopt_rule": f"gain > {ADOPT_SE} paired s.e. on TRAIN, tested on top of the model so far",
                   "extras": extras, "steps": steps, "app_config": app}, fh, indent=1)
    print("app model:", app)
    print(f"wrote {os.path.relpath(TUNING_PATH)}")


# ---------------------------------------------------------------------------
# Report (TEST, scored once)
# ---------------------------------------------------------------------------

def report():
    with open(TUNING_PATH) as fh:
        tuning = json.load(fh)
    app = tuning["app_config"]
    hist = History()

    base = {k: tuning["base"][k] for k in GRID}
    models = {
        NAIVE: predict_naive(hist, TEST),
        PREVIOUS: predict_legacy(hist, TEST),
        RESULTS_ONLY: predict_dc(hist, TEST, **base),
    }
    for step in tuning["steps"][:-1]:
        models[f"  + {EXTRA_LABELS[step['name']]}"] = predict_dc(hist, TEST, **step["config"])
    models[APP] = predict_dc(hist, TEST, **app)
    for name, e in tuning["extras"].items():
        if not e["adopted"]:
            models[f"  + {EXTRA_LABELS[name]} (rejected in training)"] = predict_dc(hist, TEST, **dict(app, **e["config"]))
    models[BOOK] = predict_bookmaker(hist, TEST)

    out = {"test_seasons": TEST, "app_config": app, "models": {}}
    for name, (idx, p) in models.items():
        o = hist.outcome[idx]
        seasons = hist.ms.season[idx]
        early = np.zeros(len(idx), bool)            # first 8 weeks of each season
        for s in TEST:
            first = hist.ms.day[hist.season_idx(s)].min()
            early |= (seasons == s) & (hist.ms.day[idx] < first + 56)
        out["models"][name] = {
            "all": summarise(p, o),
            "by_season": {s: summarise(p[seasons == s], o[seasons == s]) for s in TEST},
            "first_8_weeks": summarise(p[early], o[early]), "rest": summarise(p[~early], o[~early]),
        }
    naive_rps, book_rps = (out["models"][k]["all"]["rps"] for k in (NAIVE, BOOK))
    for m in out["models"].values():
        m["gap_closed"] = (naive_rps - m["all"]["rps"]) / (naive_rps - book_rps)

    out["calibration"] = {name: calibration_table(models[name][1], hist.outcome[models[name][0]])
                          for name in (APP, RESULTS_ONLY, PREVIOUS, BOOK)}

    def aligned(name):
        idx, p = models[name]
        order = np.argsort(idx)
        return idx[order], p[order]
    out["paired_vs_app"] = {name: _paired(hist, *aligned(name), *aligned(APP))
                            for name in (PREVIOUS, RESULTS_ONLY, BOOK)}

    with open(REPORT_PATH, "w") as fh:
        json.dump(out, fh, indent=1)

    print(f"\nTEST seasons {', '.join(TEST)}: {out['models'][NAIVE]['all']['n']} matches")
    print(f"app model config: {app}\n")
    print(f"{'model':<62} {'RPS':>7} {'logloss':>8} {'gap closed':>11} {'RPS wk1-8':>10} {'RPS rest':>9}")
    for name, m in out["models"].items():
        print(f"{name:<62} {m['all']['rps']:7.4f} {m['all']['log_loss']:8.4f} {m['gap_closed']:10.0%} "
              f"{m['first_8_weeks']['rps']:10.4f} {m['rest']['rps']:9.4f}")
    for name, d in out["paired_vs_app"].items():
        print(f"\nApp model vs {name}, paired: RPS lower by {d['gain']:+.4f} ± {d['se']:.4f} (1 s.e.)")
    print("\nCalibration (H/D/A pooled): forecast -> observed")
    for row_a, row_b in zip(out["calibration"][APP], out["calibration"][BOOK]):
        print(f"  {row_a['bin']}: app {row_a['forecast']:.3f} -> {row_a['observed']:.3f} (n={row_a['n']:>4})")
    print(f"\nwrote {os.path.relpath(REPORT_PATH)}")


if __name__ == "__main__":
    {"tune": tune, "report": report}[sys.argv[1] if len(sys.argv) > 1 else "report"]()
