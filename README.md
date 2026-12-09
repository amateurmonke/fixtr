# fixtr

A sports tournament simulator for the Premier League, Formula 1 and the 2026 World Cup. It pulls live standings and fixtures, lets you edit past results or pin upcoming ones, and runs Monte Carlo simulations to estimate final-outcome probabilities.

## Setup

```bash
git clone https://github.com/amateurmonke/fixtr.git
cd fixtr
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5001. Set `PORT` to change the port and `FLASK_DEBUG=0` to run without the debugger.

## Tests

```bash
python tests/test_monte_carlo.py        # or: python -m pytest tests/
```

## Backtest (EPL)

```bash
python backtest/fetch_history.py        # refresh data/history (EPL + Championship) and the FPL rating snapshots
python backtest/match_level.py tune     # choose model settings on training seasons
python backtest/match_level.py report   # score every model once on the held-out seasons
python backtest/season_level.py         # are the title / top-4 / relegation odds calibrated?
```

Walk-forward: every week of every season is predicted from a model fitted only on earlier matches. Settings are chosen on 2016-17 to 2022-23 and scored once on 2023-24 to 2025-26 (1,140 matches). Ranked Probability Score, lower is better:

| Model | RPS | Share of the gap from naive to bookmaker closed |
|---|---|---|
| Naive (home/draw/away base rates) | 0.2326 | 0% |
| Original model (FPL ratings + goals + form) | 0.2092 | 60% |
| Ratings fitted to results only | 0.2001 | 84% |
| **Current model (results + recent market prices)** | **0.1965** | **93%** |
| Pinnacle closing odds | 0.1939 | 100% |

Adding the market's prices of past matches beat ratings from results alone by 0.0036 ± 0.0014 RPS (paired, 1 s.e.); Pinnacle is still 0.0026 ± 0.0011 better. Extras are added one at a time, each tested on top of the model so far, and kept only if it beats it on the training seasons by more than 2 standard errors. Rejected: a Championship-based start for promoted sides (once their first match is priced, the market already rates them), the Dixon–Coles low-score correction, a last-5 form multiplier, priors from FPL's tier and detailed squad ratings, and a stronger prior for promoted sides. Full numbers are in `backtest/results/`.

The season-level backtest replays each season from gameweeks 10, 19 and 29, applying the points deductions actually imposed (Everton and Nottingham Forest, 2023-24). Extra season-to-season uncertainty for promoted sides was also tested there and made their forecasts worse. Match by match, underdogs and promoted sides earn the points the model predicts (within ±0.04 a game over 10 seasons), so the model does not systematically discount smaller teams.

## Features

- Live standings and fixtures fetched on first request (parallel per league) with an in-memory cache and a Refresh button
- Scenario builder: edit past scorelines, pin upcoming scorelines, pin F1 finishing positions or DNFs, and add Premier League points adjustments (a sanction such as “Man City −20”)
- Monte Carlo simulation (1k / 10k / 50k runs) with a probability table and a position heatmap
- Position swing: exact enumeration of every result combination in a gameweek (3^n outcomes, sampled above 12 fixtures)
- World Cup group tables, best-third-place resolution and a projected knockout bracket
- Falls back to bundled data with a "cached data" banner when a source is unreachable

## Data sources

| League | Source | Notes |
|---|---|---|
| EPL | Fantasy Premier League public API, plus [football-data.co.uk](https://www.football-data.co.uk) | Standings are rebuilt from the FPL fixture list. Team ratings are fitted on this season's results and closing odds (football-data's live season file) plus every match since 2013-14, bundled in `data/history/epl_results.csv`. `data/history/championship_results.csv` holds the Championship since 2012-13 for the (currently switched-off) promoted-side prior |
| F1 | Jolpica (Ergast successor) | Results are paginated 100 rows at a time — the API silently caps `limit` at 100 |
| World Cup | Bundled | Groups, FIFA points and the official bracket are static; fixtures start unplayed |

## Simulation model

Fixed outcomes (played results, user edits) are folded into the base standings once; only the genuinely random fixtures are sampled. EPL and F1 sample every iteration at once with numpy rather than looping in Python, so 50,000 runs take about a second.

- **EPL** — Poisson goals per side from fitted ratings (`simulator/epl_model.py`): log expected goals = base + home advantage + attack − opponent's defence. Every rating, and home advantage, is a maximum-likelihood estimate over past matches weighted by age (half-life 270 days), in the style of Dixon & Coles (1997). Each played match also contributes the bookmakers' view of it: its closing odds imply expected goals for each side, which count as extra observations (weight 300, half-life 14 days), so the ratings follow the market's recent prices and results only fill in where there are none. That is how the model learns what results can't show — squad quality, injuries, and how much of a hot start was luck. A ridge penalty shrinks ratings toward average, or, for promoted sides, toward a weaker start (about 14% fewer goals scored and 16% more conceded). Each simulated season draws its own set of ratings from the fit's uncertainty (Laplace approximation). Points adjustments (sanctions) are added to the table. Sorted by points, goal difference, goals for.
- **F1** — Each driver has a strength from championship position, recent form, constructor position and team form. Finishing order is a weighted draw without replacement, implemented as a sort on Exp(1)/weight keys (Efraimidis–Spirakis), with per-race log-normal noise and a chance of sustained mid-season upgrades for McLaren, Ferrari and Red Bull.
- **World Cup** — Poisson goals from an Elo-style FIFA-points gap; group tiebreaks by points, GD, GF; best eight third-placed teams are slotted into the bracket via a precomputed lookup covering all 495 group combinations; knockout draws go to a coin-flip shootout.

## Structure

```
app.py                Flask routes, per-league cache, parallel scraping
scrapers/             One module per league; each returns {standings, fixtures}; football_data.py reads results + odds
simulator/            Monte Carlo engine (numpy); epl_model.py fits the EPL ratings (scipy)
data/history/         Every EPL match since 2013-14 and Championship match since 2012-13, with closing odds
backtest/             Walk-forward backtests, the replaced EPL model, results/ (JSON)
tests/                Simulator regression tests
static/js/            app.js standings.js fixtures.js swing.js wc.js simulation.js charts.js
static/css/           style.css (CSS custom properties, per-league themes)
templates/            index.html
```

`scrapers/ipl.py` is an unused ESPN Cricinfo scraper kept for reference; the site blocks scripted requests and the league is not wired into the app.
