// The one way anything that is not CSS -- canvas text, three.js materials --
// gets at the theme's tokens (the :root block above). Looked up on each call,
// so it can never race the stylesheet.
function vizToken(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name);
  return v.trim() || fallback;
}
// One stat tile of the shared .metrics grid: the figure, an optional unit
// riding small beside it, and the label under it. Every page builds its
// headline numbers out of these, so a tile reads the same on all of them.
function vizCard(value, unit, label) {
  return `<div class="card"><div class="v">${value}` +
         (unit ? `<small>${unit}</small>` : '') +
         `</div><div class="l">${label}</div></div>`;
}
// A measurement row (.kv, css/theme.css): name left, figure ranged right in
// the mono face. Both arguments are markup.
function vizKv(k, v) {
  return `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
}
// A table of figures (table.vtab, css/theme.css): `head` the column titles,
// `rows` one array of cells per row, all markup. With rowHeads the first cell
// of each row is that row's label (a <th>), as in a matrix.
function vizTable(head, rows, {rowHeads = false} = {}) {
  const cell = (c, k) => rowHeads && k === 0 ? `<th>${c}</th>` : `<td>${c}</td>`;
  return '<table class="vtab"><thead><tr>' +
         head.map(h => `<th>${h}</th>`).join('') + '</tr></thead><tbody>' +
         rows.map(r => '<tr>' + r.map(cell).join('') + '</tr>').join('') +
         '</tbody></table>';
}
// A CSS linear-gradient through colorAt(t), t = 0..1 at n+1 even stops --
// the one way a page builds a colour bar's background.
function vizRampCss(colorAt, n = 10) {
  const stops = [];
  for (let k = 0; k <= n; k++) stops.push(`${colorAt(k / n)} ${100 * k / n}%`);
  return `linear-gradient(${stops.join(',')})`;
}
// Text that came from a run -- a candidate's label, a solver's error -- on its
// way into an innerHTML string. Nothing here composes markup from a payload
// without it.
function vizEsc(t) {
  return String(t).replace(/[&<>]/g, c => ({'&': '&amp;', '<': '&lt;',
                                            '>': '&gt;'}[c]));
}
// A list of views to pick between (css/theme.css .vlist): one button per row
// {label, value}, row `sel` marked; pressing one calls onPick(its index).
// `value` is markup the page composed, the label text from the run.
// A pick redraws the page under the list without moving the list on screen
// (vizKeepPlace).
function vizViewList(el, rows, sel, onPick) {
  el.innerHTML = rows.map((r, i) =>
      `<button type="button" class="vrow${i === sel ? ' sel' : ''}" ` +
      `data-i="${i}"><span>${vizEsc(r.label)}</span><b>${r.value}</b>` +
      '</button>').join('');
  for (const b of el.querySelectorAll('.vrow'))
    b.onclick = () => vizKeepPlace(el, () => onPick(+b.dataset.i));
}
// The nearest scrolling ancestor of `el` (on the split pages: the side panel).
function vizScrollBox(el) {
  for (let n = el.parentElement; n; n = n.parentElement) {
    const o = getComputedStyle(n).overflowY;
    if (o === 'auto' || o === 'scroll') return n;
  }
  return document.scrollingElement || document.documentElement;
}
// Run `redraw` and leave `el` where it was on screen. A redraw hides its
// sections before refilling them, so the panel briefly gets shorter and the
// browser clamps its scrollTop -- the reader lands back at the top. Anchoring
// on the element rather than restoring scrollTop also absorbs anything above
// it that changed height.
function vizKeepPlace(el, redraw) {
  const box = vizScrollBox(el), top = el.getBoundingClientRect().top;
  redraw();
  box.scrollTop += el.getBoundingClientRect().top - top;
}
// The reading column's width is the reader's, not the page's: a grip on the
// seam drags --rail-w and each page remembers its own (the grid viewer's
// column is deliberately narrower than the report's). Pages that are not
// split have no seam and get nothing. Runs itself; the scripts sit at the
// end of the body, so #side is already there.
(function vizRailGrip() {
  const side = document.getElementById('side');
  if (!side || !document.body.classList.contains('split')) return;
  const key = 'vizRailW:' + location.pathname.split('/').pop();
  // Never wider than leaves the viewport a usable strip, so a width saved on
  // a big window cannot swallow the view on a small one.
  const set = w => {
    w = Math.min(Math.max(w, 240), Math.max(innerWidth - 220, 240));
    document.body.style.setProperty('--rail-w', w + 'px');
    return w;
  };
  const saved = parseFloat(localStorage.getItem(key));
  if (saved > 0) set(saved);

  const grip = document.createElement('div');
  grip.id = 'railgrip';
  document.body.appendChild(grip);
  grip.addEventListener('pointerdown', e => {
    e.preventDefault();  // no text selection dragged out of the column
    grip.setPointerCapture(e.pointerId);
    grip.classList.add('drag');
    const move = ev => localStorage.setItem(key, set(innerWidth - ev.clientX));
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', () => {
      grip.removeEventListener('pointermove', move);
      grip.classList.remove('drag');
    }, {once: true});
  });
})();
// Remove and dispose every child of a three.js group. A page draws one run at
// a time into one such group (see vizRender below), so stepping through a
// folder of runs never leaks geometries or materials on the GPU.
function vizClearGroup(group) {
  for (let i = group.children.length - 1; i >= 0; i--) {
    const o = group.children[i];
    o.traverse(n => {
      if (n.geometry) n.geometry.dispose();
      if (n.material)
        (Array.isArray(n.material) ? n.material : [n.material])
            .forEach(m => m.dispose());
    });
    group.remove(o);
  }
}
// The state every render starts from. A page's panels live in #panels and its
// headline figures in #summary; both are put back on show, any DOM a metric
// panel mounted last time (.vizpanel) is taken away, and the note under the
// summary is cleared. Only a page drawing several runs in turn ever sees a
// second call, but the first one costs nothing.
function vizRenderReset() {
  const panels = document.getElementById('panels');
  if (panels) panels.style.display = '';
  const summary = document.getElementById('summary');
  if (summary) summary.style.display = '';
  const msg = document.getElementById('summarymsg');
  if (msg) msg.innerHTML = '';
  for (const el of document.querySelectorAll('.vizpanel')) el.remove();
}
// A page both flows draw (grid, wave) ships from both plugins: credit the one
// whose dump was read (scattering_*.js, or the monopole's pcb_*.js).
function vizCreditFlow() {
  const p = /scattering/.test(window.FDTD.dump || '') ? 'si' : 'ems';
  const a = document.querySelector('.credit a');
  if (!a) return;
  a.textContent = `kicad_${p}_plugin`;
  a.href = `https://github.com/admin-2026/kicad_${p}_plugin_pub`;
}
// What a page shows instead of panels when the selected run carries nothing to
// draw -- a scan candidate whose solve failed, say. Saying so is the point:
// leaving the previous run's charts standing under a new label would be a lie
// about which geometry they belong to.
function vizRenderEmpty(message) {
  const panels = document.getElementById('panels');
  if (panels) panels.style.display = 'none';
  const summary = document.getElementById('summary');
  if (summary) { summary.innerHTML = ''; summary.style.display = 'none'; }
  const msg = document.getElementById('summarymsg');
  if (msg) msg.innerHTML = `<span class="muted">${message}</span>`;
}
