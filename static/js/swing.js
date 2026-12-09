/* global appState, escapeHtml, getSelectedGw */

const MAX_ENUM_FIXTURES = 12;
const MC_FALLBACK_RUNS  = 4000;


// ---------------------------------------------------------------------------
// Public entry — re-render whenever the league/data/overrides change
// ---------------------------------------------------------------------------

function renderSwing() {
  const section = document.getElementById('swing-section');
  if (!section) return;

  const league = appState.activeLeague;

  if (league === 'f1') {
    section.classList.remove('hidden');
    _renderF1Swing();
    return;
  }

  if (league !== 'epl') {
    section.classList.add('hidden');
    return;
  }
  section.classList.remove('hidden');

  const titleEl = document.getElementById('swing-section-title');
  if (titleEl) titleEl.textContent = 'How the table could move after a gameweek';

  const data = appState.leagues.epl;
  if (!data) return;

  // Follow the gameweek picked in the scenario builder; fall back to the
  // first gameweek with unplayed fixtures.
  const picked = (typeof getSelectedGw === 'function') ? getSelectedGw() : null;
  const gwNum = picked ?? _currentGameweek(data.fixtures);
  if (gwNum == null) {
    document.getElementById('swing-wrap').innerHTML =
      '<p class="empty-msg">No gameweek data available.</p>';
    return;
  }

  const gwGames = data.fixtures.filter(f => f.week === gwNum);
  if (!gwGames.length) {
    document.getElementById('swing-wrap').innerHTML =
      '<p class="empty-msg">No fixtures in the current gameweek.</p>';
    return;
  }

  const preStandings = _rebuildStandingsExcludingGw(data.fixtures, gwGames);

  // Resolve fixed vs variable based on overrides + played status
  const overrides = appState.overrides;
  const fixed    = [];
  const variable = [];
  for (const f of gwGames) {
    const ovr = overrides[f.id];
    let outcome = null;
    if (typeof ovr === 'string' && (ovr === 'H' || ovr === 'D' || ovr === 'A')) {
      outcome = ovr;
    } else if (ovr && typeof ovr === 'object' && ovr.home != null && ovr.away != null) {
      outcome = ovr.home > ovr.away ? 'H' : ovr.away > ovr.home ? 'A' : 'D';
    } else if (f.played) {
      outcome = f.result;
    }
    if (outcome) fixed.push({ ...f, _outcome: outcome });
    else variable.push(f);
  }

  // Apply fixed outcomes to preStandings
  const adjusted = preStandings.map(s => ({ ...s }));
  const byKey = {};
  adjusted.forEach(s => { byKey[s.team] = s; });
  for (const f of fixed) {
    const h = byKey[f.home];
    const a = byKey[f.away];
    if (!h || !a) continue;
    _applyOutcome(h, a, f._outcome);
  }
  adjusted.sort((a, b) => b.points - a.points || b.gd - a.gd || b.gf - a.gf);
  adjusted.forEach((s, i) => { s.position = i + 1; });

  // Enumerate or sample the variable fixtures
  const swing = (variable.length <= MAX_ENUM_FIXTURES)
    ? _enumerateSwing(adjusted, variable)
    : _monteCarloSwing(adjusted, variable, MC_FALLBACK_RUNS);

  // Header copy
  const gwLabel = document.getElementById('swing-gw-label');
  if (gwLabel) {
    const start = gwGames[0].date;
    const end   = gwGames[gwGames.length - 1].date;
    gwLabel.innerHTML = `<strong>Gameweek ${gwNum}</strong> · ${_fmtRange(start, end)}`;
  }
  const meta = document.getElementById('swing-meta');
  if (meta) {
    if (!variable.length) {
      meta.textContent = `All ${gwGames.length} fixtures fixed by your selections — no swing`;
    } else {
      const combos = (variable.length <= MAX_ENUM_FIXTURES)
        ? `${Math.pow(3, variable.length).toLocaleString()} combinations`
        : `${MC_FALLBACK_RUNS.toLocaleString()} sampled outcomes`;
      const fixedLabel = fixed.length ? ` · ${fixed.length} fixed` : '';
      meta.textContent = `${variable.length} variable fixtures · ${combos}${fixedLabel}`;
    }
  }

  _renderSwingTable(swing, adjusted, gwGames);
}


// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function _currentGameweek(fixtures) {
  const upcoming = fixtures.filter(f => !f.played && f.week).map(f => f.week);
  if (upcoming.length) return Math.min(...upcoming);
  const all = fixtures.filter(f => f.week).map(f => f.week);
  return all.length ? Math.max(...all) : null;
}

function _rebuildStandingsExcludingGw(allFixtures, gwFixtures) {
  const excludeIds = new Set(gwFixtures.map(g => g.id));
  const teamSet = new Set();
  for (const f of allFixtures) {
    if (f.home) teamSet.add(f.home);
    if (f.away) teamSet.add(f.away);
  }
  const standings = [...teamSet].map(name => ({
    team: name, position: 0, played: 0, won: 0, drawn: 0, lost: 0,
    gf: 0, ga: 0, gd: 0, points: 0,
  }));
  const byKey = {};
  standings.forEach(s => { byKey[s.team] = s; });

  for (const f of allFixtures) {
    if (!f.played) continue;
    if (excludeIds.has(f.id)) continue;
    const home = byKey[f.home];
    const away = byKey[f.away];
    if (!home || !away) continue;
    // Honour edited past results so the swing table agrees with the standings.
    const ovr = appState.overrides[f.id];
    const edited = ovr && typeof ovr === 'object' && ovr.home != null && ovr.away != null;
    _applyScore(home, away, edited ? ovr.home : f.home_score, edited ? ovr.away : f.away_score);
  }

  standings.sort((a, b) => b.points - a.points || b.gd - a.gd || b.gf - a.gf);
  standings.forEach((s, i) => { s.position = i + 1; });
  return standings;
}

function _applyScore(home, away, hs, as_) {
  if (hs == null || as_ == null) return;
  home.played++; away.played++;
  home.gf += hs; home.ga += as_; home.gd += hs - as_;
  away.gf += as_; away.ga += hs; away.gd += as_ - hs;
  if (hs > as_) { home.points += 3; home.won++; away.lost++; }
  else if (as_ > hs) { away.points += 3; away.won++; home.lost++; }
  else { home.points++; away.points++; home.drawn++; away.drawn++; }
}

function _applyOutcome(home, away, outcome) {
  if (outcome === 'H')      _applyScore(home, away, 1, 0);
  else if (outcome === 'A') _applyScore(home, away, 0, 1);
  else                       _applyScore(home, away, 1, 1);
}


// Full enumeration of 3^n outcomes.
function _enumerateSwing(preStandings, fixtures) {
  if (!fixtures.length) {
    const swing = {};
    preStandings.forEach(s => { swing[s.team] = { min: s.position, max: s.position }; });
    return swing;
  }

  const teams = preStandings.map(s => s.team);
  const idx = {};
  teams.forEach((t, i) => { idx[t] = i; });

  const basePts = Float64Array.from(preStandings.map(s => s.points));
  const baseGd  = Float64Array.from(preStandings.map(s => s.gd));
  const baseGf  = Float64Array.from(preStandings.map(s => s.gf));

  const swingMin = new Int32Array(teams.length);
  const swingMax = new Int32Array(teams.length);
  for (let i = 0; i < teams.length; i++) { swingMin[i] = 21; swingMax[i] = 0; }

  const fixIdx = fixtures.map(f => [idx[f.home], idx[f.away]]);
  const n = fixtures.length;
  const total = Math.pow(3, n);

  const pts = new Float64Array(teams.length);
  const gd  = new Float64Array(teams.length);
  const gf  = new Float64Array(teams.length);
  const order = new Int32Array(teams.length);

  for (let combo = 0; combo < total; combo++) {
    pts.set(basePts); gd.set(baseGd); gf.set(baseGf);
    let c = combo;
    for (let i = 0; i < n; i++) {
      const r = c % 3; c = (c - r) / 3;
      const [hi, ai] = fixIdx[i];
      if (hi == null || ai == null) continue;
      if (r === 0)      { pts[hi] += 3; gd[hi]++; gd[ai]--; gf[hi]++; }
      else if (r === 1) { pts[hi]++; pts[ai]++; }
      else              { pts[ai] += 3; gd[ai]++; gd[hi]--; gf[ai]++; }
    }
    for (let i = 0; i < teams.length; i++) order[i] = i;
    _sortIndices(order, pts, gd, gf);
    for (let rank = 0; rank < teams.length; rank++) {
      const t = order[rank];
      const p = rank + 1;
      if (p < swingMin[t]) swingMin[t] = p;
      if (p > swingMax[t]) swingMax[t] = p;
    }
  }

  const out = {};
  teams.forEach((t, i) => { out[t] = { min: swingMin[i], max: swingMax[i] }; });
  return out;
}

function _monteCarloSwing(preStandings, fixtures, runs) {
  const teams = preStandings.map(s => s.team);
  const idx = {};
  teams.forEach((t, i) => { idx[t] = i; });
  const basePts = Float64Array.from(preStandings.map(s => s.points));
  const baseGd  = Float64Array.from(preStandings.map(s => s.gd));
  const baseGf  = Float64Array.from(preStandings.map(s => s.gf));
  const fixIdx = fixtures.map(f => [idx[f.home], idx[f.away]]);

  const swingMin = new Int32Array(teams.length);
  const swingMax = new Int32Array(teams.length);
  for (let i = 0; i < teams.length; i++) { swingMin[i] = 21; swingMax[i] = 0; }

  const pts = new Float64Array(teams.length);
  const gd  = new Float64Array(teams.length);
  const gf  = new Float64Array(teams.length);
  const order = new Int32Array(teams.length);

  for (let k = 0; k < runs; k++) {
    pts.set(basePts); gd.set(baseGd); gf.set(baseGf);
    for (let i = 0; i < fixtures.length; i++) {
      const r = Math.floor(Math.random() * 3);
      const [hi, ai] = fixIdx[i];
      if (hi == null || ai == null) continue;
      if (r === 0)      { pts[hi] += 3; gd[hi]++; gd[ai]--; gf[hi]++; }
      else if (r === 1) { pts[hi]++; pts[ai]++; }
      else              { pts[ai] += 3; gd[ai]++; gd[hi]--; gf[ai]++; }
    }
    for (let i = 0; i < teams.length; i++) order[i] = i;
    _sortIndices(order, pts, gd, gf);
    for (let rank = 0; rank < teams.length; rank++) {
      const t = order[rank];
      const p = rank + 1;
      if (p < swingMin[t]) swingMin[t] = p;
      if (p > swingMax[t]) swingMax[t] = p;
    }
  }

  const out = {};
  teams.forEach((t, i) => { out[t] = { min: swingMin[i], max: swingMax[i] }; });
  return out;
}

function _sortIndices(order, pts, gd, gf) {
  for (let i = 1; i < order.length; i++) {
    const a = order[i];
    let j = i - 1;
    while (j >= 0) {
      const b = order[j];
      if (pts[b] > pts[a]) break;
      if (pts[b] === pts[a]) {
        if (gd[b] > gd[a]) break;
        if (gd[b] === gd[a] && gf[b] >= gf[a]) break;
      }
      order[j + 1] = b;
      j--;
    }
    order[j + 1] = a;
  }
}


// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function _renderSwingTable(swing, preStandings, gwGames) {
  const wrap = document.getElementById('swing-wrap');
  if (!wrap) return;

  // Look up form + short-code from the live (full-season) standings
  const meta = {};
  (appState.leagues.epl?.standings || []).forEach(s => { meta[s.team] = s; });

  // Each team's fixtures in this GW (for MAX and opponent column)
  const teamFixtures = {};
  for (const f of gwGames) {
    (teamFixtures[f.home] ||= []).push({ opp: f.away, side: 'H' });
    (teamFixtures[f.away] ||= []).push({ opp: f.home, side: 'A' });
  }

  const ordered = preStandings.slice();

  const POSITIONS = ordered.length || 20;

  // Header row with column position numbers 1..20
  const headerNums = [];
  for (let p = 1; p <= POSITIONS; p++) {
    headerNums.push(`<div class="pos-num ${_zoneCol(p)}">${p}</div>`);
  }

  const rows = ordered.map((s, idx) => {
    const r = swing[s.team];
    if (!r) return '';
    const fixtures = teamFixtures[s.team] || [];
    const maxPts = s.points + 3 * fixtures.length;

    const oppHtml = fixtures.length
      ? fixtures.map(fx => {
          const oppShort = (meta[fx.opp]?.short) || fx.opp.slice(0, 3).toUpperCase();
          return `${escapeHtml(oppShort)} <span class="opp-side opp-${fx.side}">(${fx.side})</span>`;
        }).join('<br>')
      : '—';

    const formArr = (meta[s.team]?.form) || [];
    const formPills = formArr.map(x =>
      `<span class="swing-form-pill form-${x}">${x}</span>`
    ).join('');

    const cells = [];
    for (let p = 1; p <= POSITIONS; p++) {
      const cls = ['pos-cell', _zoneCol(p)];
      const inRange = p >= r.min && p <= r.max;
      const isMin   = p === r.min;
      const isMax   = p === r.max;
      const isCur   = p === s.position;

      if (!inRange) cls.push('impossible');
      else if (!isMin && !isMax && !isCur) cls.push('in-range');

      if (isMin && isMax && !isCur) cls.push('is-locked');
      if (isMin && !isMax)          cls.push('is-min');
      if (isMax && !isMin)          cls.push('is-max');
      if (isMin && isMax && isCur)  cls.push('is-locked', 'is-current');
      if (isCur && !isMin && !isMax) cls.push('is-current');
      if (isCur && (isMin || isMax)) cls.push('is-current');

      cells.push(`<div class="${cls.filter(Boolean).join(' ')}"></div>`);
    }

    return `
      <div class="swing-row-v2">
        <div class="col-rank">${idx + 1}.</div>
        <div class="col-team-name">${escapeHtml(s.team)}</div>
        <div class="col-form">${formPills}</div>
        <div class="col-pld">${s.played}</div>
        <div class="col-pts">${s.points}</div>
        <div class="col-max">${maxPts}</div>
        <div class="col-gd">${s.gd > 0 ? '+' : ''}${s.gd}</div>
        <div class="col-opp">${oppHtml}</div>
        ${cells.join('')}
      </div>`;
  }).join('');

  const header = `
    <div class="swing-row-v2 is-header">
      <div class="col-rank">#</div>
      <div class="col-team-name">Club</div>
      <div class="col-form">Form</div>
      <div class="col-pld">P</div>
      <div class="col-pts">Pts</div>
      <div class="col-max">Max</div>
      <div class="col-gd">GD</div>
      <div class="col-opp">Opp</div>
      ${headerNums.join('')}
    </div>`;

  const legend = `
    <div class="swing-legend">
      <span class="leg-item"><span class="leg-circ leg-current"></span>Pre-GW position</span>
      <span class="leg-item"><span class="leg-dot leg-min"></span>Best possible</span>
      <span class="leg-item"><span class="leg-dot leg-max"></span>Worst possible</span>
      <span class="leg-item"><span class="leg-range"></span>Possible range</span>
      <span class="leg-item"><span class="leg-hatch"></span>Impossible</span>
    </div>`;

  wrap.innerHTML = `
    <div class="swing-table-v2" style="--positions:${POSITIONS}">
      ${header}
      ${rows}
    </div>
    ${legend}`;
}

function _zoneCol(p) {
  if (p <= 5)  return 'zone-cl';
  if (p <= 7)  return 'zone-el';
  if (p === 8) return 'zone-conf';
  if (p >= 18) return 'zone-rel';
  return '';
}

function _fmtDate(dateStr) {
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return dateStr;
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  } catch {
    return dateStr;
  }
}

function _fmtRange(start, end) {
  if (!start) return '';
  if (!end || start === end) return _fmtDate(start);
  return `${_fmtDate(start)} – ${_fmtDate(end)}`;
}

// ---------------------------------------------------------------------------
// F1 — next-race position swing
// ---------------------------------------------------------------------------

const F1_SWING_RUNS = 2000;
const F1_PTS_SCALE  = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1];

function _renderF1Swing() {
  const data = appState.leagues.f1;
  if (!data) return;

  const nextRace = data.fixtures
    .filter(f => !f.played && f.round)
    .sort((a, b) => a.round - b.round)[0];

  const gwLabel = document.getElementById('swing-gw-label');
  const meta    = document.getElementById('swing-meta');
  const wrap    = document.getElementById('swing-wrap');

  if (!nextRace) {
    if (gwLabel) gwLabel.innerHTML = '<strong>Season complete</strong>';
    if (meta)    meta.textContent  = '';
    if (wrap)    wrap.innerHTML    = '<p class="empty-msg">No remaining races to simulate.</p>';
    return;
  }

  const overrides = (appState.overrides[nextRace.id] && typeof appState.overrides[nextRace.id] === 'object')
    ? appState.overrides[nextRace.id] : {};

  const swing = _f1RaceSwing(data.standings, overrides);

  const titleEl = document.getElementById('swing-section-title');
  if (titleEl) titleEl.textContent = 'Championship positions after the next race';

  if (gwLabel) {
    gwLabel.innerHTML = `<strong>Round ${nextRace.round} · ${escapeHtml(nextRace.name)}</strong> · ${escapeHtml(nextRace.circuit)}`;
  }
  const pinnedCount = Object.keys(overrides).length;
  if (meta) {
    meta.textContent = `${F1_SWING_RUNS.toLocaleString()} sampled finishes${pinnedCount ? ` · ${pinnedCount} pinned` : ''}`;
  }

  _renderF1SwingTable(swing, data.standings);
}


function _f1RaceSwing(standings, overrides) {
  const N      = standings.length;
  const drvIdx = {};
  standings.forEach((s, i) => { drvIdx[s.driver] = i; });

  const basePts  = Float64Array.from(standings.map(s => s.points));
  const baseWins = Float64Array.from(standings.map(s => s.wins || 0));

  // Resolve pinned positions and DNFs from overrides
  const pinned = {};  // driver index → finish position (int)
  const dnfSet = new Set();
  for (const [driver, val] of Object.entries(overrides)) {
    const di = drvIdx[driver];
    if (di == null) continue;
    if (String(val).toUpperCase() === 'DNF') dnfSet.add(di);
    else { const p = parseInt(val, 10); if (!isNaN(p)) pinned[di] = p; }
  }

  // Strength weights for free drivers (simple: standing position + recent form)
  const strengthArr = Float64Array.from(standings.map((s, i) => {
    const standingScore = (N - i) / N;
    let formScore = standingScore;
    if (s.form && s.form.length) {
      const avg = s.form.reduce((a, b) => a + b, 0) / s.form.length;
      formScore = Math.max(0.02, 1 - (avg - 1) / 20);
    }
    return Math.max(0.02, 0.5 * standingScore + 0.5 * formScore);
  }));

  const swingMin = new Int32Array(N).fill(N + 1);
  const swingMax = new Int32Array(N).fill(0);

  const pts  = new Float64Array(N);
  const wins = new Float64Array(N);
  const order = new Int32Array(N);

  const takenSlots  = new Set(Object.values(pinned));
  const pinnedSet   = new Set(Object.keys(pinned).map(Number));
  const freeDrivers = standings.map((_, i) => i)
    .filter(i => !pinnedSet.has(i) && !dnfSet.has(i));
  const freeSlots = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].filter(p => !takenSlots.has(p));

  for (let k = 0; k < F1_SWING_RUNS; k++) {
    pts.set(basePts); wins.set(baseWins);

    // Apply pinned
    for (const [di, pos] of Object.entries(pinned)) {
      const i = Number(di);
      if (pos >= 1 && pos <= 10) pts[i] += F1_PTS_SCALE[pos - 1];
      if (pos === 1) wins[i]++;
    }

    // Sample free drivers into free slots
    const remaining = [...freeDrivers];
    for (let slotIdx = 0; slotIdx < Math.min(freeSlots.length, remaining.length); slotIdx++) {
      let total = 0;
      for (const di of remaining) total += strengthArr[di];
      if (total === 0) break;
      let r = Math.random() * total;
      let chosen = remaining[remaining.length - 1];
      for (const di of remaining) {
        r -= strengthArr[di];
        if (r <= 0) { chosen = di; break; }
      }
      remaining.splice(remaining.indexOf(chosen), 1);
      const pos = freeSlots[slotIdx];
      if (pos >= 1 && pos <= 10) pts[chosen] += F1_PTS_SCALE[pos - 1];
      if (pos === 1) wins[chosen]++;
    }

    // Sort championship standings
    for (let i = 0; i < N; i++) order[i] = i;
    _sortIndices(order, pts, wins, wins);   // use wins as gf proxy for F1

    for (let rank = 0; rank < N; rank++) {
      const di = order[rank];
      const pos = rank + 1;
      if (pos < swingMin[di]) swingMin[di] = pos;
      if (pos > swingMax[di]) swingMax[di] = pos;
    }
  }

  const out = {};
  standings.forEach((s, i) => { out[s.driver] = { min: swingMin[i], max: swingMax[i] }; });
  return out;
}


function _renderF1SwingTable(swing, standings) {
  const wrap = document.getElementById('swing-wrap');
  if (!wrap) return;

  const N = standings.length;

  const headerNums = [];
  for (let p = 1; p <= N; p++) {
    headerNums.push(`<div class="pos-num ${_f1ZoneCol(p, N)}">${p}</div>`);
  }

  const rows = standings.map((s, idx) => {
    const r = swing[s.driver];
    if (!r) return '';

    const form3 = (s.form || []).slice(-3).map(p => {
      const cls = p >= 21 ? 'swing-form-pill form-L' : p <= 3 ? 'swing-form-pill form-W' : p <= 10 ? 'swing-form-pill form-D' : 'swing-form-pill form-L';
      return `<span class="${cls}">${p >= 21 ? 'DNF' : 'P' + p}</span>`;
    }).join('');

    const cells = [];
    for (let p = 1; p <= N; p++) {
      const cls    = ['pos-cell', _f1ZoneCol(p, N)];
      const inRange = p >= r.min && p <= r.max;
      const isMin   = p === r.min;
      const isMax   = p === r.max;
      const isCur   = p === s.position;

      if (!inRange) cls.push('impossible');
      else if (!isMin && !isMax && !isCur) cls.push('in-range');
      if (isMin && !isMax) cls.push('is-min');
      if (isMax && !isMin) cls.push('is-max');
      if (isMin && isMax)  cls.push('is-locked');
      if (isCur)           cls.push('is-current');

      cells.push(`<div class="${cls.join(' ')}"></div>`);
    }

    return `
      <div class="swing-row-v2" style="--positions:${N}">
        <div class="col-rank">${idx + 1}.</div>
        <div class="col-team-name">${escapeHtml(s.driver)}</div>
        <div class="col-form">${form3}</div>
        <div class="col-pld">${s.wins || 0}</div>
        <div class="col-pts">${s.points}</div>
        <div class="col-max">—</div>
        <div class="col-gd">—</div>
        <div class="col-opp">${escapeHtml(s.team?.split(' ').pop() || '')}</div>
        ${cells.join('')}
      </div>`;
  }).join('');

  const header = `
    <div class="swing-row-v2 is-header" style="--positions:${N}">
      <div class="col-rank">#</div>
      <div class="col-team-name">Driver</div>
      <div class="col-form">Last 3</div>
      <div class="col-pld">W</div>
      <div class="col-pts">Pts</div>
      <div class="col-max">—</div>
      <div class="col-gd">—</div>
      <div class="col-opp">Team</div>
      ${headerNums.join('')}
    </div>`;

  const legend = `
    <div class="swing-legend">
      <span class="leg-item"><span class="leg-circ leg-current"></span>Current position</span>
      <span class="leg-item"><span class="leg-dot leg-min"></span>Best possible</span>
      <span class="leg-item"><span class="leg-dot leg-max"></span>Worst possible</span>
      <span class="leg-item"><span class="leg-range"></span>Possible range</span>
      <span class="leg-item"><span class="leg-hatch"></span>Impossible</span>
    </div>`;

  wrap.innerHTML = `
    <div class="swing-table-v2" style="--positions:${N}">
      ${header}${rows}
    </div>${legend}`;
}

function _f1ZoneCol(p, n) {
  if (p === 1)       return 'zone-f1-p1';
  if (p <= 3)        return 'zone-f1-podium';
  if (p <= 10)       return 'zone-f1-points';
  return '';
}

window.renderSwing = renderSwing;
