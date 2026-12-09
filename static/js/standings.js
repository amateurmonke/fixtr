/* global appState, escapeHtml */

function renderStandings(league, standings) {
  const wrap = document.getElementById('standings-wrap');
  if (!wrap) return;

  if (league === 'epl') wrap.innerHTML = _eplTable(standings);
  else if (league === 'f1') wrap.innerHTML = _f1Table(standings);
}

// ---------------------------------------------------------------------------
// EPL
// ---------------------------------------------------------------------------

function _eplTable(standings) {
  const rows = standings.map((s, i) => {
    const pos = i + 1;
    const zoneClass = _eplZone(pos);
    const form = (s.form || []).map(r =>
      `<span class="form-dot form-${r}">${r}</span>`
    ).join('');

    return `
      <tr class="${zoneClass}">
        <td>${pos}</td>
        <td>${escapeHtml(s.team)}</td>
        <td>${s.played}</td>
        <td>${s.won}</td>
        <td>${s.drawn}</td>
        <td>${s.lost}</td>
        <td>${s.gd >= 0 ? '+' : ''}${s.gd}</td>
        <td class="pts">${s.points}</td>
        <td><div class="form-dots">${form}</div></td>
      </tr>`;
  }).join('');

  return `
    <table class="standings-table">
      <thead>
        <tr>
          <th>#</th><th>Club</th><th>P</th><th>W</th>
          <th>D</th><th>L</th><th>GD</th><th>Pts</th><th>Form</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

function _eplZone(pos) {
  if (pos <= 5)  return 'zone-cl';
  if (pos <= 7)  return 'zone-el';
  if (pos === 8) return 'zone-conf';
  if (pos >= 18) return 'zone-rel';
  return '';
}

// ---------------------------------------------------------------------------
// F1
// ---------------------------------------------------------------------------

function _f1Table(standings) {
  const leader = standings[0];
  const rows = standings.map((s, i) => {
    const pos = i + 1;
    const gap = i === 0 ? '—' : `-${(leader.points - s.points)}`;

    const form = (s.form || []).map(p => {
      const cls = p === 21 ? 'form-L'
                : p <= 3  ? 'form-W'
                : p <= 10 ? 'form-D'
                : 'form-muted';
      const label = p === 21 ? 'DNF' : `P${p}`;
      return `<span class="form-dot ${cls}" title="${label}">${p === 21 ? '✕' : p}</span>`;
    }).join('');

    return `
      <tr>
        <td>${pos}</td>
        <td>${escapeHtml(s.driver)}</td>
        <td>${escapeHtml(s.team)}</td>
        <td class="pts">${s.points}</td>
        <td>${gap}</td>
        <td>${s.wins}</td>
        <td><div class="form-dots">${form}</div></td>
      </tr>`;
  }).join('');

  return `
    <table class="standings-table">
      <thead>
        <tr>
          <th>#</th><th>Driver</th><th>Constructor</th>
          <th>Pts</th><th>Gap</th><th>W</th><th>Last ${standings[0]?.form?.length || 5}</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

window.renderStandings = renderStandings;
