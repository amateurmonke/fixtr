"""Shared data loading, season bookkeeping and scoring for the EPL backtests."""
import csv
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from simulator import epl_model as em  # noqa: E402

RESULTS_DIR = os.path.join(ROOT, "backtest", "results")
FPL_DIR = os.path.join(ROOT, "backtest", "data", "fpl_teams")

# Hyperparameters are chosen on TRAIN only; TEST is scored once, at the end.
# 2013-14 to 2015-16 are warm-up history for the first training fits.
TRAIN = ["2016-17", "2017-18", "2018-19", "2019-20", "2020-21", "2021-22", "2022-23"]
TEST = ["2023-24", "2024-25", "2025-26"]
FPL_SEASONS_TRAIN = ["2019-20", "2020-21", "2021-22", "2022-23"]   # FPL archive starts 2019-20


class History:
    """All bundled matches, aligned with odds, plus per-season lookups."""

    def __init__(self):
        rows = em.load_history()
        self.ms = em.MatchSet(rows)
        ms = self.ms
        odds = {}
        for r in rows:
            key = (em.day_number(r["date"]), em.canon(r["home"]), em.canon(r["away"]))
            try:
                odds[key] = [float(r["odds_h"]), float(r["odds_d"]), float(r["odds_a"])]
            except ValueError:
                pass
        self.odds = np.array([odds.get((d, ms.teams[h], ms.teams[a]), [np.nan] * 3)
                              for d, h, a in zip(ms.day, ms.hi, ms.ai)])
        self.outcome = np.where(ms.hg > ms.ag, 0, np.where(ms.hg == ms.ag, 1, 2))
        self.seasons = sorted(set(ms.season))

    def season_idx(self, season):
        return np.where(self.ms.season == season)[0]

    def season_teams(self, season):
        i = self.season_idx(season)
        return set(self.ms.hi[i]) | set(self.ms.ai[i])

    def previous(self, season):
        k = self.seasons.index(season)
        return self.seasons[k - 1] if k > 0 else None

    def promoted(self, season):
        prev = self.previous(season)
        return self.season_teams(season) - (self.season_teams(prev) if prev else set())

    def weekly_windows(self, season):
        """[(cutoff_day, match indices)] — each week is predicted from data before it."""
        idx = self.season_idx(season)
        days = self.ms.day[idx]
        out, start = [], days.min()
        while start <= days.max():
            win = idx[(days >= start) & (days < start + 7)]
            if len(win):
                out.append((start, win))
            start += 7
        return out


def load_fpl_ratings(season):
    """{canonical team: {att_home, att_away, def_home, def_away}} from the archived pre-season file."""
    path = os.path.join(FPL_DIR, f"{season}.csv")
    if not os.path.exists(path):
        return {}
    with open(path, newline="") as fh:
        return {em.canon(r["name"]): {
            "att_home": float(r["strength_attack_home"]), "att_away": float(r["strength_attack_away"]),
            "def_home": float(r["strength_defence_home"]), "def_away": float(r["strength_defence_away"]),
            "tier": float(r["strength"]),   # FPL's coarse 1-5 rating, the only one it publishes in 2026-27
        } for r in csv.DictReader(fh)}


def standings_before(hist, season, cutoff_day):
    """team → {played, gf, ga, gd, points, form} from this season's matches before cutoff."""
    ms = hist.ms
    idx = hist.season_idx(season)
    table = {ms.teams[t]: {"played": 0, "gf": 0, "ga": 0, "gd": 0, "points": 0, "form": []}
             for t in hist.season_teams(season)}
    for i in idx[ms.day[idx] < cutoff_day]:
        h, a, x, y = ms.teams[ms.hi[i]], ms.teams[ms.ai[i]], ms.hg[i], ms.ag[i]
        for team, gf, ga in ((h, x, y), (a, y, x)):
            s = table[team]
            s["played"] += 1; s["gf"] += gf; s["ga"] += ga; s["gd"] += gf - ga
            s["points"] += 3 if gf > ga else 1 if gf == ga else 0
            s["form"].append("W" if gf > ga else "D" if gf == ga else "L")
    for s in table.values():
        s["form"] = s["form"][-5:]
    return table


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def rps(p, outcome):
    """Ranked Probability Score per match for ordered H/D/A forecasts (lower is better)."""
    o = np.zeros_like(p)
    o[np.arange(len(p)), outcome] = 1
    cp, co = np.cumsum(p, axis=1)[:, :2], np.cumsum(o, axis=1)[:, :2]
    return ((cp - co) ** 2).sum(axis=1) / 2


def log_loss(p, outcome):
    return -np.log(np.clip(p[np.arange(len(p)), outcome], 1e-12, None))


def summarise(p, outcome):
    return {"n": int(len(p)), "rps": float(rps(p, outcome).mean()), "log_loss": float(log_loss(p, outcome).mean())}


def calibration_table(p, outcome, bins=10):
    """Pool H, D and A forecasts; per probability bin: mean forecast vs observed frequency."""
    probs = p.ravel()
    hits = (np.arange(3)[None, :] == outcome[:, None]).ravel().astype(float)
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (probs >= lo) & (probs < hi if hi < 1 else probs <= hi)
        if m.sum() >= 20:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(m.sum()),
                        "forecast": float(probs[m].mean()), "observed": float(hits[m].mean())})
    return out
