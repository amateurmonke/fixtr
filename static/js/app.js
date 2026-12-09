/* global renderStandings, renderFixtures, renderFeaturedOdds, renderHeatmap, renderSwing,
          renderWcGroupTabs, renderWcBracket, renderWcHeatmap, renderWcZoneLegend */

const state = {
  activeLeague: 'epl',
  leagues: { epl: null, f1: null, wc: null },
  overrides: {},
  adjustments: {},      // EPL points adjustments, e.g. a sanction: { "Man City": -20 }
  simResults: null,
  currentStandings: [],
};

const LEAGUE_COPY = {
  epl: {
    eyebrow: "Premier League · 2025-26",
    headline: "Who wins the title?",
    lede: "A Monte Carlo model of the remaining fixtures. Edit past results, pick upcoming outcomes, and watch the championship race redraw itself.",
    oddsTitle: "End-of-season probabilities",
    standingsTitle: "Current table",
    fixturesTitle: "Remaining fixtures",
    heatmapTitle: "Where each side finishes across the simulation",
  },
  f1: {
    eyebrow: "Formula 1 · 2026",
    headline: "Who wins the championship?",
    lede: "A Monte Carlo model of the remaining races. Pin finishing positions or DNFs race by race and watch the title fight play out.",
    oddsTitle: "Drivers' championship probabilities",
    standingsTitle: "Drivers' standings",
    fixturesTitle: "Race calendar",
    heatmapTitle: "Where each driver finishes across the simulation",
  },
  wc: {
    eyebrow: "FIFA World Cup · 2026",
    headline: "Who lifts the trophy?",
    lede: "A Monte Carlo model of all 48 teams across the group stage and knockout bracket. Edit scores, pin outcomes, and watch the odds shift.",
    oddsTitle: "Tournament probabilities",
    standingsTitle: "Group standings",
    fixturesTitle: "Fixtures",
    heatmapTitle: "How far each team goes across the simulation",
  },
};

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', async () => {
  setupLeagueTabs();
  setupActionButtons();
  setupAdjustments();
  applyLeagueTheme(state.activeLeague);
  applyLeagueCopy(state.activeLeague);

  await loadLeague('epl');
  showApp();
});

// ---------------------------------------------------------------------------
// Per-league theming & copy
// ---------------------------------------------------------------------------

function applyLeagueTheme(league) {
  document.documentElement.setAttribute('data-league', league);
}

function applyLeagueCopy(league) {
  const c = LEAGUE_COPY[league];
  if (!c) return;
  document.getElementById('hero-eyebrow').textContent = c.eyebrow;
  document.getElementById('hero-headline').textContent = c.headline;
  document.getElementById('hero-lede').textContent = c.lede;
  document.getElementById('odds-title').textContent = c.oddsTitle;
  document.getElementById('standings-title').textContent = c.standingsTitle;
  document.getElementById('fixtures-title').textContent = c.fixturesTitle;
  document.getElementById('heatmap-title').textContent = c.heatmapTitle;
}

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------

async function loadLeague(league) {
  try {
    const res = await fetch(`/api/data/${league}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.leagues[league] = data;

    if (state.activeLeague === league) {
      updateTimestamp(data.scraped_at);
      updateStaleBanner();
      state.overrides = {};
      state.adjustments = {};
      state.simResults = null;
      renderCurrentLeague();
    }
  } catch (err) {
    toast(`Failed to load ${league.toUpperCase()} data: ${err.message}`, 'error');
  }
}

function renderCurrentLeague() {
  const league = state.activeLeague;
  const data = state.leagues[league];
  if (!data) return;

  state.currentStandings = JSON.parse(JSON.stringify(data.standings));

  if (league === 'wc') {
    renderWcGroupTabs(data);
    renderFixtures(league, data.fixtures);
    renderWcZoneLegend();
    renderWcBracket(data);
    _showWcSections(true);
  } else {
    renderStandings(league, state.currentStandings);
    renderFixtures(league, data.fixtures);
    renderZoneLegend(league);
    _showWcSections(false);
    renderSwing();
  }

  _reorderForLeague(league);
  renderAdjustments();
  clearSimResults();
}

// ---------------------------------------------------------------------------
// League switching
// ---------------------------------------------------------------------------

function setupLeagueTabs() {
  document.querySelectorAll('.league-link').forEach(btn => {
    btn.addEventListener('click', async () => {
      const league = btn.dataset.league;
      if (league === state.activeLeague) return;

      document.querySelectorAll('.league-link').forEach(t => {
        t.classList.toggle('active', t.dataset.league === league);
        t.setAttribute('aria-selected', t.dataset.league === league ? 'true' : 'false');
      });

      state.activeLeague = league;
      state.overrides = {};
      state.adjustments = {};
      state.simResults = null;

      if (league === 'f1') resetRoundSelection?.();
      if (league === 'wc') resetWcMatchday?.();

      applyLeagueTheme(league);
      applyLeagueCopy(league);

      if (!state.leagues[league]) {
        await loadLeague(league);
      } else {
        renderCurrentLeague();
      }
      updateTimestamp(state.leagues[league]?.scraped_at);
      updateStaleBanner();
    });
  });
}

// ---------------------------------------------------------------------------
// Header / fixtures buttons
// ---------------------------------------------------------------------------

function setupActionButtons() {
  document.getElementById('refresh-btn').addEventListener('click', async () => {
    toast('Refreshing data...', 'info');
    try {
      const res = await fetch('/api/refresh');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const status = await res.json();
      const failed = Object.entries(status)
        .filter(([, info]) => info.stale || info.error)
        .map(([league]) => league.toUpperCase());

      // Drop every cached league so each tab re-fetches the refreshed copy
      // (including its updated stale flag) the next time it is shown.
      Object.keys(state.leagues).forEach(l => { state.leagues[l] = null; });
      await loadLeague(state.activeLeague);

      if (failed.length) {
        toast(`Could not refresh ${failed.join(', ')} — showing cached data`, 'warning');
      } else {
        toast('Data refreshed', 'success');
      }
    } catch (err) {
      toast(`Refresh failed: ${err.message}`, 'error');
    }
  });

  document.getElementById('retry-btn')?.addEventListener('click', () => {
    document.getElementById('refresh-btn').click();
  });

  document.getElementById('apply-btn').addEventListener('click', applyOverrides);
  document.getElementById('reset-btn').addEventListener('click', resetOverrides);
}

// ---------------------------------------------------------------------------
// Override apply / reset
// ---------------------------------------------------------------------------

function applyOverrides() {
  const league = state.activeLeague;
  const data = state.leagues[league];
  if (!data) return;

  const standings = JSON.parse(JSON.stringify(data.standings));
  const byKey = {};
  if (league === 'f1') {
    standings.forEach(s => { byKey[s.driver] = s; });
  } else {
    standings.forEach(s => { byKey[s.team] = s; });
  }

  const F1_PTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1];

  // EPL fixtures and World Cup group fixtures share the same score-edit
  // model (home/away scoreline); knockout fixtures are resolved by the
  // simulator only.
  const isScoreLeague = league === 'epl' || league === 'wc';

  for (const fixture of data.fixtures) {
    const result = state.overrides[fixture.id];
    if (league === 'wc' && fixture.stage !== 'group') continue;

    if (isScoreLeague && fixture.played) {
      if (!result || typeof result !== 'object') continue;
      const home = byKey[fixture.home];
      const away = byKey[fixture.away];
      if (!home || !away) continue;
      _eplApplyScore(home, away, fixture.home_score, fixture.away_score, -1);
      _eplApplyScore(home, away, result.home, result.away, +1);
      continue;
    }

    if (fixture.played) continue;
    if (result === undefined || result === '') continue;

    if (isScoreLeague) {
      const home = byKey[fixture.home];
      const away = byKey[fixture.away];
      if (!home || !away) continue;
      if (typeof result === 'object' && result.home != null && result.away != null) {
        home.played = (home.played || 0) + 1;
        away.played = (away.played || 0) + 1;
        _eplApplyScore(home, away, result.home, result.away, +1);
      }
    } else if (league === 'f1') {
      if (typeof result === 'object') {
        for (const [driverName, pos] of Object.entries(result)) {
          const d = byKey[driverName];
          if (!d) continue;
          const p = parseInt(pos, 10);
          if (p >= 1 && p <= 10) d.points += F1_PTS[p - 1];
          if (p === 1) d.wins = (d.wins || 0) + 1;
        }
      }
    }
  }

  if (league === 'epl') {
    for (const [team, pts] of Object.entries(state.adjustments)) {
      if (byKey[team]) byKey[team].points += pts;
    }
    standings.sort((a, b) => b.points - a.points || b.gd - a.gd || b.gf - a.gf);
  } else if (league === 'f1') {
    standings.sort((a, b) => b.points - a.points || b.wins - a.wins);
  } else if (league === 'wc') {
    // WC standings are per-group; rebuild group_standings from flat list
    const gs = {};
    standings.forEach(s => {
      if (!gs[s.group]) gs[s.group] = [];
      gs[s.group].push(s);
    });
    Object.values(gs).forEach(g =>
      g.sort((a, b) => b.points - a.points || b.gd - a.gd || b.gf - a.gf)
    );
    state.currentStandings = standings;
    renderWcGroupTabs({ ...data, standings, group_standings: gs });
    toast('Standings updated', 'success');
    return;
  }
  standings.forEach((s, i) => { s.position = i + 1; });

  state.currentStandings = standings;
  renderStandings(league, standings);
  renderSwing();
  toast('Standings updated', 'success');
}

function _eplApplyScore(home, away, hs, as_, sign) {
  if (hs == null || as_ == null) return;
  home.gf = (home.gf || 0) + sign * hs;
  home.ga = (home.ga || 0) + sign * as_;
  home.gd = (home.gd || 0) + sign * (hs - as_);
  away.gf = (away.gf || 0) + sign * as_;
  away.ga = (away.ga || 0) + sign * hs;
  away.gd = (away.gd || 0) + sign * (as_ - hs);
  if (hs > as_) {
    home.points += sign * 3;
    home.won = (home.won || 0) + sign;
    away.lost = (away.lost || 0) + sign;
  } else if (as_ > hs) {
    away.points += sign * 3;
    away.won = (away.won || 0) + sign;
    home.lost = (home.lost || 0) + sign;
  } else {
    home.points += sign;
    away.points += sign;
    home.drawn = (home.drawn || 0) + sign;
    away.drawn = (away.drawn || 0) + sign;
  }
}

function resetOverrides() {
  state.overrides = {};
  state.adjustments = {};
  renderAdjustments();
  const league = state.activeLeague;
  const data = state.leagues[league];
  if (!data) return;
  state.currentStandings = JSON.parse(JSON.stringify(data.standings));
  if (league === 'wc') {
    renderWcGroupTabs(data);
    renderFixtures(league, data.fixtures);
  } else {
    renderStandings(league, state.currentStandings);
    renderFixtures(league, data.fixtures);
    renderSwing();
  }
  toast('Reset to scraped standings', 'info');
}

// ---------------------------------------------------------------------------
// Points adjustments (EPL): a sanction such as "Man City -20", or a bonus.
// They change the table and are sent with the next simulation; team ratings
// are unaffected.
// ---------------------------------------------------------------------------

const MAX_ADJUSTMENT = 200;

function setupAdjustments() {
  document.getElementById('adjust-add').addEventListener('click', addAdjustment);
  document.getElementById('adjust-points').addEventListener('keydown', e => {
    if (e.key === 'Enter') addAdjustment();
  });
  document.getElementById('adjust-chips').addEventListener('click', e => {
    const btn = e.target.closest('button[data-team]');
    if (!btn) return;
    delete state.adjustments[btn.dataset.team];
    renderAdjustments();
    applyOverrides();
  });
}

function addAdjustment() {
  const team = document.getElementById('adjust-team').value;
  const input = document.getElementById('adjust-points');
  const pts = Number(input.value);
  if (!team || !Number.isInteger(pts) || pts === 0) {
    toast('Enter a whole number of points, e.g. -10', 'warning');
    return;
  }
  const total = (state.adjustments[team] || 0) + pts;
  if (Math.abs(total) > MAX_ADJUSTMENT) {
    toast(`Adjustments must stay within ±${MAX_ADJUSTMENT} points`, 'warning');
    return;
  }
  if (total === 0) delete state.adjustments[team];
  else state.adjustments[team] = total;
  input.value = '';
  renderAdjustments();
  applyOverrides();
}

function renderAdjustments() {
  const league = state.activeLeague;
  const data = state.leagues[league];
  const show = league === 'epl' && !!data;
  document.getElementById('adjust-row').classList.toggle('hidden', !show);
  if (!show) return;

  const select = document.getElementById('adjust-team');
  const teams = data.standings.map(s => s.team).sort((a, b) => a.localeCompare(b));
  const current = select.value;
  select.innerHTML = teams.map(t => `<option value="${escapeHtml(t)}">${escapeHtml(t)}</option>`).join('');
  if (teams.includes(current)) select.value = current;

  document.getElementById('adjust-chips').innerHTML = Object.entries(state.adjustments)
    .map(([t, p]) => `<span class="adjust-chip">${escapeHtml(t)} ${p > 0 ? '+' : '−'}${Math.abs(p)}`
      + `<button type="button" data-team="${escapeHtml(t)}" aria-label="Remove adjustment for ${escapeHtml(t)}">×</button></span>`)
    .join('');
}

// ---------------------------------------------------------------------------
// UI helpers
// ---------------------------------------------------------------------------

function showApp() {
  document.getElementById('loading-skeleton').classList.add('hidden');
  document.getElementById('app').classList.remove('hidden');
}

function updateTimestamp(ts) {
  const el = document.getElementById('last-scraped');
  if (!ts) { el.textContent = ''; return; }
  const d = new Date(ts * 1000);
  el.textContent = `Updated ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
}

// The "live scrape failed" banner reflects the league on screen, not any league.
function updateStaleBanner() {
  const stale = !!state.leagues[state.activeLeague]?.stale;
  document.getElementById('stale-banner').classList.toggle('hidden', !stale);
}

function clearSimResults() {
  state.simResults = null;
  document.getElementById('sim-status').textContent = '';
  document.getElementById('sim-status').className = 'sim-status';

  const oddsWrap = document.getElementById('featured-odds-wrap');
  if (oddsWrap) oddsWrap.innerHTML = '<p class="empty-msg">Run the simulation to see the live odds.</p>';

  document.getElementById('heatmap-empty').classList.remove('hidden');
  document.getElementById('heatmap-chart-wrap')?.classList.add('hidden');
}

function _reorderForLeague(league) {
  const odds    = document.querySelector('.featured-odds-section');
  const anchor  = document.getElementById('featured-odds-anchor');
  const footer  = document.querySelector('.site-footer');
  if (!odds || !anchor || !footer) return;

  if (league === 'f1') {
    // Move odds to just before footer (last section)
    footer.parentNode.insertBefore(odds, footer);
  } else {
    // Move odds back to immediately after its anchor (top, after hero)
    anchor.parentNode.insertBefore(odds, anchor.nextSibling);
  }
}

function renderZoneLegend(league) {
  const el = document.getElementById('zone-legend');
  if (!el) return;
  const legends = {
    epl: [
      { color: 'var(--cl-left)',   label: 'Champions League (1–5)' },
      { color: 'var(--el-left)',   label: 'Europa (6–7)' },
      { color: 'var(--conf-left)', label: 'Conference (8)' },
      { color: 'var(--rel-left)',  label: 'Relegation (18–20)' },
    ],
    f1: [],
    wc: [],
  };
  el.innerHTML = (legends[league] || []).map(l =>
    `<span class="legend-item"><span class="legend-dot" style="background:${l.color}"></span>${l.label}</span>`
  ).join('');
}

function _showWcSections(show) {
  document.querySelector('.bracket-section')?.classList.toggle('hidden', !show);
  document.querySelector('.swing-section')?.classList.toggle('hidden', show);
}

// ---------------------------------------------------------------------------
// Toast
// ---------------------------------------------------------------------------

function toast(msg, type = 'info') {
  const container = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Expose to other modules
window.appState = state;
window.toast = toast;
window.escapeHtml = escapeHtml;
window.applyOverrides = applyOverrides;
window.clearSimResults = clearSimResults;
