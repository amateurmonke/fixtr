/* global appState, toast, renderFeaturedOdds, renderHeatmap */

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('run-sim-btn').addEventListener('click', runSimulation);
});

async function runSimulation() {
  const league = appState.activeLeague;
  const data   = appState.leagues[league];
  if (!data) { toast('No data loaded', 'warning'); return; }

  const iterations = parseInt(document.getElementById('iterations-select').value, 10);
  const overrides  = Object.entries(appState.overrides).map(([id, result]) => ({ id, result }));

  const statusEl = document.getElementById('sim-status');
  const btn = document.getElementById('run-sim-btn');

  statusEl.textContent = `Running ${iterations.toLocaleString()} iterations...`;
  statusEl.className = 'sim-status running';
  btn.disabled = true;

  try {
    const res = await fetch('/api/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        league, fixture_overrides: overrides, iterations,
        ...(league === 'epl' && Object.keys(appState.adjustments).length
          ? { points_adjustments: appState.adjustments } : {}),
      }),
    });
    if (!res.ok) {
      // Error bodies are JSON from our API, but a proxy or crash can hand
      // back HTML — don't let the JSON parse failure mask the real status.
      let msg = `HTTP ${res.status}`;
      try { const err = await res.json(); if (err?.error) msg = err.error; } catch { /* keep status */ }
      throw new Error(msg);
    }
    const results = await res.json();
    appState.simResults = results;

    statusEl.textContent = `Done · ${iterations.toLocaleString()} runs`;
    statusEl.className = 'sim-status done';

    renderFeaturedOdds(results, league);
    renderHeatmap(results, league);

    if (league === 'wc') {
      const wcData = appState.leagues.wc;
      if (wcData) updateWcAfterSim?.(results, wcData);
    }

  } catch (err) {
    statusEl.textContent = `Error: ${err.message}`;
    statusEl.className = 'sim-status error';
    toast(`Simulation failed: ${err.message}`, 'error');
  } finally {
    btn.disabled = false;
  }
}

window.runSimulation = runSimulation;
