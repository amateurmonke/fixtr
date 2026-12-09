"""
Dixon–Coles-style model for Premier League scores.

Goals for each side are Poisson with

    log λ_home = μ + h + attack[home] − defence[away]
    log λ_away = μ     + attack[away] − defence[home]

Parameters are fitted by maximising a time-weighted likelihood over past
matches (Dixon & Coles, 1997): a match `age` days old counts
0.5 ** (age / HALF_LIFE_DAYS), so last season still carries most of the weight
in August and this season takes over as it goes.  A ridge penalty pulls every
rating toward a prior mean: 0 (average) for established teams and
−PROMOTED_OFFSET for newly promoted ones, which also pins down the model's
otherwise free overall level.

The market as evidence: a played match's closing odds imply expected goals for
each side (market_lambdas).  The fit treats them as MARKET_WEIGHT extra Poisson
observations that fade with their own, much shorter half-life, so ratings
follow the bookmakers' recent view of each team and the results fill in where
there are no prices.  This is what tells the model that a promoted side's hot
start was mostly luck, or that a side is better than its results.  It uses
only prices of matches already played, so it never sees a price the forecast
couldn't have known.

Dixon & Coles also re-weight the four low scores 0-0, 1-0, 0-1 and 1-1 with a
parameter ρ.  It is implemented (use_rho=True) but off: in the walk-forward
backtest it made training-season forecasts slightly worse, as did a form
multiplier, priors from FPL's squad ratings and a Championship-based start for
promoted sides (CHAMP_BETA, implemented but off).  The constants below were
chosen on training seasons 2016-17 to 2022-23 and then scored once on 2023-24
to 2025-26; see backtest/ and backtest/results/.

Uncertainty: the inverse Hessian of the penalised negative log-likelihood at
the optimum (Laplace approximation) gives a covariance for every parameter, so
the simulator can draw a different plausible set of team strengths for each
simulated season instead of treating the point estimate as exact.
"""
import csv
import math
import os
from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy.optimize import minimize

_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "history")
HISTORY_PATH = os.path.join(_DATA_DIR, "epl_results.csv")
CHAMPIONSHIP_PATH = os.path.join(_DATA_DIR, "championship_results.csv")

# Tuned in backtest/match_level.py (see backtest/results/tuning.json).
HALF_LIFE_DAYS  = 270.0
RIDGE           = 3.0
PROMOTED_OFFSET = 0.15     # promoted sides' prior: ~14% fewer goals scored, ~16% more conceded
PROMOTED_RIDGE  = RIDGE    # prior strength for promoted sides, who have no recent PL matches
USE_RHO         = False
# Bookmakers' closing odds for a played match imply expected goals for each
# side; the fit counts them as MARKET_WEIGHT extra observations next to the
# actual score (0 = results only).  They carry what results cannot: squad
# quality, injuries, line-ups and how much of a run was luck.
MARKET_WEIGHT   = 300.0
MARKET_HALF_LIFE_DAYS = 14.0   # prices already summarise the past, so only recent ones count
# Promoted sides start from their Championship rating times CHAMP_BETA (the
# Championship is weaker, so its ratings shrink on the way up), on top of
# -PROMOTED_OFFSET.  0 = every promoted side starts the same.  Off: with market
# prices in the fit, a promoted side is rated by the market after its first
# match, and the backtest found no gain from the Championship start.
CHAMP_BETA      = 0.0
# Scale on the Laplace covariance when drawing team strengths per simulated
# season; chosen in backtest/season_level.py.  0 switches the draws off.
UNCERTAINTY_SCALE = 1.0
# Promoted sides are less predictable than their market-priced ratings suggest
# (unknown level, January signings, adapting to the league): each simulated
# season shifts a promoted side's overall strength (attack and defence alike)
# by a normal draw with this standard deviation.  Off: on training seasons any
# value from 0.1 to 0.4 made promoted sides' final-position forecasts worse
# (log score -0.108 ± 0.035 at 0.2), and match by match promoted sides earn
# no more points than the model predicts (0.904 a game against 0.943).
PROMOTED_EXTRA_SD = 0.0

RHO_BOUNDS = (-0.2, 0.2)
MAX_GOALS  = 10           # score grid for match probabilities (mass beyond is negligible)
_MAX_AGE_HALF_LIVES = 6   # matches older than this carry < 2% weight; skip them
PROMOTION_LOOKBACK_DAYS = 300   # previous season only: a side relegated two seasons ago counts as promoted

# ---------------------------------------------------------------------------
# Team names: football-data, FPL and the bundled fallback spell clubs differently
# ---------------------------------------------------------------------------

_ALIASES = {
    "man utd": "man united", "manchester united": "man united", "manchester utd": "man united",
    "manchester city": "man city",
    "spurs": "tottenham", "tottenham hotspur": "tottenham",
    "wolverhampton wanderers": "wolves", "wolverhampton": "wolves",
    "nottingham forest": "nott'm forest", "nottm forest": "nott'm forest",
    "brighton & hove albion": "brighton", "brighton and hove albion": "brighton",
    "brighton hove albion": "brighton",
    "sheffield utd": "sheffield united",
    "west bromwich albion": "west brom", "west bromwich": "west brom",
    "queens park rangers": "qpr",
    "afc bournemouth": "bournemouth",
}
_SUFFIXES = (" city", " town", " united", " utd", " hotspur", " albion", " wanderers", " afc", " fc")
_KEEP = {"man united", "man city", "sheffield united", "west ham united"}


def canon(name):
    """Canonical lower-case club key shared by every data source."""
    n = " ".join(str(name).lower().replace(".", "").split())
    n = _ALIASES.get(n, n)
    if n in _KEEP:
        return "west ham" if n == "west ham united" else n
    for suf in _SUFFIXES:
        if n.endswith(suf) and len(n) > len(suf):
            n = n[: -len(suf)]
            break
    return _ALIASES.get(n, n)


def day_number(d):
    """ISO date string or date → integer day (proleptic ordinal)."""
    if isinstance(d, date):
        return d.toordinal()
    return date.fromisoformat(str(d)[:10]).toordinal()


# ---------------------------------------------------------------------------
# Match data
# ---------------------------------------------------------------------------

class MatchSet:
    """Played matches as numpy arrays, with a growing list of canonical team keys."""

    def __init__(self, rows=()):
        self.teams, self.idx = [], {}
        days, hi, ai, hg, ag, seasons, keys, kept = [], [], [], [], [], [], set(), []
        for r in rows:
            h, a, d = canon(r["home"]), canon(r["away"]), day_number(r["date"])
            key = (d, h, a)
            if key in keys:
                continue
            keys.add(key)
            kept.append(r)
            days.append(d); hi.append(self.team(h)); ai.append(self.team(a))
            hg.append(int(r["hg"])); ag.append(int(r["ag"])); seasons.append(r.get("season", ""))
        # Market-implied expected goals, cached on the row (history rows are
        # shared, so each is solved once per process).
        need = [r for r in kept if "_mkt" not in r]
        if need:
            for r, mk in zip(need, market_lambdas(np.array([_row_odds(r) for r in need], dtype=float))):
                r["_mkt"] = (float(mk[0]), float(mk[1]))
        mkt = np.array([r["_mkt"] for r in kept], dtype=float).reshape(-1, 2)
        order = np.argsort(np.array(days, dtype=np.int64), kind="stable")
        self.xm, self.ym = mkt[order, 0], mkt[order, 1]
        self.day = np.array(days, dtype=np.int64)[order]
        self.hi = np.array(hi, dtype=np.intp)[order]
        self.ai = np.array(ai, dtype=np.intp)[order]
        self.hg = np.array(hg, dtype=np.int64)[order]
        self.ag = np.array(ag, dtype=np.int64)[order]
        self.season = np.array(seasons, dtype=object)[order]
        self.keys = keys

    def team(self, key):
        if key not in self.idx:
            self.idx[key] = len(self.teams)
            self.teams.append(key)
        return self.idx[key]

    def __len__(self):
        return len(self.day)


def _row_odds(r):
    """[home, draw, away] decimal odds of a row, NaN when it has none."""
    vals = r.get("odds") or [r.get("odds_h"), r.get("odds_d"), r.get("odds_a")]
    try:
        return [float(v) for v in vals]
    except (TypeError, ValueError):
        return [math.nan] * 3


_history_cache = {}


def load_history(path=HISTORY_PATH):
    """Rows of the bundled results file (cached)."""
    if path not in _history_cache:
        with open(path, newline="") as fh:
            _history_cache[path] = list(csv.DictReader(fh))
    return _history_cache[path]


def promoted_teams(ms, team_keys, season_start_day):
    """Teams with no Premier League match in the year before the season started."""
    lo = season_start_day - PROMOTION_LOOKBACK_DAYS
    recent = (ms.day >= lo) & (ms.day < season_start_day)
    seen = set(ms.hi[recent]) | set(ms.ai[recent])
    return {t for t in team_keys if ms.idx.get(t) not in seen}


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------

def _objective(theta, hi, ai, X, Y, Mw, w, K, prior_a, prior_d, ridge, masks):
    """
    Penalised negative log-likelihood and its gradient.  Per match, X and Y are
    the weighted goals plus the weighted market-implied expected goals, and Mw
    is the total weight on that match (results weight w plus market weight), so
    each match counts as its score plus, where it has odds, extra Poisson
    "observations" at the market's expected goals.  w alone weights the ρ term.
    """
    mu, h, rho = theta[0], theta[1], theta[2]
    a, d = theta[3:3 + K], theta[3 + K:3 + 2 * K]
    log_l = mu + h + a[hi] - d[ai]
    log_n = mu + a[ai] - d[hi]
    lam, nu = np.exp(log_l), np.exp(log_n)

    ll = (X * log_l - Mw * lam + Y * log_n - Mw * nu).sum()
    gl = X - Mw * lam
    gn = Y - Mw * nu
    g_rho = 0.0

    if masks is not None:                 # ρ is free (None when fixed at 0)
        m00, m01, m10, m11 = masks
        t00 = np.maximum(1 - lam[m00] * nu[m00] * rho, 1e-10)
        t01 = np.maximum(1 + lam[m01] * rho, 1e-10)
        t10 = np.maximum(1 + nu[m10] * rho, 1e-10)
        t11 = max(1 - rho, 1e-10)
        ll += ((w[m00] * np.log(t00)).sum() + (w[m01] * np.log(t01)).sum()
               + (w[m10] * np.log(t10)).sum() + w[m11].sum() * math.log(t11))
        c00 = -w[m00] * lam[m00] * nu[m00] * rho / t00
        gl[m00] += c00; gn[m00] += c00
        gl[m01] += w[m01] * lam[m01] * rho / t01
        gn[m10] += w[m10] * nu[m10] * rho / t10
        g_rho = (-(w[m00] * lam[m00] * nu[m00] / t00).sum()
                 + (w[m01] * lam[m01] / t01).sum()
                 + (w[m10] * nu[m10] / t10).sum()
                 - w[m11].sum() / t11)

    da_, dd_ = a - prior_a, d - prior_d
    f = -ll + 0.5 * ((ridge * da_ ** 2).sum() + (ridge * dd_ ** 2).sum())

    grad = np.empty_like(theta)
    grad[0] = -(gl.sum() + gn.sum())
    grad[1] = -gl.sum()
    grad[2] = -g_rho
    grad[3:3 + K] = -(np.bincount(hi, gl, K) + np.bincount(ai, gn, K)) + ridge * da_
    grad[3 + K:] = (np.bincount(ai, gl, K) + np.bincount(hi, gn, K)) + ridge * dd_
    return f, grad


@dataclass
class DCFit:
    teams: list            # canonical team keys, index = position in attack/defence
    theta: np.ndarray      # [μ, h, ρ, attack…, defence…]
    cov: np.ndarray = None
    n_matches: int = 0
    use_rho: bool = False
    extra_sd: np.ndarray = None     # per-team extra strength s.d. for each simulated season

    @property
    def K(self):
        return len(self.teams)

    @property
    def idx(self):
        return {t: i for i, t in enumerate(self.teams)}

    def ratings(self):
        K = self.K
        return {t: {"attack": float(self.theta[3 + i]), "defence": float(self.theta[3 + K + i])}
                for i, t in enumerate(self.teams)}

    def lambdas(self, hi, ai, theta=None):
        """Expected goals for fixtures (hi, ai); theta may be (P,) or a batch (c, P)."""
        th = self.theta if theta is None else theta
        K = self.K
        mu, h = th[..., 0:1], th[..., 1:2]
        a, d = th[..., 3:3 + K], th[..., 3 + K:3 + 2 * K]
        lh = np.exp(mu + h + np.take(a, hi, axis=-1) - np.take(d, ai, axis=-1))
        la = np.exp(mu + np.take(a, ai, axis=-1) - np.take(d, hi, axis=-1))
        return lh, la

    @property
    def draws_needed(self):
        return self.extra_sd is not None and bool(self.extra_sd.any())

    def sample_theta(self, rng, n, scale=1.0):
        """
        n parameter draws: the Laplace approximation (scaled), ρ kept in bounds,
        plus each team's extra strength shift (extra_sd) shared by its attack
        and defence.
        """
        if self.cov is None or scale <= 0:
            draws = np.broadcast_to(self.theta, (n, len(self.theta))).copy()
        else:
            if not hasattr(self, "_chol"):
                self._chol = np.linalg.cholesky(self.cov)
            z = rng.standard_normal((n, len(self.theta)))
            draws = self.theta + scale * z @ self._chol.T
            draws[:, 2] = np.clip(draws[:, 2], *RHO_BOUNDS) if self.use_rho else 0.0
        if self.draws_needed:
            K = self.K
            shift = rng.standard_normal((n, K)) * self.extra_sd
            draws[:, 3:3 + K] += shift
            draws[:, 3 + K:3 + 2 * K] += shift
        return draws


def fit(ms, cutoff_day, *, half_life=None, ridge=None, prior_a=None, prior_d=None,
        use_rho=USE_RHO, with_cov=False, init=None, kappa=None, market_half_life=None):
    """
    Fit on every match in `ms` strictly before cutoff_day, weighted by age.
    prior_a / prior_d: per-team prior means (length = len(ms.teams)), default 0.
    ridge: one strength for every team, or a per-team array.
    kappa: weight on market-implied expected goals (default MARKET_WEIGHT), which
    fade with their own half-life (default MARKET_HALF_LIFE_DAYS).
    """
    half_life = HALF_LIFE_DAYS if half_life is None else half_life
    K = len(ms.teams)
    ridge = np.broadcast_to(np.asarray(RIDGE if ridge is None else ridge, dtype=float), (K,))
    sel = (ms.day < cutoff_day) & (ms.day >= cutoff_day - _MAX_AGE_HALF_LIVES * half_life)
    hi, ai, x, y = ms.hi[sel], ms.ai[sel], ms.hg[sel], ms.ag[sel]
    w = 0.5 ** ((cutoff_day - ms.day[sel]) / half_life)
    prior_a = np.zeros(K) if prior_a is None else np.asarray(prior_a, dtype=float)
    prior_d = np.zeros(K) if prior_d is None else np.asarray(prior_d, dtype=float)
    masks = (((x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1))
             if use_rho else None)
    kappa = MARKET_WEIGHT if kappa is None else float(kappa)
    xm, ym = ms.xm[sel], ms.ym[sel]
    has = np.isfinite(xm) & np.isfinite(ym)
    if kappa and has.any():
        # Independent Poisson prices fewer draws than the market does, so
        # matching its win probabilities understates total goals.  Keep the
        # market's relative strengths, at the window's actual scoring rate.
        xm = xm * (w[has] * x[has]).sum() / (w[has] * xm[has]).sum()
        ym = ym * (w[has] * y[has]).sum() / (w[has] * ym[has]).sum()
    market_half_life = MARKET_HALF_LIFE_DAYS if market_half_life is None else market_half_life
    wm = np.where(has, kappa * 0.5 ** ((cutoff_day - ms.day[sel]) / market_half_life), 0.0)
    X, Y, Mw = w * x + wm * np.nan_to_num(xm), w * y + wm * np.nan_to_num(ym), w + wm

    if init is not None and len(init) == 3 + 2 * K:
        theta0 = np.array(init, dtype=float)
    else:
        theta0 = np.concatenate([[math.log(1.35), 0.25, 0.0], prior_a, prior_d])
    if not use_rho:
        theta0[2] = 0.0
    bounds = [(None, None), (None, None), RHO_BOUNDS if use_rho else (0.0, 0.0)] + [(None, None)] * (2 * K)
    args = (hi, ai, X, Y, Mw, w, K, prior_a, prior_d, ridge, masks)
    res = minimize(_objective, theta0, args=args, jac=True, method="L-BFGS-B", bounds=bounds,
                   options={"maxiter": 500})
    out = DCFit(teams=list(ms.teams), theta=res.x, n_matches=int(sel.sum()), use_rho=use_rho)
    if with_cov:
        out.cov = _laplace_cov(res.x, args, use_rho)
    return out


def _laplace_cov(theta, args, use_rho, eps=1e-5):
    """Inverse of the numerical Hessian (central differences of the analytic gradient)."""
    P = len(theta)
    H = np.empty((P, P))
    for j in range(P):
        e = np.zeros(P); e[j] = eps
        H[:, j] = (_objective(theta + e, *args)[1] - _objective(theta - e, *args)[1]) / (2 * eps)
    H = 0.5 * (H + H.T)
    if not use_rho:                      # ρ fixed at 0: no uncertainty in it
        H[2, :] = H[:, 2] = 0.0
        H[2, 2] = 1e12
    cov = np.linalg.inv(H + 1e-9 * np.eye(P))
    cov = 0.5 * (cov + cov.T)
    # Guard against tiny negative eigenvalues from finite differences
    vals, vecs = np.linalg.eigh(cov)
    return (vecs * np.clip(vals, 1e-12, None)) @ vecs.T


# ---------------------------------------------------------------------------
# Probabilities and sampling
# ---------------------------------------------------------------------------

_G = np.arange(MAX_GOALS + 1)
_LOG_FACT = np.array([math.lgamma(k + 1) for k in _G])


def hda_probs(lh, la, rho=0.0):
    """(m, 3) home/draw/away probabilities for arrays of expected goals."""
    lh, la = np.atleast_1d(lh).astype(float), np.atleast_1d(la).astype(float)
    ph = np.exp(_G * np.log(lh)[:, None] - lh[:, None] - _LOG_FACT)
    pa = np.exp(_G * np.log(la)[:, None] - la[:, None] - _LOG_FACT)
    joint = ph[:, :, None] * pa[:, None, :]               # [m, home goals, away goals]
    joint[:, 0, 0] *= 1 - lh * la * rho
    joint[:, 0, 1] *= 1 + lh * rho
    joint[:, 1, 0] *= 1 + la * rho
    joint[:, 1, 1] *= 1 - rho
    home = np.tril(joint, -1).sum(axis=(1, 2))
    draw = np.trace(joint, axis1=1, axis2=2)
    away = np.triu(joint, 1).sum(axis=(1, 2))
    p = np.stack([home, draw, away], axis=1)
    return p / p.sum(axis=1, keepdims=True)


def market_lambdas(odds, iterations=40):
    """
    (n, 3) decimal home/draw/away odds -> (n, 2) expected goals (home, away)
    whose independent-Poisson home and away win probabilities match the
    odds once the bookmaker's margin is removed.  Rows without valid odds
    come back NaN.  Solved by Newton's method on log expected goals.
    """
    odds = np.asarray(odds, dtype=float).reshape(-1, 3)
    out = np.full((len(odds), 2), np.nan)
    ok = np.all(odds > 1.0, axis=1)
    if not ok.any():
        return out
    p = 1.0 / odds[ok]
    p /= p.sum(axis=1, keepdims=True)
    target = p[:, [0, 2]]
    sup = p[:, 0] - p[:, 2]
    z = np.stack([np.log(1.4) + 0.9 * sup, np.log(1.1) - 0.9 * sup], axis=1)
    eps = 1e-5
    for _ in range(iterations):
        f0 = hda_probs(np.exp(z[:, 0]), np.exp(z[:, 1]))[:, [0, 2]] - target
        J = np.empty((len(z), 2, 2))
        for j in range(2):
            zj = z.copy(); zj[:, j] += eps
            J[:, :, j] = (hda_probs(np.exp(zj[:, 0]), np.exp(zj[:, 1]))[:, [0, 2]] - target - f0) / eps
        step = np.linalg.solve(J, f0[:, :, None])[:, :, 0]
        z -= np.clip(step, -0.5, 0.5)
        if np.abs(f0).max() < 1e-7:
            break
    out[ok] = np.exp(z)
    return out


def _tau(x, y, lh, la, rho):
    t = np.ones_like(lh)
    m = (x == 0) & (y == 0); t[m] = 1 - lh[m] * la[m] * rho[m]
    m = (x == 0) & (y == 1); t[m] = 1 + lh[m] * rho[m]
    m = (x == 1) & (y == 0); t[m] = 1 + la[m] * rho[m]
    m = (x == 1) & (y == 1); t[m] = 1 - rho[m]
    return t


def sample_scores(rng, lh, la, rho):
    """
    Draw Dixon–Coles scores for arrays of expected goals.  Propose independent
    Poisson scores and accept with probability τ/max τ (rejection sampling);
    τ only differs from 1 on four low scores, so almost every proposal is kept.
    """
    lh = np.asarray(lh, dtype=float)
    la = np.broadcast_to(la, lh.shape).astype(float)
    rho = np.broadcast_to(rho, lh.shape).astype(float)
    x = rng.poisson(lh)
    y = rng.poisson(la)
    if not rho.any():
        return x, y
    bound = np.maximum.reduce([np.ones_like(lh), 1 - lh * la * rho, 1 + lh * rho, 1 + la * rho, 1 - rho])
    flat = np.arange(lh.size)
    lhf, laf, rhof, bf = lh.ravel(), la.ravel(), rho.ravel(), bound.ravel()
    xf, yf = x.ravel(), y.ravel()
    while flat.size:
        t = _tau(xf[flat], yf[flat], lhf[flat], laf[flat], rhof[flat])
        reject = rng.random(flat.size) * bf[flat] > t
        flat = flat[reject]
        if flat.size:
            xf[flat] = rng.poisson(lhf[flat])
            yf[flat] = rng.poisson(laf[flat])
    return xf.reshape(lh.shape), yf.reshape(lh.shape)


# ---------------------------------------------------------------------------
# Fitting for the app: bundled history + the live season's played fixtures
# ---------------------------------------------------------------------------

_matchset_cache = {}
_champ_cache = {}


def championship_ratings(cutoff_day, half_life=None, ridge=None, kappa=None, market_half_life=None,
                         path=CHAMPIONSHIP_PATH):
    """
    {team key: (attack, defence)} from Championship matches before cutoff_day,
    centred on that season's Championship average, for every side that played
    in the Championship in the year before.  {} when the file is missing.
    """
    key = (cutoff_day, half_life, ridge, kappa, market_half_life, path)
    if key in _champ_cache:
        return _champ_cache[key]
    if not os.path.exists(path):
        return {}
    if path not in _matchset_cache:
        _matchset_cache[path] = MatchSet(load_history(path))
    ms = _matchset_cache[path]
    f = fit(ms, cutoff_day, half_life=half_life, ridge=RIDGE if ridge is None else ridge, kappa=kappa,
            market_half_life=market_half_life)
    recent = (ms.day >= cutoff_day - PROMOTION_LOOKBACK_DAYS) & (ms.day < cutoff_day)
    teams = sorted(set(ms.hi[recent]) | set(ms.ai[recent]))
    out = {}
    if teams:
        K = f.K
        a, d = f.theta[3:3 + K][teams], f.theta[3 + K:3 + 2 * K][teams]
        a, d = a - a.mean(), d - d.mean()
        out = {ms.teams[t]: (float(x), float(y)) for t, x, y in zip(teams, a, d)}
    _champ_cache[key] = out
    return out


def promoted_prior(team_keys, promoted, season_start_day, offset=None, beta=None, **champ_kw):
    """Prior means (attack, defence arrays over team_keys): 0, or for promoted sides
    -offset plus beta x their Championship rating."""
    offset = PROMOTED_OFFSET if offset is None else offset
    beta = CHAMP_BETA if beta is None else beta
    champ = championship_ratings(season_start_day, **champ_kw) if beta else {}
    pa = np.zeros(len(team_keys)); pd = np.zeros(len(team_keys))
    for i, t in enumerate(team_keys):
        if t in promoted:
            ca, cd = champ.get(t, (0.0, 0.0))
            pa[i] = -offset + beta * ca
            pd[i] = -offset + beta * cd
    return pa, pd


_fit_cache = {}


def fit_for_season(data, history_rows=None, with_cov=True, **fit_kw):
    """
    Fit on the bundled history plus `data`'s played fixtures, using only matches
    before the latest played fixture (so a backtest that passes a mid-season
    snapshot cannot see later results).  Returns (fit, team_index) where
    team_index maps each standings team name to its row in the fit.
    """
    played = [f for f in data["fixtures"]
              if f.get("played") and f.get("home_score") is not None and f.get("date")]
    unplayed_days = [day_number(f["date"]) for f in data["fixtures"] if not f.get("played") and f.get("date")]
    if played:
        cutoff = max(day_number(f["date"]) for f in played) + 1
    elif unplayed_days:
        cutoff = min(unplayed_days)
    else:
        cutoff = date.today().toordinal()
    all_days = [day_number(f["date"]) for f in data["fixtures"] if f.get("date")]
    season_start = min(all_days) if all_days else cutoff
    names = [s["team"] for s in data["standings"]]

    settings = (HALF_LIFE_DAYS, RIDGE, PROMOTED_OFFSET, PROMOTED_RIDGE, USE_RHO, MARKET_WEIGHT,
                MARKET_HALF_LIFE_DAYS, CHAMP_BETA, PROMOTED_EXTRA_SD)
    key = (cutoff, season_start, tuple(names), with_cov, settings, repr(sorted(fit_kw.items())),
           tuple((f["date"], f["home"], f["away"], f["home_score"], f["away_score"], tuple(f.get("odds") or ()))
                 for f in played))
    if key in _fit_cache:
        return _fit_cache[key]

    rows = list(history_rows if history_rows is not None else load_history())
    rows += [{"date": f["date"], "home": f["home"], "away": f["away"],
              "hg": f["home_score"], "ag": f["away_score"], "odds": f.get("odds")} for f in played]
    ms = MatchSet(rows)
    keys = [canon(n) for n in names]
    for k in keys:
        ms.team(k)
    promoted = promoted_teams(ms, keys, season_start)
    prior_a, prior_d = promoted_prior(ms.teams, promoted, season_start)
    fit_kw.setdefault("ridge", np.array([PROMOTED_RIDGE if t in promoted else RIDGE for t in ms.teams]))
    result = fit(ms, cutoff, prior_a=prior_a, prior_d=prior_d, with_cov=with_cov, **fit_kw)
    result.extra_sd = np.array([PROMOTED_EXTRA_SD if t in promoted else 0.0 for t in ms.teams])
    team_index = {n: ms.idx[k] for n, k in zip(names, keys)}

    if len(_fit_cache) > 16:
        _fit_cache.clear()
    _fit_cache[key] = (result, team_index)
    return result, team_index
