/* global appState, escapeHtml */

// ---------------------------------------------------------------------------
// Group tab state
// ---------------------------------------------------------------------------
let _wcActiveGroup = 'A';
let _wcSimResults  = null;  // set after simulation, used by tab clicks

// Eligible source groups per 3rd-place bracket slot
const _WC_THIRD_SLOTS_JS = {
  m74: ['A','B','C','D','F'],
  m77: ['C','D','F','G','H'],
  m79: ['C','E','F','H','I'],
  m80: ['E','H','I','J','K'],
  m81: ['B','E','F','I','J'],
  m82: ['A','E','H','I','J'],
  m85: ['E','F','G','I','J'],
  m87: ['D','E','I','J','L'],
};

// ---------------------------------------------------------------------------
// Simulation slot resolver
// ---------------------------------------------------------------------------

function _roundWinnerPctKey(stage) {
  if (stage === 'r32')   return 'r16_pct';
  if (stage === 'r16')   return 'qf_pct';
  if (stage === 'qf')    return 'semi_pct';
  if (stage === 'sf')    return 'finalist_pct';
  if (stage === 'final') return 'winner_pct';
  return 'qualify_pct';
}

function _resolveSimSlot(srcType, srcVal, fixtureMap, simResults, groupsMap, depth) {
  if (depth > 6) return null;

  if (srcType === '1') {
    const teams = groupsMap[srcVal] || [];
    return [...teams].sort((a, b) => (simResults[b]?.grp1_pct || 0) - (simResults[a]?.grp1_pct || 0))[0] || null;
  }
  if (srcType === '2') {
    const teams = groupsMap[srcVal] || [];
    return [...teams].sort((a, b) => (simResults[b]?.grp2_pct || 0) - (simResults[a]?.grp2_pct || 0))[0] || null;
  }
  if (srcType === '3') {
    const eligibleGroups = _WC_THIRD_SLOTS_JS[srcVal] || [];
    const teams = eligibleGroups.flatMap(g => groupsMap[g] || []);
    return teams.sort((a, b) => (simResults[b]?.grp3q_pct || 0) - (simResults[a]?.grp3q_pct || 0))[0] || null;
  }
  if (srcType === 'w') {
    const f = fixtureMap[srcVal];
    if (!f || !f.home_src || !f.away_src) return null;
    const teamA = _resolveSimSlot(f.home_src[0], f.home_src[1], fixtureMap, simResults, groupsMap, depth + 1);
    const teamB = _resolveSimSlot(f.away_src[0], f.away_src[1], fixtureMap, simResults, groupsMap, depth + 1);
    if (!teamA && !teamB) return null;
    if (!teamA) return teamB;
    if (!teamB) return teamA;
    const pctKey = _roundWinnerPctKey(f.stage);
    const pA = simResults[teamA]?.[pctKey] || 0;
    const pB = simResults[teamB]?.[pctKey] || 0;
    return pA >= pB ? teamA : teamB;
  }
  return null;
}

// ---------------------------------------------------------------------------
// Group standings
// ---------------------------------------------------------------------------

function renderWcGroupTabs(data, simResults) {
  const wrap = document.getElementById('standings-wrap');
  if (!wrap || !data) return;

  _wcSimResults = simResults || null;

  const groups        = data.groups || {};
  const groupStandings = data.group_standings || {};
  const letters       = Object.keys(groups).sort();

  const tabs = letters.map(g =>
    `<button class="wc-group-tab ${g === _wcActiveGroup ? 'active' : ''}" data-group="${g}">Group ${g}</button>`
  ).join('');

  const tableHtml = _wcGroupTable(groupStandings[_wcActiveGroup] || [], _wcActiveGroup, simResults);

  wrap.innerHTML = `
    <div class="wc-group-tabs">${tabs}</div>
    <div id="wc-group-table">${tableHtml}</div>`;

  wrap.querySelectorAll('.wc-group-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      _wcActiveGroup = btn.dataset.group;
      wrap.querySelectorAll('.wc-group-tab').forEach(b =>
        b.classList.toggle('active', b.dataset.group === _wcActiveGroup)
      );
      document.getElementById('wc-group-table').innerHTML =
        _wcGroupTable(groupStandings[_wcActiveGroup] || [], _wcActiveGroup, _wcSimResults);
    });
  });
}

function _wcGroupTable(teams, group, simResults) {
  if (!teams || !teams.length) return '<p class="empty-msg">No data.</p>';

  const hasQual = !!simResults;

  // When sim results exist, sort by qualify_pct; otherwise by pts/gd/gf
  const sorted = hasQual
    ? [...teams].sort((a, b) => (simResults[b.team]?.qualify_pct || 0) - (simResults[a.team]?.qualify_pct || 0))
    : [...teams].sort((a, b) => b.points - a.points || b.gd - a.gd || b.gf - a.gf);

  const rows = sorted.map((t, i) => {
    const pos   = i + 1;
    const zc    = pos <= 2 ? 'zone-wc-q' : pos === 3 ? 'zone-wc-3rd' : 'zone-wc-out';
    const gdStr = (t.gd >= 0 ? '+' : '') + t.gd;
    const qualPct = hasQual ? (simResults[t.team]?.qualify_pct ?? null) : null;
    const qualCell = hasQual
      ? `<td class="pts">${qualPct !== null ? Math.round(qualPct) + '%' : '—'}</td>`
      : '';
    return `<tr class="${zc}">
      <td>${pos}</td>
      <td class="team-name-cell">${escapeHtml(t.team)}</td>
      <td>${t.played}</td><td>${t.won}</td><td>${t.drawn}</td><td>${t.lost}</td>
      <td>${gdStr}</td><td>${t.gf}</td><td>${t.ga}</td><td class="pts">${t.points}</td>
      ${qualCell}
    </tr>`;
  }).join('');

  const qualHeader = hasQual ? '<th>Qual%</th>' : '';
  return `<table class="standings-table">
    <thead><tr>
      <th>#</th><th>Team</th><th>P</th><th>W</th><th>D</th><th>L</th>
      <th>GD</th><th>GF</th><th>GA</th><th>Pts</th>${qualHeader}
    </tr></thead>
    <tbody>${rows}</tbody>
  </table>`;
}


// ---------------------------------------------------------------------------
// Bracket renderer
// ---------------------------------------------------------------------------

function renderWcBracket(data, simResults) {
  const wrap = document.getElementById('bracket-wrap');
  if (!wrap) return;
  if (!data) { wrap.innerHTML = '<p class="empty-msg">No bracket data.</p>'; return; }

  const fixtureMap = {};
  (data.fixtures || []).forEach(f => { fixtureMap[f.id] = f; });
  const groupsMap = data.groups || {};

  // Left quarters: columns go R32 → R16 → QF (left to right)
  const topLeft = _bracketQuarter(
    ['m74','m77','m73','m75'], ['m89','m90'], 'm97',
    fixtureMap, simResults, groupsMap, false
  );
  const botLeft = _bracketQuarter(
    ['m76','m78','m79','m80'], ['m91','m92'], 'm99',
    fixtureMap, simResults, groupsMap, false
  );

  // Right quarters: reversed — columns display QF → R16 → R32 (left to right visually)
  const topRight = _bracketQuarter(
    ['m83','m84','m81','m82'], ['m93','m94'], 'm98',
    fixtureMap, simResults, groupsMap, true
  );
  const botRight = _bracketQuarter(
    ['m86','m88','m85','m87'], ['m95','m96'], 'm100',
    fixtureMap, simResults, groupsMap, true
  );

  const sf1  = _matchCardResolved(fixtureMap['m101'], 'SF',    '',                   simResults, fixtureMap, groupsMap);
  const sf2  = _matchCardResolved(fixtureMap['m102'], 'SF',    '',                   simResults, fixtureMap, groupsMap);
  const fin  = _matchCardResolved(fixtureMap['m103'], 'Final', 'bracket-final-card', simResults, fixtureMap, groupsMap);

  wrap.innerHTML = `
    <div class="bracket">
      <div class="bracket-half bracket-top">
        ${topLeft}
        <div class="bracket-sf-col">${sf1}</div>
        ${topRight}
      </div>
      <div class="bracket-final">
        ${fin}
      </div>
      <div class="bracket-half bracket-bottom">
        ${botLeft}
        <div class="bracket-sf-col">${sf2}</div>
        ${botRight}
      </div>
    </div>`;
}

function _bracketQuarter(r32Ids, r16Ids, qfId, fm, simResults, groupsMap, reversed) {
  const r32Cards = r32Ids.map(id => _matchCardResolved(fm[id], 'R32', '', simResults, fm, groupsMap)).join('');
  const r16Cards = r16Ids.map(id => _matchCardResolved(fm[id], 'R16', '', simResults, fm, groupsMap)).join('');
  const qfCard   = _matchCardResolved(fm[qfId], 'QF', '', simResults, fm, groupsMap);
  const cls = reversed ? 'bracket-quarter reversed' : 'bracket-quarter';
  return `<div class="${cls}">
    <div class="bracket-col">${r32Cards}</div>
    <div class="bracket-col">${r16Cards}</div>
    <div class="bracket-col">${qfCard}</div>
  </div>`;
}

function _matchCardResolved(f, stageLabel, extraClass, simResults, fixtureMap, groupsMap) {
  if (!f) {
    return `<div class="bracket-match ${extraClass}">
      <div class="bracket-match-label">${stageLabel}</div>
      <div class="bracket-team tbd">TBD</div>
      <div class="bracket-team tbd">TBD</div>
    </div>`;
  }

  let homeStr, awayStr;
  if (simResults && f.home_src && f.away_src) {
    homeStr = _resolveSimSlot(f.home_src[0], f.home_src[1], fixtureMap, simResults, groupsMap, 0) || f.home || 'TBD';
    awayStr = _resolveSimSlot(f.away_src[0], f.away_src[1], fixtureMap, simResults, groupsMap, 0) || f.away || 'TBD';
  } else {
    homeStr = f.home || 'TBD';
    awayStr = f.away || 'TBD';
  }

  const dateStr  = f.date ? _fmtBracketDate(f.date) : '';
  const played   = f.played ? 'played' : '';
  let homeScore  = '';
  let awayScore  = '';
  if (f.played && f.home_score != null) {
    homeScore = `<span class="bracket-score">${f.home_score}</span>`;
    awayScore = `<span class="bracket-score">${f.away_score}</span>`;
  }
  const homeTbd = (homeStr === 'TBD') ? 'tbd' : '';
  const awayTbd = (awayStr === 'TBD') ? 'tbd' : '';

  // For the Final with sim results, mark the projected winner
  let homeWin = '', awayWin = '';
  if (simResults && f.id === 'm103' && homeStr !== 'TBD' && awayStr !== 'TBD') {
    const hPct = simResults[homeStr]?.winner_pct || 0;
    const aPct = simResults[awayStr]?.winner_pct || 0;
    if (hPct > aPct) homeWin = ' projected-winner';
    else if (aPct > hPct) awayWin = ' projected-winner';
  }

  return `<div class="bracket-match ${extraClass} ${played}" data-match="${f.id || ''}">
    <div class="bracket-match-label">${stageLabel}${dateStr ? ' · ' + dateStr : ''}</div>
    <div class="bracket-team ${homeTbd}${homeWin}">${escapeHtml(homeStr)}${homeScore}</div>
    <div class="bracket-team ${awayTbd}${awayWin}">${escapeHtml(awayStr)}${awayScore}</div>
  </div>`;
}

function _fmtBracketDate(d) {
  try {
    const dt = new Date(d);
    if (isNaN(dt)) return '';
    return dt.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  } catch { return ''; }
}


// ---------------------------------------------------------------------------
// Post-simulation update
// ---------------------------------------------------------------------------

function updateWcAfterSim(results, data) {
  renderWcGroupTabs(data, results);
  renderWcBracket(data, results);
}


// ---------------------------------------------------------------------------
// WC heatmap (round-reached, replaces position heatmap)
// ---------------------------------------------------------------------------

function renderWcHeatmap(results) {
  const wrap   = document.getElementById('heatmap-chart-wrap');
  const canvas = document.getElementById('heatmap-chart');
  const empty  = document.getElementById('heatmap-empty');
  if (!wrap || !canvas) return;

  wrap.classList.remove('hidden');
  empty?.classList.add('hidden');

  const wcData = appState.leagues.wc;
  if (!wcData) return;

  const teams = (wcData.standings || [])
    .map(s => s.team)
    .filter(t => results[t])
    .sort((a, b) => (results[b]?.winner_pct || 0) - (results[a]?.winner_pct || 0));

  // Each column: probability of advancing OUT of / past that stage
  const ROUND_KEYS   = ['qualify_pct','r16_pct','qf_pct','semi_pct','finalist_pct','winner_pct'];
  const ROUND_LABELS = ['Qualify','R32 Win','R16 Win','QF Win','SF Win','Champion'];
  const numTeams = teams.length;
  const numCols  = ROUND_KEYS.length;

  // Per-column max for relative intensity scaling
  const colMaxes = ROUND_KEYS.map(key =>
    Math.max(...teams.map(t => results[t]?.[key] || 0), 1)
  );

  const cellW  = 60;
  const cellH  = 22;
  const labelW = 150;
  const labelH = 36;
  const dpr    = window.devicePixelRatio || 1;

  const widthCss  = labelW + numCols * cellW + 20;
  const heightCss = labelH + numTeams * cellH + 14;
  canvas.width  = widthCss  * dpr;
  canvas.height = heightCss * dpr;
  canvas.style.width  = widthCss  + 'px';
  canvas.style.height = heightCss + 'px';

  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);

  const bg     = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  const text   = getComputedStyle(document.documentElement).getPropertyValue('--text').trim();
  const muted  = getComputedStyle(document.documentElement).getPropertyValue('--text-muted').trim();
  const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim();

  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, widthCss, heightCss);

  ctx.fillStyle = muted;
  ctx.font = '600 10px Inter, sans-serif';
  ctx.textAlign = 'center';
  for (let c = 0; c < numCols; c++) {
    ctx.fillText(ROUND_LABELS[c], labelW + c * cellW + cellW / 2, labelH - 8);
  }

  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--border').trim();
  ctx.fillRect(0, labelH - 2, widthCss, 1);

  const probe = document.createElement('span');
  probe.style.color = accent;
  document.body.appendChild(probe);
  const computed = getComputedStyle(probe).color;
  probe.remove();
  const m = computed.match(/rgba?\(([^)]+)\)/);
  const parts = m ? m[1].split(',').map(s => parseFloat(s.trim())) : [0, 98, 51];

  for (let ti = 0; ti < teams.length; ti++) {
    const team = teams[ti];
    const res  = results[team] || {};
    const y = labelH + ti * cellH;

    ctx.fillStyle = text;
    ctx.font = '600 11px Inter, sans-serif';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    const label = team.length > 18 ? team.slice(0, 17) + '…' : team;
    ctx.fillText(label, labelW - 8, y + cellH / 2);

    for (let c = 0; c < ROUND_KEYS.length; c++) {
      const pct       = res[ROUND_KEYS[c]] || 0;
      const intensity = Math.min(pct / colMaxes[c], 1);
      const alpha     = 0.04 + intensity * 0.92;
      ctx.fillStyle = `rgba(${parts[0]},${parts[1]},${parts[2]},${alpha})`;
      ctx.fillRect(labelW + c * cellW + 1, y + 1, cellW - 2, cellH - 2);

      if (pct >= 3) {
        ctx.fillStyle = pct >= 40 ? '#ffffff' : text;
        ctx.font = '600 10px Inter, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(
          pct >= 99 ? '>99' : Math.round(pct).toString() + '%',
          labelW + c * cellW + cellW / 2,
          y + cellH / 2 + 1
        );
      }
    }
  }
}


// ---------------------------------------------------------------------------
// Zone legend for WC
// ---------------------------------------------------------------------------

function renderWcZoneLegend() {
  const el = document.getElementById('zone-legend');
  if (!el) return;
  el.innerHTML = [
    { color: 'var(--wc-q-left)',   label: 'Qualify (1st-2nd)' },
    { color: 'var(--wc-3rd-left)', label: 'Possible 3rd qualifier' },
    { color: 'var(--wc-out-left)', label: 'Eliminated (4th)' },
  ].map(l =>
    `<span class="legend-item"><span class="legend-dot" style="background:${l.color}"></span>${l.label}</span>`
  ).join('');
}


window.renderWcGroupTabs  = renderWcGroupTabs;
window.renderWcBracket    = renderWcBracket;
window.renderWcHeatmap    = renderWcHeatmap;
window.renderWcZoneLegend = renderWcZoneLegend;
window.updateWcAfterSim   = updateWcAfterSim;
