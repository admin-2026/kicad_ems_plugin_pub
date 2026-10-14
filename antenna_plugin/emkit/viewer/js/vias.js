// The vias as the lattice has them (the dump's `vias` section, written by
// src/ems/pcb/via/Overlay.cpp). A footprint's cells are already drawn by the
// "Vias" cell group, shown as the cell model's row; a wire and a strip fill
// no cell, so this is the only picture of them, in the wire model's row: a
// wire as a cylinder of its DRAWN radius on its node line -- the radius the
// thin-wire correction gives it, not the cell it sits in -- and a strip as a
// plate along its node path, both over the barrel's z span.
// A via the lattice checks flagged (VIA-010..013) is drawn again, in the
// warning colour, in a row of its own.
function vizGridVias(THREE, ctx) {
  const {entries, group, mid, wid, data} = ctx;
  const vias = data.vias;
  if (!vias || !vias.length) return;
  const N = [data.x, data.y, data.z];
  const n = data.n;

  // Node line a, index i, in scene units; metres to scene units at cell i.
  const node = (a, i) => i < n[a] ? mid(a, i) - wid(a, i) / 2
                                  : mid(a, n[a] - 1) + wid(a, n[a] - 1) / 2;
  const scale = (a, i) => {
    const c = Math.min(i, n[a] - 1);
    return wid(a, c) / (N[a][c + 1] - N[a][c]);
  };
  const material = color => new THREE.MeshBasicMaterial({
    color, transparent: true, opacity: 0.85, depthWrite: false});

  // One barrel's own objects: a cylinder per wire node, a plate per path step,
  // a box over a footprint's cells (drawn only when flagged -- its cells are
  // the "Vias" group's).
  function shapes(v, color, footprints) {
    const out = [];
    const z0 = node(2, v.z[0]), z1 = node(2, v.z[1]);
    const h = Math.max(z1 - z0, 1e-6), zc = 0.5 * (z0 + z1);
    if (v.k === 'w') {
      const [i, j] = v.n;
      const r = Math.max(v.r * scale(0, i), 1e-6);
      const g = new THREE.CylinderGeometry(r, r, h, 16);
      g.rotateX(Math.PI / 2);
      const m = new THREE.Mesh(g, material(color));
      m.position.set(node(0, i), node(1, j), zc);
      out.push(m);
    } else if (v.k === 's') {
      for (let q = 0; q + 3 < v.n.length; q += 2) {
        const x0 = node(0, v.n[q]), y0 = node(1, v.n[q + 1]);
        const x1 = node(0, v.n[q + 2]), y1 = node(1, v.n[q + 3]);
        const t = 0.15 * Math.min(wid(0, Math.min(v.n[q], n[0] - 1)),
                                  wid(1, Math.min(v.n[q + 1], n[1] - 1)));
        const g = new THREE.BoxGeometry(Math.max(Math.abs(x1 - x0), t),
                                        Math.max(Math.abs(y1 - y0), t), h);
        const m = new THREE.Mesh(g, material(color));
        m.position.set(0.5 * (x0 + x1), 0.5 * (y0 + y1), zc);
        out.push(m);
      }
    } else if (footprints && v.b[2] >= v.b[0]) {
      const x0 = node(0, v.b[0]), x1 = node(0, v.b[2] + 1);
      const y0 = node(1, v.b[1]), y1 = node(1, v.b[3] + 1);
      const m = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, y1 - y0, h),
                               material(color));
      m.position.set(0.5 * (x0 + x1), 0.5 * (y0 + y1), zc);
      out.push(m);
    }
    for (const o of out) group.add(o);
    return out;
  }

  // Two rows, one per model (docs/proposal-via-wire-or-cell.md): the
  // footprints' cells are the dump's "Vias" cell group, relabelled here; the
  // wires and strips fill no cell and get a row of their own, in a colour of
  // their own. Both count vias, not cells, and say what their model is.
  // What each model is, behind its row's info circle (grid.js `note`).
  const WIRE_NOTE =
      'A via thinner than the mesh cell around it (radius up to 0.72 of a ' +
      'cell). The simulator runs a mesh line through the drill\'s centre ' +
      'and models the barrel as a thin wire on it, corrected to the drill\'s ' +
      'true radius, so it conducts like the real via rather than like a ' +
      'whole cell of metal. Drawn at that radius.';
  const CELL_NOTE =
      'A via the mesh resolves: too wide for the wire model on its cell, or ' +
      'resolved by the config (via_cells). The simulator fills the mesh ' +
      'cells inside the drill with metal through every layer the via joins; ' +
      'under refine_xy, mesh lines on the drill\'s edges keep the column ' +
      'the drill\'s width.';
  const layout = vias.filter(v => v.o === 'l');
  const host = entries.find(e => e.label === 'Vias' && e.cells);
  if (host) {
    host.label = 'Vias: cell model';
    host.count = layout.filter(v => v.k === 'f').length;
    host.note = CELL_NOTE;
  }
  const thin = layout.filter(v => v.k === 'w' || v.k === 's');
  if (thin.length) {
    // Off the categorical palette, whose slots the board's own groups take
    // in turn: a thin rod in the page's ink stands apart from every series
    // colour, the cell model's amber included.
    const color = vizToken('--ink', '#f0f0f0');
    const row = {label: 'Vias: wire model', color, section: 'board',
                 count: thin.length, note: WIRE_NOTE,
                 objects: thin.flatMap(v => shapes(v, color, false))};
    const at = host ? entries.indexOf(host) + 1 : entries.length;
    entries.splice(at, 0, row);
  }
  const flagged = vias.filter(v => v.f);
  if (flagged.length) {
    const warn = vizToken('--warning', '#fab219');
    entries.push({
      label: 'Vias flagged (VIA-010..013)', color: warn, section: 'sim',
      count: flagged.length,
      note: 'Vias the lattice checks flagged: shorted to copper of another ' +
            'net (VIA-010), a landing lost (VIA-011), merged with a via of ' +
            'another net (VIA-012), or touching a port\'s gap (VIA-013). The ' +
            'log says which, with positions.',
      objects: flagged.flatMap(v => shapes(v, warn, true))});
  }
}
(window.FDTD_OVERLAYS ||= []).push(vizGridVias);
