"""
Season-level backtest: are the simulator's table probabilities calibrated?

From three points in each past season (about gameweeks 10, 19 and 29) the app's
own simulator plays out the rest of the season, using only results known at
that date.  Each team's predicted distribution over final positions is scored
against where it actually finished:

  log score   −log P(actual final position), averaged over teams (lower is better)
  Brier       for the title, top four and relegation (lower is better)

The one setting chosen here is the scale on the rating uncertainty
(epl_model.UNCERTAINTY_SCALE): 0 treats the fitted ratings as exact in every
simulated season; 1 draws each season's ratings from the fit's Laplace
approximation.  It is chosen on TRAIN seasons and reported once on TEST.

  python backtest/season_level.py
"""
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import TRAIN, TEST, RESULTS_DIR, em  # noqa: E402
from scrapers.epl import _compute_standings  # noqa: E402
from simulator import monte_carlo as mc  # noqa: E402

SCALES = [0.0, 1.0, 2.0, 4.0, 8.0, 16.0]
CHECKPOINTS = [100, 190, 290]          # matches played ≈ gameweeks 10, 19, 29
ITERATIONS = 10_000
EVENTS = {"title": lambda pos: pos == 1, "top4": lambda pos: pos <= 4, "relegation": lambda pos: pos >= 18}
REPORT_PATH = os.path.join(RESULTS_DIR, "season_level.json")
# Points deductions imposed by the Premier League, with the date each took
# effect: (team key, date, points).  Everton's 10 were cut to 6 on appeal.
DEDUCTIONS = [
    ("everton", "2023-11-17", -10),
    ("everton", "2024-02-26", +4),
    ("nott'm forest", "2024-03-18", -4),
    ("everton", "2024-04-08", -2),
]


def _deduct(standings, season_rows, before):
    """Apply deductions in force before `before` (ISO date) to a season's table and re-rank it."""
    first, last = season_rows[0]["date"], season_rows[-1]["date"]
    for team, day, pts in DEDUCTIONS:
        if first <= day <= last and day < before:
            for s in standings:
                if s["team"] == team:
                    s["points"] += pts
    standings.sort(key=lambda s: (-s["points"], -s["gd"], -s["gf"], s["team"]))
    for i, s in enumerate(standings):
        s["position"] = i + 1
    return standings


def _season_rows(season):
    rows = [r for r in em.load_history() if r["season"] == season]
    return sorted(rows, key=lambda r: (r["date"], r["home"]))


def _fixtures(rows, played_before):
    out = []
    for k, r in enumerate(rows):
        f = {"id": f"m{k}", "home": em.canon(r["home"]), "away": em.canon(r["away"]),
             "date": r["date"], "played": r["date"] < played_before}
        if f["played"]:
            f["home_score"], f["away_score"] = int(r["hg"]), int(r["ag"])
        out.append(f)
    return out


def snapshots(season):
    """[(label, data in the app's format)] plus {team: actual final position}."""
    rows = _season_rows(season)
    teams = sorted({em.canon(r["home"]) for r in rows})
    final = {s["team"]: s["position"]
             for s in _deduct(_compute_standings(_fixtures(rows, "9999"), teams), rows, "9999")}
    snaps = []
    for n in CHECKPOINTS:
        # Cut on a date boundary so no match on the cut-off day is half known.
        cut = rows[n]["date"]
        fixtures = _fixtures(rows, cut)
        snaps.append((f"{season} after {sum(f['played'] for f in fixtures)} matches",
                      {"standings": _deduct(_compute_standings(fixtures, teams), rows, cut), "fixtures": fixtures}))
    return snaps, final


def score_snapshot(data, final, scale):
    res = mc.simulate("epl", data, [], ITERATIONS, uncertainty=scale)
    out = {"log": [], **{e: [] for e in EVENTS}}
    for team, pos in final.items():
        dist = {int(k): v / 100 for k, v in res[team]["position_distribution"].items()}
        out["log"].append(-np.log(max(dist.get(pos, 0.0), 1e-4)))
        for e, hit in EVENTS.items():
            p = sum(v for k, v in dist.items() if hit(k))
            out[e].append((p, float(hit(pos))))
    return out


def evaluate(seasons, scales):
    acc = {s: {"log": [], **{e: [] for e in EVENTS}} for s in scales}
    for season in seasons:
        snaps, final = snapshots(season)
        for label, data in snaps:
            for s in scales:
                r = score_snapshot(data, final, s)
                for k in acc[s]:
                    acc[s][k].extend(r[k])
        print(f"  {season} done", flush=True)
    summary = {}
    for s, a in acc.items():
        summary[s] = {"log_score": float(np.mean(a["log"])), "n_team_predictions": len(a["log"])}
        for e in EVENTS:
            p, y = np.array(a[e]).T
            summary[s][f"brier_{e}"] = float(((p - y) ** 2).mean())
    return summary, acc


def calibration(pairs):
    """Pooled title/top-4/relegation forecasts: mean forecast vs observed frequency per bin."""
    p, y = np.array(pairs).T
    edges = [0, 0.02, 0.1, 0.3, 0.5, 0.7, 0.9, 0.98, 1.0001]
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum():
            out.append({"bin": f"{lo:.2f}-{min(hi, 1):.2f}", "n": int(m.sum()),
                        "forecast": float(p[m].mean()), "observed": float(y[m].mean())})
    return out


def main():
    t0 = time.time()
    print("TRAIN: choosing the uncertainty scale")
    train, _ = evaluate(TRAIN, SCALES)
    best = min(SCALES, key=lambda s: train[s]["log_score"])
    for s in SCALES:
        print(f"  scale {s:>3}: log score {train[s]['log_score']:.4f}  Brier title {train[s]['brier_title']:.4f}  "
              f"top4 {train[s]['brier_top4']:.4f}  relegation {train[s]['brier_relegation']:.4f}")
    print(f"chosen scale: {best}  ({time.time() - t0:.0f}s)")

    print("TEST: point estimate vs chosen scale")
    test, acc = evaluate(TEST, sorted({0.0, best}))
    pooled = {s: [pair for e in EVENTS for pair in acc[s][e]] for s in acc}
    d = np.array(acc[0.0]["log"]) - np.array(acc[best]["log"])     # same teams, same order
    paired = {"log_score_gain": float(d.mean()), "se": float(d.std(ddof=1) / np.sqrt(len(d))), "n": int(len(d))}
    out = {"train_seasons": TRAIN, "test_seasons": TEST, "checkpoints_matches_played": CHECKPOINTS,
           "iterations": ITERATIONS, "train": {str(k): v for k, v in train.items()}, "chosen_scale": best,
           "test": {str(k): v for k, v in test.items()}, "test_paired_vs_point_estimate": paired,
           "test_calibration": {str(s): calibration(pooled[s]) for s in pooled}}
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(REPORT_PATH, "w") as fh:
        json.dump(out, fh, indent=1)
    for s in sorted(test):
        print(f"  scale {s:>3}: log score {test[s]['log_score']:.4f}  Brier title {test[s]['brier_title']:.4f}  "
              f"top4 {test[s]['brier_top4']:.4f}  relegation {test[s]['brier_relegation']:.4f}")
    print(f"  scale {best} vs 0, paired: log score better by {paired['log_score_gain']:+.4f} ± {paired['se']:.4f} (1 s.e.)")
    for s in sorted(pooled):
        print(f"  calibration at scale {s} (title/top-4/relegation pooled):")
        for row in out["test_calibration"][str(s)]:
            print(f"    {row['bin']}: forecast {row['forecast']:.3f}  observed {row['observed']:.3f}  (n={row['n']})")
    print(f"wrote {os.path.relpath(REPORT_PATH)}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
