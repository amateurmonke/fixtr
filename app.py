import os
import time
import logging
import threading

from flask import Flask, jsonify, request, session, render_template
from flask_cors import CORS

from scrapers.epl import scrape_epl
from scrapers.f1 import scrape_f1
from scrapers.wc import scrape_wc
from scrapers import get_fallback
from simulator.monte_carlo import simulate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "fixtr-dev-secret")
CORS(app)

SCRAPERS = {"epl": scrape_epl, "f1": scrape_f1, "wc": scrape_wc}

MIN_ITERATIONS     = 100
MAX_ADJUSTMENT     = 200     # points; a deduction can't exceed a season's worth
MAX_ITERATIONS     = 50_000
DEFAULT_ITERATIONS = 10_000
SCRAPE_WAIT_SECS   = 20      # how long a request waits for an in-flight first scrape

# Per-league cache. `ready` is set once the first scrape attempt for that
# league has finished (success or failure) so request handlers can wait for
# real data instead of racing the startup scrape and serving fallback data.
cache = {
    league: {"data": None, "scraped_at": None, "stale": False, "ready": threading.Event()}
    for league in SCRAPERS
}

_refresh_lock  = threading.Lock()   # only one scrape pass at a time
_startup_lock  = threading.Lock()
_startup_begun = False


def _scrape_one(league, fn, errors):
    t0 = time.time()
    try:
        data = fn()
        cache[league].update(data=data, scraped_at=time.time(), stale=False)
        logger.info("[%s] scraped in %.2fs", league.upper(), time.time() - t0)
    except Exception as exc:
        logger.error("[%s] failed in %.2fs: %s", league.upper(), time.time() - t0, exc)
        errors[league] = str(exc)
        if cache[league]["data"] is None:
            cache[league]["data"] = get_fallback(league)
            cache[league]["scraped_at"] = time.time()
        cache[league]["stale"] = True
    finally:
        cache[league]["ready"].set()


def _run_scrapers():
    """Scrape every league in parallel. Serialised so concurrent refreshes don't stack."""
    with _refresh_lock:
        errors = {}
        threads = [
            threading.Thread(target=_scrape_one, args=(l, fn, errors), daemon=True)
            for l, fn in SCRAPERS.items()
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=45)
        return errors


@app.before_request
def _kick_off_initial_scrape():
    """
    Start the initial scrape on the first request rather than at import time.
    Under the Flask debug reloader the module is imported twice (parent and
    child process); starting at import fired every scraper twice per launch.
    """
    global _startup_begun
    if _startup_begun:
        return
    with _startup_lock:
        if _startup_begun:
            return
        _startup_begun = True
        threading.Thread(target=_run_scrapers, daemon=True).start()


def _league_data(league):
    """Return cached data for a league, waiting briefly for the first scrape."""
    c = cache[league]
    if c["data"] is None:
        c["ready"].wait(timeout=SCRAPE_WAIT_SECS)
    if c["data"] is None:
        # Scrape still running (or never started) — serve fallback for now.
        c["data"] = get_fallback(league)
        c["scraped_at"] = time.time()
        c["stale"] = True
    return c


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/data/<league>")
def get_data(league):
    if league not in cache:
        return jsonify({"error": "unknown league"}), 404
    c = _league_data(league)
    return jsonify({**c["data"], "scraped_at": c["scraped_at"], "stale": c["stale"]})


@app.route("/api/refresh")
def refresh():
    errors = _run_scrapers()
    return jsonify({
        l: {
            "stale": cache[l]["stale"],
            "scraped_at": cache[l]["scraped_at"],
            "error": errors.get(l),
        }
        for l in SCRAPERS
    })


@app.route("/api/simulate", methods=["POST"])
def simulate_endpoint():
    body = request.get_json(silent=True) or {}
    league = body.get("league")
    if league not in cache:
        return jsonify({"error": "unknown league"}), 400

    try:
        iterations = int(body.get("iterations", DEFAULT_ITERATIONS))
    except (TypeError, ValueError):
        return jsonify({"error": "iterations must be an integer"}), 400
    iterations = max(MIN_ITERATIONS, min(iterations, MAX_ITERATIONS))

    overrides = body.get("fixture_overrides") or []
    if not isinstance(overrides, list) or any(
        not isinstance(o, dict) or "id" not in o for o in overrides
    ):
        return jsonify({"error": "fixture_overrides must be a list of {id, result}"}), 400

    adjustments = body.get("points_adjustments") or {}
    if not isinstance(adjustments, dict):
        return jsonify({"error": "points_adjustments must be an object of {team: points}"}), 400
    try:
        adjustments = {str(t): int(v) for t, v in adjustments.items() if v not in (None, "", 0)}
    except (TypeError, ValueError):
        return jsonify({"error": "points adjustments must be whole numbers"}), 400
    if any(abs(v) > MAX_ADJUSTMENT for v in adjustments.values()):
        return jsonify({"error": f"points adjustments must be within ±{MAX_ADJUSTMENT}"}), 400
    if adjustments and league != "epl":
        return jsonify({"error": "points adjustments are only supported for the Premier League"}), 400
    options = {"points_adjustments": adjustments} if adjustments else {}

    c = _league_data(league)
    unknown = sorted(set(adjustments) - {s.get("team") for s in c["data"]["standings"]})
    if unknown:
        return jsonify({"error": f"unknown team in points_adjustments: {', '.join(unknown)}"}), 400
    t0 = time.time()
    try:
        result = simulate(league, c["data"], overrides, iterations, **options)
    except (KeyError, ValueError, TypeError) as exc:
        logger.exception("[%s] simulation failed", league.upper())
        return jsonify({"error": f"simulation failed: {exc}"}), 400
    logger.info("[%s] simulated %d iterations in %.2fs", league.upper(), iterations, time.time() - t0)
    return jsonify(result)


@app.route("/api/scenarios", methods=["GET", "POST"])
def scenarios_endpoint():
    if "scenarios" not in session:
        session["scenarios"] = []

    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        s = {
            "name": body.get("name", "Unnamed"),
            "league": body.get("league"),
            "overrides": body.get("overrides", []),
            "created_at": time.time(),
        }
        session["scenarios"] = session["scenarios"] + [s]
        return jsonify({"ok": True, "scenario": s})

    return jsonify(session.get("scenarios", []))


if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(debug=debug, port=int(os.environ.get("PORT", 5001)))
