/* global appState, renderWcHeatmap */

function _cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function _chartFont() {
  return { family: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif', size: 11 };
}

// Resolve any CSS color to its [r, g, b] components (one DOM probe per call,
// so resolve once per render rather than once per heatmap cell).
function _rgbParts(color) {
  const probe = document.createElement('span');
  probe.style.color = color;
  document.body.appendChild(probe);
  const computed = getComputedStyle(probe).color;
  probe.remove();
  const m = computed.match(/rgba?\(([^)]+)\)/);
  if (!m) return [0, 98, 51];
  return m[1].split(',').slice(0, 3).map(s => parseFloat(s.trim()));
}


// ---------------------------------------------------------------------------
// Position heatmap
// ---------------------------------------------------------------------------

function renderHeatmap(results, league) {
  if (league === 'wc') { renderWcHeatmap(results); return; }
  const wrap   = document.getElementById('heatmap-chart-wrap');
  const canvas = document.getElementById('heatmap-chart');
  const empty  = document.getElementById('heatmap-empty');
  if (!wrap || !canvas) return;

  wrap.classList.remove('hidden');
  empty?.classList.add('hidden');

  const teams    = _orderedTeams(results, league);
  const numTeams = teams.length;
  const numPos   = numTeams;

  const cellW = 36;
  const cellH = 24;
  const labelW = 160;
  const labelH = 24;

  const dpr = window.devicePixelRatio || 1;
  const widthCss  = labelW + numPos * cellW + 20;
  const heightCss = labelH + numTeams * cellH + 14;
  canvas.width  = widthCss  * dpr;
  canvas.height = heightCss * dpr;
  canvas.style.width  = widthCss  + 'px';
  canvas.style.height = heightCss + 'px';

  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);

  const bg     = _cssVar('--bg');
  const text   = _cssVar('--text');
  const muted  = _cssVar('--text-muted');
  const [ar, ag, ab] = _rgbParts(_cssVar('--accent'));

  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, widthCss, heightCss);

  // Column header
  ctx.fillStyle = muted;
  ctx.font = '600 10px ' + _chartFont().family;
  ctx.textAlign = 'center';
  for (let p = 0; p < numPos; p++) {
    ctx.fillText(String(p + 1), labelW + p * cellW + cellW / 2, labelH - 6);
  }

  // Header underline
  ctx.fillStyle = _cssVar('--border');
  ctx.fillRect(0, labelH - 2, widthCss, 1);

  // Rows
  for (let ti = 0; ti < teams.length; ti++) {
    const team = teams[ti];
    const row  = results[team]?.position_distribution || {};
    const y    = labelH + ti * cellH;

    // Team label
    ctx.fillStyle = text;
    ctx.font = '600 11.5px ' + _chartFont().family;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    ctx.fillText(
      team.length > 20 ? team.slice(0, 19) + '…' : team,
      labelW - 10,
      y + cellH / 2
    );

    // Cells
    for (let p = 0; p < numPos; p++) {
      const pct = row[String(p + 1)] || 0;
      const intensity = Math.min(pct / 55, 1);
      const alpha = 0.04 + intensity * 0.92;
      ctx.fillStyle = `rgba(${ar}, ${ag}, ${ab}, ${alpha})`;
      ctx.fillRect(labelW + p * cellW + 1, y + 1, cellW - 2, cellH - 2);

      if (pct >= 4) {
        ctx.fillStyle = pct >= 45 ? '#ffffff' : text;
        ctx.font = '600 10px ' + _chartFont().family;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(
          pct >= 99 ? '99' : Math.round(pct).toString(),
          labelW + p * cellW + cellW / 2,
          y + cellH / 2 + 1
        );
      }
    }
  }
}


// ---------------------------------------------------------------------------
// Featured odds table (the editorial centerpiece)
// ---------------------------------------------------------------------------

function renderFeaturedOdds(results, league) {
  const wrap = document.getElementById('featured-odds-wrap');
  if (!wrap) return;

  const teams = _orderedTeams(results, league);
  const cols  = _oddsColumns(league);

  const head = `
    <tr>
      <th class="rank-col">#</th>
      <th class="team-col">${league === 'f1' ? 'Driver' : 'Club'}</th>
      ${cols.map(c => `<th>${c.label}</th>`).join('')}
    </tr>`;

  const rows = teams.map((team, i) => {
    const r = results[team] || {};
    const cells = cols.map(c => {
      const v = r[c.key] ?? 0;
      const barCls = c.tone === 'danger' ? 'danger' : c.tone === 'muted' ? 'muted' : '';
      const pctCls = v >= 0.5 ? 'pct-strong' : 'pct-faint';
      const display = _fmtPct(v);
      return `<td>
        <span class="odds-cell">
          <span class="odds-bar ${barCls}"><span style="width:${Math.min(v, 100).toFixed(1)}%"></span></span>
          <span class="pct-value ${pctCls}">${display}</span>
        </span>
      </td>`;
    }).join('');

    return `<tr>
      <td class="rank-col">${i + 1}</td>
      <td class="team-col">${_escape(team)}</td>
      ${cells}
    </tr>`;
  }).join('');

  wrap.innerHTML = `<table class="featured-odds">
    <thead>${head}</thead>
    <tbody>${rows}</tbody>
  </table>`;
}

function _fmtPct(v) {
  if (v >= 99.5) return '>99%';   // anything that would round to "100%"
  if (v < 0.05)  return '—';
  if (v < 1)     return '<1%';
  return v.toFixed(0) + '%';
}

function _escape(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}


// ---------------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------------

function _orderedTeams(results, league) {
  const data = appState.leagues[league];
  if (league === 'f1') return (data?.standings || []).map(s => s.driver).filter(d => results[d]);
  if (league === 'wc') {
    // Order by winner_pct desc, show top 24
    return (data?.standings || [])
      .map(s => s.team)
      .filter(t => results[t])
      .sort((a, b) => (results[b]?.winner_pct || 0) - (results[a]?.winner_pct || 0))
      .slice(0, 24);
  }
  return (data?.standings || []).map(s => s.team).filter(t => results[t]);
}

function _oddsColumns(league) {
  if (league === 'epl') return [
    { key: 'title_pct',      label: 'Title',      tone: 'accent' },
    { key: 'cl_pct',         label: 'CL (1–5)',   tone: 'accent' },
    { key: 'el_pct',         label: 'EL (6–7)',   tone: 'muted'  },
    { key: 'conf_pct',       label: 'Conf (8)',   tone: 'muted'  },
    { key: 'relegation_pct', label: 'Relegation', tone: 'danger' },
  ];
  if (league === 'f1') return [
    { key: 'title_pct', label: 'Championship', tone: 'accent' },
  ];
  if (league === 'wc') return [
    { key: 'winner_pct',   label: 'Winner',    tone: 'accent' },
    { key: 'finalist_pct', label: 'Final',     tone: 'accent' },
    { key: 'semi_pct',     label: 'Semi',      tone: 'muted'  },
    { key: 'qf_pct',       label: 'QF',        tone: 'muted'  },
    { key: 'qualify_pct',  label: 'Qualify',   tone: 'muted'  },
  ];
  return [];
}

window.renderHeatmap = renderHeatmap;
window.renderFeaturedOdds = renderFeaturedOdds;
