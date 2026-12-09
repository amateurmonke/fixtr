/* global appState, escapeHtml, renderSwing */

const TOTAL_GWS = 38;
let _selectedGw       = null;   // 1..38  (EPL)
let _selectedRound    = null;   // 1..N   (F1)
let _selectedMatchday = null;   // 1..3   (WC)
let _navListenersAttached = false;

function renderFixtures(league, fixtures) {
  const wrap = document.getElementById('fixtures-wrap');
  if (!wrap) return;

  _showGwControls(true);
  if (league === 'epl') {
    _ensureSelectedGw(fixtures);
    _renderEpl(fixtures);
  } else if (league === 'f1') {
    _ensureSelectedRound(fixtures);
    _renderF1Race(fixtures);
  } else if (league === 'wc') {
    _ensureSelectedMatchday(fixtures);
    _renderWcMatchday(fixtures);
  }
  _syncNavUi(league);
  _attachNavListeners();
}

function resetWcMatchday()    { _selectedMatchday = null; }
function resetRoundSelection() { _selectedRound = null; }


// ---------------------------------------------------------------------------
// Navigation controls — one set of listeners shared by every league.
//
// The prev/next/input controls are a single DOM element reused by all three
// leagues, so each league must NOT attach its own listeners: doing so left
// EPL and F1 handlers both firing on every click, and the F1 handler would
// paint an F1 race card over the EPL fixture list after switching tabs.
// Instead, one handler dispatches on the active league.
// ---------------------------------------------------------------------------

const _NAV = {
  epl: {
    label: 'Gameweek',
    get: () => _selectedGw,
    set: v => { _selectedGw = v; },
    max: () => TOTAL_GWS,
    render: () => {
      const d = appState.leagues.epl;
      if (d) _renderEpl(d.fixtures);
      if (typeof renderSwing === 'function') renderSwing();
    },
  },
  f1: {
    label: 'Round',
    get: () => _selectedRound,
    set: v => { _selectedRound = v; },
    max: () => _f1MaxRound(appState.leagues.f1?.fixtures || []),
    render: () => { const d = appState.leagues.f1; if (d) _renderF1Race(d.fixtures); },
  },
  wc: {
    label: 'Matchday',
    get: () => _selectedMatchday,
    set: v => { _selectedMatchday = v; },
    max: () => 3,
    render: () => { const d = appState.leagues.wc; if (d) _renderWcMatchday(d.fixtures); },
  },
};

function _showGwControls(show) {
  const nav  = document.getElementById('gw-nav');
  const meta = document.getElementById('gw-meta');
  if (!nav || !meta) return;
  nav.style.display  = show ? '' : 'none';
  meta.style.display = show ? '' : 'none';
}

function _syncNavUi(league) {
  const cfg = _NAV[league];
  if (!cfg) return;
  const input = document.getElementById('gw-input');
  const total = document.getElementById('gw-total');
  const label = document.getElementById('gw-label-text');
  if (label) label.textContent = cfg.label;
  if (total) total.textContent = String(cfg.max());
  if (input) {
    input.max = String(cfg.max());
    input.value = String(cfg.get() ?? '');
  }
}

function _navSet(n) {
  const cfg = _NAV[appState.activeLeague];
  const input = document.getElementById('gw-input');
  if (!cfg) return;
  n = Math.max(1, Math.min(cfg.max(), n));
  if (n === cfg.get()) { if (input) input.value = String(n); return; }
  cfg.set(n);
  if (input) input.value = String(n);
  cfg.render();
}

function _attachNavListeners() {
  if (_navListenersAttached) return;
  const input = document.getElementById('gw-input');
  const prev  = document.getElementById('gw-prev');
  const next  = document.getElementById('gw-next');
  if (!input) return;
  _navListenersAttached = true;

  const current = () => _NAV[appState.activeLeague]?.get() ?? 1;
  prev?.addEventListener('click', () => _navSet(current() - 1));
  next?.addEventListener('click', () => _navSet(current() + 1));
  input.addEventListener('change', () => _navSet(parseInt(input.value, 10) || current()));
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp')   { e.preventDefault(); _navSet(current() + 1); }
    if (e.key === 'ArrowDown') { e.preventDefault(); _navSet(current() - 1); }
  });
}

function _ensureSelectedGw(fixtures) {
  if (_selectedGw != null) return;
  // Default: first GW with any unplayed fixture
  const upcoming = fixtures.filter(f => !f.played && f.week).map(f => f.week);
  _selectedGw = upcoming.length ? Math.min(...upcoming) : TOTAL_GWS;
}

function _f1MaxRound(fixtures) {
  const rounds = fixtures.map(f => f.round).filter(Boolean);
  return rounds.length ? Math.max(...rounds) : 24;
}

function _ensureSelectedRound(fixtures) {
  if (_selectedRound != null) return;
  const upcoming = fixtures.filter(f => !f.played && f.round).map(f => f.round);
  _selectedRound = upcoming.length ? Math.min(...upcoming) : _f1MaxRound(fixtures);
}

function _ensureSelectedMatchday(fixtures) {
  if (_selectedMatchday != null) return;
  const upcoming = fixtures
    .filter(f => f.stage === 'group' && !f.played && f.matchday)
    .map(f => f.matchday);
  _selectedMatchday = upcoming.length ? Math.min(...upcoming) : 1;
}


// ---------------------------------------------------------------------------
// EPL — render selected GW's fixtures
// ---------------------------------------------------------------------------

function _renderEpl(fixtures) {
  const wrap = document.getElementById('fixtures-wrap');
  const meta = document.getElementById('gw-meta');

  const gwGames = fixtures
    .filter(f => f.week === _selectedGw)
    .sort((a, b) => (a.date || '').localeCompare(b.date || ''));

  // GW meta line
  if (meta) {
    if (!gwGames.length) {
      meta.textContent = '';
    } else {
      const start = gwGames[0].date;
      const end   = gwGames[gwGames.length - 1].date;
      const playedN = gwGames.filter(f => f.played).length;
      const status = playedN === gwGames.length ? 'completed'
                   : playedN === 0 ? 'upcoming'
                   : `${playedN}/${gwGames.length} played`;
      meta.textContent = `${_fmtRange(start, end)} · ${gwGames.length} fixtures · ${status}`;
    }
  }

  if (!gwGames.length) {
    wrap.innerHTML = '<p class="empty-msg">No fixtures in this gameweek.</p>';
    return;
  }

  wrap.innerHTML = gwGames.map(f => f.played ? _eplPlayedCard(f) : _eplUpcomingCard(f)).join('');
  _attachScoreListeners(wrap);
}

function _eplUpcomingCard(f) {
  const standings = appState.currentStandings;
  const sixPointer = _isSixPointer(f.home, f.away, standings);

  const override = appState.overrides[f.id];
  const hasOvr = override && typeof override === 'object' && override.home != null && override.away != null;
  const hs = hasOvr ? override.home : '';
  const as = hasOvr ? override.away : '';

  const badge = sixPointer
    ? `<span class="six-pointer-badge" title="Teams within 6 pts in same zone">6-pointer</span>`
    : '';
  const dateStr = f.date ? _fmtDate(f.date) : '';

  return `
    <div class="fixture-card upcoming ${sixPointer ? 'six-pointer' : ''} ${hasOvr ? 'played-edited' : ''}" data-fixture="${f.id}">
      <span class="fixture-team fixture-home">${escapeHtml(f.home)}</span>
      <div class="fixture-vs">
        ${badge}
        <span class="fixture-date">${dateStr}</span>
        <div class="score-edit">
          <input class="score-input ${hasOvr ? 'edited' : ''}" data-fixture="${f.id}" data-side="home"
                 type="number" inputmode="numeric" min="0" max="20" step="1" value="${hs}" placeholder="–">
          <span class="score-dash">vs</span>
          <input class="score-input ${hasOvr ? 'edited' : ''}" data-fixture="${f.id}" data-side="away"
                 type="number" inputmode="numeric" min="0" max="20" step="1" value="${as}" placeholder="–">
        </div>
      </div>
      <span class="fixture-team fixture-away">${escapeHtml(f.away)}</span>
    </div>`;
}

function _eplPlayedCard(f) {
  const dateStr = f.date ? _fmtDate(f.date) : '';
  const override = appState.overrides[f.id];
  const hs = (override && typeof override === 'object') ? override.home : f.home_score;
  const as = (override && typeof override === 'object') ? override.away : f.away_score;
  const edited = override && typeof override === 'object'
    && (override.home !== f.home_score || override.away !== f.away_score);

  return `
    <div class="fixture-card played ${edited ? 'played-edited' : ''}" data-fixture="${f.id}">
      <span class="fixture-team fixture-home">${escapeHtml(f.home)}</span>
      <div class="fixture-vs">
        <span class="fixture-status ft">FT</span>
        <div class="score-edit">
          <input class="score-input ${edited ? 'edited' : ''}" data-fixture="${f.id}" data-side="home"
                 type="number" inputmode="numeric" min="0" max="20" step="1" value="${hs ?? ''}">
          <span class="score-dash">–</span>
          <input class="score-input ${edited ? 'edited' : ''}" data-fixture="${f.id}" data-side="away"
                 type="number" inputmode="numeric" min="0" max="20" step="1" value="${as ?? ''}">
        </div>
        <span class="fixture-date">${dateStr}</span>
      </div>
      <span class="fixture-team fixture-away">${escapeHtml(f.away)}</span>
    </div>`;
}

function _attachScoreListeners(wrap) {
  wrap.querySelectorAll('.score-input').forEach(inp => {
    inp.addEventListener('input', () => _onScoreInput(inp));
    inp.addEventListener('change', () => _onScoreInput(inp));
  });
}

function _onScoreInput(inp) {
  const fid = inp.dataset.fixture;
  // Score cards are shared by the EPL and World Cup views, so look the
  // fixture up in whichever league is active.
  const league  = appState.activeLeague;
  const fixture = (appState.leagues[league]?.fixtures || []).find(f => f.id === fid);
  if (!fixture) return;

  const card = inp.closest('.fixture-card');
  const homeInp = card.querySelector('.score-input[data-side="home"]');
  const awayInp = card.querySelector('.score-input[data-side="away"]');
  const homeRaw = homeInp.value;
  const awayRaw = awayInp.value;

  const clear = () => {
    delete appState.overrides[fid];
    card.classList.remove('played-edited');
    homeInp.classList.remove('edited');
    awayInp.classList.remove('edited');
  };

  if (homeRaw === '' || awayRaw === '') { clear(); return; }
  const home = parseInt(homeRaw, 10);
  const away = parseInt(awayRaw, 10);
  if (Number.isNaN(home) || Number.isNaN(away) || home < 0 || away < 0) return;

  if (fixture.played && home === fixture.home_score && away === fixture.away_score) {
    clear();
    return;
  }

  appState.overrides[fid] = { home, away };
  card.classList.add('played-edited');
  homeInp.classList.add('edited');
  awayInp.classList.add('edited');
}


// ---------------------------------------------------------------------------
// F1 — race view
// ---------------------------------------------------------------------------

function _renderF1Race(fixtures) {
  const wrap = document.getElementById('fixtures-wrap');
  const meta = document.getElementById('gw-meta');
  const race = fixtures.find(f => f.round === _selectedRound);

  if (!race) {
    wrap.innerHTML = '<p class="empty-msg">No race data for this round.</p>';
    if (meta) meta.textContent = '';
    return;
  }

  if (meta) {
    const dateStr = race.date ? _fmtDate(race.date) : '';
    const status  = race.played ? 'completed' : 'upcoming';
    meta.textContent = `${race.name} · ${race.circuit}${race.country ? ' · ' + race.country : ''}${dateStr ? ' · ' + dateStr : ''} · ${status}`;
  }

  if (race.played) {
    wrap.innerHTML = '<p class="empty-msg">This race has already been run — results are already in the standings.</p>';
    return;
  }

  wrap.innerHTML = _f1RaceCard(race);

  wrap.querySelectorAll('.f1-pos-select').forEach(sel => {
    const { fixture: fid, driver } = sel.dataset;
    sel.addEventListener('change', () => {
      if (!appState.overrides[fid] || typeof appState.overrides[fid] !== 'object') {
        appState.overrides[fid] = {};
      }
      const val = sel.value;
      if (val === '') {
        delete appState.overrides[fid][driver];
        if (!Object.keys(appState.overrides[fid]).length) delete appState.overrides[fid];
      } else if (val === 'DNF') {
        appState.overrides[fid][driver] = 'DNF';
      } else {
        appState.overrides[fid][driver] = parseInt(val, 10);
      }
      _highlightRaceRow(sel.closest('.race-driver-row'), val);
      if (typeof renderSwing === 'function') renderSwing();
    });
  });
}

function _f1RaceCard(f) {
  const standings = appState.leagues.f1?.standings || [];
  const override  = (appState.overrides[f.id] && typeof appState.overrides[f.id] === 'object')
    ? appState.overrides[f.id] : {};

  const posOpts = [
    '<option value="">—</option>',
    ...[...Array(20)].map((_, i) => `<option value="${i + 1}">P${i + 1}</option>`),
    '<option value="DNF">DNF</option>',
  ].join('');

  const driverRows = standings.map(d => {
    const cur    = override[d.driver];
    const selVal = cur === 'DNF' ? 'DNF' : (cur != null ? String(cur) : '');
    const isDnf  = cur === 'DNF';
    const isSet  = selVal !== '';

    const form3 = (d.form || []).slice(-3).map(p => {
      const cls = p >= 21 ? 'form-L' : p <= 3 ? 'form-W' : p <= 10 ? 'form-D' : 'form-muted';
      return `<span class="f1-form-pip ${cls}" title="${p >= 21 ? 'DNF' : 'P' + p}"></span>`;
    }).join('');

    const opts = posOpts.replace(
      `value="${selVal}"`,
      `value="${selVal}" selected`
    );

    return `
      <div class="race-driver-row ${isDnf ? 'is-dnf' : isSet ? 'is-set' : ''}">
        <div class="race-driver-info">
          <span class="race-driver-name">${escapeHtml(d.driver)}</span>
          <span class="race-driver-team">${escapeHtml(d.team)}</span>
        </div>
        <div class="race-driver-right">
          <div class="f1-form-pips">${form3}</div>
          <select class="f1-pos-select" data-fixture="${f.id}" data-driver="${escapeHtml(d.driver)}">
            ${opts}
          </select>
        </div>
      </div>`;
  }).join('');

  return `<div class="race-card-full">${driverRows}</div>`;
}

function _highlightRaceRow(row, val) {
  if (!row) return;
  row.classList.toggle('is-dnf', val === 'DNF');
  row.classList.toggle('is-set', val !== '' && val !== 'DNF');
}


// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function _isSixPointer(teamA, teamB, standings) {
  if (!standings || !standings.length) return false;
  const byKey = {};
  standings.forEach(s => { byKey[s.team] = s; });
  const a = byKey[teamA];
  const b = byKey[teamB];
  if (!a || !b) return false;
  if (Math.abs(a.points - b.points) > 6) return false;
  const zoneA = _teamZone(a.position);
  const zoneB = _teamZone(b.position);
  return zoneA === zoneB && zoneA !== 'mid';
}

function _teamZone(pos) {
  if (pos <= 5)  return 'cl';
  if (pos <= 7)  return 'el';
  if (pos === 8) return 'conf';
  if (pos >= 18) return 'rel';
  return 'mid';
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

function _fmtRange(startStr, endStr) {
  if (!startStr) return '';
  if (!endStr || startStr === endStr) return _fmtDate(startStr);
  return `${_fmtDate(startStr)} – ${_fmtDate(endStr)}`;
}

// ---------------------------------------------------------------------------
// WC — matchday view (matchdays 1–3, group fixtures only)
// ---------------------------------------------------------------------------

function _renderWcMatchday(fixtures) {
  const wrap = document.getElementById('fixtures-wrap');
  const meta = document.getElementById('gw-meta');
  if (!wrap) return;

  const mdGames = fixtures
    .filter(f => f.stage === 'group' && f.matchday === _selectedMatchday)
    .sort((a, b) => (a.group || '').localeCompare(b.group || '') || (a.date || '').localeCompare(b.date || ''));

  if (meta) {
    const playedN = mdGames.filter(f => f.played).length;
    const status = playedN === mdGames.length ? 'completed'
                 : playedN === 0 ? 'upcoming'
                 : `${playedN}/${mdGames.length} played`;
    meta.textContent = `Matchday ${_selectedMatchday} · ${mdGames.length} fixtures · ${status}`;
  }

  if (!mdGames.length) {
    wrap.innerHTML = '<p class="empty-msg">No fixtures for this matchday.</p>';
    return;
  }

  // Group by group letter
  const byGroup = {};
  mdGames.forEach(f => { (byGroup[f.group] = byGroup[f.group] || []).push(f); });

  let html = '';
  Object.keys(byGroup).sort().forEach(g => {
    html += `<div class="wc-group-header">Group ${g}</div>`;
    html += byGroup[g].map(f => f.played ? _eplPlayedCard(f) : _eplUpcomingCard(f)).join('');
  });

  wrap.innerHTML = html;
  _attachScoreListeners(wrap);
}


window.renderFixtures      = renderFixtures;
window.resetRoundSelection = resetRoundSelection;
window.resetWcMatchday     = resetWcMatchday;
window.getSelectedGw       = () => _selectedGw;
