// S-parameter traces, shared by the pages that carry an S sweep: the
// scattering report, and the antenna report of a run with several ports. A
// sweep is the dump's `sparams` object -- "fGHz" plus one dB array per entry
// the run measured ("s21") and one phase array beside it ("s21p"); an entry
// nobody measured is absent, so its trace is too, rather than drawn flat.

// The palette the traces cycle through, in the order the entries arrive.
const VIZ_S_COLORS = ['#3987e5', '#e66767', '#c98500', '#199e70', '#9b59b6',
                      '#16a2a2'];

// The dump's key of S_qp (1-based), as the solver spells it (sName in
// SSweep.cpp): "s21", and a comma only once an index has two digits --
// "s10,1" -- so "s11" is S(1,1) at any port count.
function vizSKey(q, p) {
  return 's' + (q > 9 || p > 9 ? q + ',' + p : '' + q + p);
}

// One trace per entry the run measured, in the dump's own order (column by
// column, so one excitation's entries sit together). `suffix` picks the
// quantity: '' the dB magnitude, 'p' the phase in degrees -- both panels
// derive their keys here, so a trace that exists in one exists in the other,
// with the same colour and the same dash. A column other than the first
// driven port's is dashed. Gating on the suffixed key is what makes a dump
// written before the phase existed produce no phase traces rather than a
// panel of undefined.
function vizSTraces(sweep, nPorts, drive, suffix) {
  const out = [];
  for (let p = 1; p <= nPorts; p++)
    for (let q = 1; q <= nPorts; q++) {
      const key = vizSKey(q, p);
      if (!sweep[key + suffix]) continue;
      const nm = key.toUpperCase();
      out.push({
        ys: sweep[key + suffix], color: VIZ_S_COLORS[out.length % VIZ_S_COLORS.length],
        label: suffix ? `∠${nm}` : `|${nm}|`, key: nm, dash: p === drive[0] ? 0 : 1,
        q, p,
      });
    }
  return out;
}

// The legend of both panels, drawn as the S matrix it names into element
// `leg`: a row per port the wave leaves by, a column per port driven -- only
// the columns the run measured, so a 13-port driven from 3 is 13 x 3, not
// 169 cells. Each cell carries its trace's colour and dash and hides the
// trace on both panels (they share the 'f' hidden set); a port number hides
// or shows its whole row or column, the corner every entry. The canvas legend it replaces covered
// the top of the plot once a four-port's sixteen labels wrapped.
function vizSLegend(leg, traces, nPorts) {
  const at = new Map(traces.map(t => [t.q + ',' + t.p, t]));
  const cols = [...new Set(traces.map(t => t.p))].sort((a, b) => a - b);
  const rows = Array.from({length: nPorts}, (_, i) => i + 1);
  const hidden = vizHiddenSet('f');
  const draw = () => {
    let h = '<table class="smatrix"><tr><th><button data-all="1" title=' +
            '"every entry">all</button></th>' +
            cols.map(p => `<th><button data-col="${p}" title="all driven ` +
                          `from port ${p}">${p}</button></th>`).join('') +
            '</tr>';
    for (const q of rows) {
      h += `<tr><th><button data-row="${q}" title="all measured at port ` +
           `${q}">${q}</button></th>`;
      for (const p of cols) {
        const t = at.get(q + ',' + p);
        h += t ? `<td><button data-k="${t.key}" style="--c:${t.color}"` +
                 ` class="${t.dash ? 'dash' : ''}" aria-pressed=` +
                 `"${!hidden.has(t.key)}">${t.key}</button></td>` : '<td></td>';
      }
      h += '</tr>';
    }
    leg.innerHTML = h + '</table><div class="smhint">Row: the port measured.' +
        ' Column: the port driven. Click an entry, a port number for its row or' +
        ' column, or "all", to hide or show it.</div>';
  };
  leg.onclick = e => {
    const c = e.target.closest('[data-k],[data-row],[data-col],[data-all]');
    if (!c) return;
    const d = c.dataset;
    const keys = traces.filter(t => d.all ? true : d.k ? t.key === d.k : d.row
                                   ? t.q === +d.row : t.p === +d.col)
                       .map(t => t.key);
    // A group with anything showing hides; one fully hidden comes back.
    vizToggleTraces('f', keys, keys.some(k => !hidden.has(k)));
    draw();
  };
  draw();
}

// The magnitude panel into canvas `magId` and, when the sweep carries phase,
// the phase panel into `phId` (revealing its section `phSecId`). Wrapped
// phase always spans exactly ±180, so its axis is pinned there: an
// auto-scaled one would make two boards impossible to compare by eye. Both
// join the 'f' cursor group and share the one matrix legend in `legId`.
function vizSParams(sweep, {nPorts, drive, band, magId, phId, phSecId, legId}) {
  const mag = vizSTraces(sweep, nPorts, drive, '');
  vizSLegend(document.getElementById(legId), mag, nPorts);
  vizPlot(magId, sweep.fGHz, mag,
          {xlabel: 'f [GHz]', ylabel: 'dB', band, yfloor: -80, link: 'f',
           legend: false});
  const phase = vizSTraces(sweep, nPorts, drive, 'p');
  if (!phase.length) return;
  document.getElementById(phSecId).style.display = '';
  vizPlot(phId, sweep.fGHz, phase,
          {xlabel: 'f [GHz]', ylabel: 'deg', band, ymin: -180, ymax: 180,
           link: 'f', legend: false});
}
