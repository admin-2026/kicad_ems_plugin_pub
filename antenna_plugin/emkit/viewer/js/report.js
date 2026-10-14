// Panels the page reveals only when the run carries what they show. A render
// starts by putting every one of them back out of sight, so a run without a
// polarization ellipse or a copper stack can never inherit the previous one's.
const OPTIONAL = ['icbar', 'icbarmax', 'icbarmin', 'icbartitle',
                  'jcbar', 'jcbarmax', 'jcbarmin', 'jcbartitle',
                  'polsec', 'isec', 'layersec', 'patColorRow', 'verdicts',
                  'viewswitch', 'arraysec', 'beamsec', 'scansec', 'asphsec',
                  'mimosec', 'beammatch'];
// The directivity scale. Unlike the panels above it belongs to every report,
// so it is not optional -- but it reads in dBi off one particular pattern, and
// a run with no pattern must not be left wearing the last one's numbers.
const PATTERN_BAR = ['colorbar', 'cbmax', 'cbmin', 'cbtitle'];

// The co-pol reference axis (a unit vector in the board frame) in words: its
// bearing in the xy plane, folded to (-90, 90] because a linear axis is a line
// and not a direction, plus how far it tips out of that plane.
function vizPolAxis(a) {
  if (!a) return '?';
  const deg = 180 / Math.PI;
  const elev = Math.abs(Math.asin(Math.max(-1, Math.min(1, a[2]))) * deg);
  if (elev > 85) return 'along z';
  const bearing = ((Math.atan2(a[1], a[0]) * deg + 90) % 180 + 180) % 180 - 90;
  return `${bearing.toFixed(0)}° from +x` +
         (elev > 5 ? `, ${elev.toFixed(0)}° out of plane` : '');
}

// The reports a multi-port dump carries (docs/proposal-antenna-arrays.md):
// each port's embedded pattern, then each beam, in the dump's order. Each is
// the single-port shape, so drawing one is drawing the page from it.
function vizArrayViews(R) {
  const v = [];
  for (const p of R.ports || [])
    v.push({label: `Port ${p.port}`, data: p.data, port: p.port});
  for (const b of (R.beams && R.beams.list) || [])
    v.push({label: `Beam: ${b.name}`, data: b.data, beam: b});
  return v;
}

// Which of them the page draws: an index into vizArrayViews, kept across
// renders of one dump and reset when another is loaded.
let VIEW = 0, VIEW_OF = null;

// The sections of one report: what an entry's view takes from the entry
// alone. A section the entry lacks is absent from its view, never the top
// level's -- a beam has no impedance, and port 1's is not its.
const REPORT_KEYS = ['pattern', 'metrics', 'impedance', 'current'];

// The dump as the page draws it: the selected entry's report in place of
// the top-level one, with the board, the run status and the array-wide series
// the entry does not carry kept from the top. An entry carries its |Js| alone
// (geometry.boardCur, one magnitude per cell and layer), drawn on the top
// level's board cells.
function vizSelectedView(R) {
  const views = vizArrayViews(R);
  if (!views.length || VIEW === 0) return R;
  const e = views[Math.min(VIEW, views.length - 1)].data;
  const board = vizBoardCurrents(R.geometry ? R.geometry.board : null,
                                 e.geometry && e.geometry.boardCur);
  const geometry = Object.assign({}, e.geometry || {}, {board});
  const v = Object.assign({}, R);
  for (const k of REPORT_KEYS) delete v[k];
  return Object.assign(v, e, {geometry, run: R.run});
}

// The scene, built on the first render and kept: a page browsing a set of runs
// redraws into `content` alone, so the viewpoint the reader set carries from
// one run to the next instead of snapping back with every step.
let SCENE = null, CONTENT = null;

function vizReportPage() {
const {THREE, OrbitControls} = window;

if (!SCENE) {
  SCENE = vizScene3d(THREE, OrbitControls, document.getElementById('view3d'));
  CONTENT = new THREE.Group();
  SCENE.group.add(CONTENT);
}
const group = CONTENT;
vizClearGroup(CONTENT);
vizRenderReset();
for (const id of OPTIONAL) document.getElementById(id).style.display = 'none';
for (const id of PATTERN_BAR) document.getElementById(id).style.display = '';
document.getElementById('layerToggles').innerHTML = '';
document.getElementById('runline').innerHTML = '';

const ROOT = window.FDTD.s;
if (ROOT !== VIEW_OF) { VIEW = 0; VIEW_OF = ROOT; }
const S = vizSelectedView(ROOT);
// Without a pattern there is no report to draw -- a run of a set that failed,
// or one stopped before its first far-field transform.
if (!S.pattern) {
  const meta = window.FDTD.meta;
  for (const id of PATTERN_BAR) document.getElementById(id).style.display = 'none';
  return vizRenderEmpty(
      'This run has no results' +
      (meta && meta.error ? `:<br>${vizEsc(meta.error)}`
                          : ' (it may have stopped before solving).'));
}
const DATA = {
  pattern: S.pattern,
  // No stand-in for a missing reference impedance: a dump with no geometry
  // section recorded none, and undefined is what says so. A number here would
  // be a reference nobody measured against (see vizSmith, which refuses one).
  zref: S.geometry ? S.geometry.zref : undefined,
  wires: S.geometry && S.geometry.wires ? S.geometry.wires : [],
  board: S.geometry ? S.geometry.board : null,
  wireCurrent: S.current || null,
  metrics: S.metrics || {},
  impedance: S.impedance || {f: [], R: [], X: [], S11: [], VSWR: []},
  run: S.run || null,
};
const DB_RANGE = 30;

// ---------- 3D view (everything this run draws goes into `group`) ----------
// Radiation pattern surface.
const {nTheta, nPhi, dbi, dMax} = DATA.pattern;
const dMin = dMax - DB_RANGE;
// Polarization sense colormap: diverging red (RHCP) - gray (linear) -
// blue (LHCP), saturating at +-POL_RANGE dB circular ratio.
const POL_RANGE = 20;
const POL_RH = new THREE.Color('#e66767');
const POL_MID = new THREE.Color('#9a9a94');
const POL_LH = new THREE.Color('#3987e5');
const polColor = (circDb, out) => {
  const t = Math.min(1, Math.max(-1, circDb / POL_RANGE));
  return out.copy(POL_MID).lerp(t > 0 ? POL_RH : POL_LH, Math.abs(t));
};
const pos = [], col = [], colPol = [], idx = [];
const c = new THREE.Color();
const circ = DATA.pattern.circ;
for (let i = 0; i < nTheta; i++) {
  const th = Math.PI * i / (nTheta - 1);
  for (let j = 0; j < nPhi; j++) {
    const ph = 2 * Math.PI * j / nPhi;
    const t = Math.min(1, Math.max(0, (dbi[i * nPhi + j] - dMin) / DB_RANGE));
    const r = 0.03 + 0.97 * t;
    pos.push(r * Math.sin(th) * Math.cos(ph),
             r * Math.sin(th) * Math.sin(ph),
             r * Math.cos(th));
    c.setHSL(0.7 * (1 - t), 1.0, 0.5);
    col.push(c.r, c.g, c.b);
    if (circ) {
      polColor(circ[i * nPhi + j], c);
      colPol.push(c.r, c.g, c.b);
    }
  }
}
for (let i = 0; i < nTheta - 1; i++) {
  for (let j = 0; j < nPhi; j++) {
    const j2 = (j + 1) % nPhi;
    const a = i * nPhi + j, b = (i + 1) * nPhi + j;
    const d = i * nPhi + j2, e = (i + 1) * nPhi + j2;
    idx.push(a, b, d, d, b, e);
  }
}
const geo = new THREE.BufferGeometry();
geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
const colDirAttr = new THREE.Float32BufferAttribute(col, 3);
const colPolAttr = circ ? new THREE.Float32BufferAttribute(colPol, 3) : null;
geo.setAttribute('color', colDirAttr);
geo.setIndex(idx);
geo.computeVertexNormals();
const patternMesh = new THREE.Mesh(geo, new THREE.MeshPhongMaterial({
  vertexColors: true, side: THREE.DoubleSide,
  transparent: true, opacity: 0.92, shininess: 30
}));
group.add(patternMesh);

// Pattern visibility toggle. Sync to the checkbox on load too, since a
// browser may restore an unchecked box across reloads while the mesh
// defaults to visible.
const patToggleEl = document.getElementById('patToggle');
const applyPatternVis = () => {
  patternMesh.visible = patToggleEl.checked;
  const vis = patToggleEl.checked ? '' : 'hidden';
  for (const id of ['colorbar','cbmax','cbmin','cbtitle'])
    document.getElementById(id).style.visibility = vis;
};
patToggleEl.onchange = applyPatternVis;
applyPatternVis();

// Antenna geometry, scaled so its largest extent reaches 0.7 scene units.
let ext = 0;
for (const w of DATA.wires) {
  for (const v of [w.x0, w.y0, w.z0, w.x1, w.y1, w.z1])
    ext = Math.max(ext, Math.abs(v));
}
if (DATA.board) {
  for (const v of [DATA.board.x0, DATA.board.y0, DATA.board.x1,
                   DATA.board.y1, DATA.board.z0, DATA.board.z1])
    ext = Math.max(ext, Math.abs(v));
}
const s = ext > 0 ? 0.7 / ext : 1;
const wireMat = new THREE.MeshPhongMaterial({color: 0xdddddd, shininess: 80});
for (const w of DATA.wires) {
  const p0 = new THREE.Vector3(w.x0 * s, w.y0 * s, w.z0 * s);
  const p1 = new THREE.Vector3(w.x1 * s, w.y1 * s, w.z1 * s);
  const dir = p1.clone().sub(p0);
  const rad = Math.max(w.r * s, 0.01);
  const cyl = new THREE.Mesh(
      new THREE.CylinderGeometry(rad, rad, dir.length(), 16), wireMat);
  cyl.position.copy(p0).add(p1).multiplyScalar(0.5);
  cyl.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0),
                                    dir.normalize());
  group.add(cyl);
}

// Wire current overlay: one fatter cylinder per sampled segment, colored
// by normalized |I| with the pattern's hue ramp.
if (DATA.wireCurrent) {
  const wc = DATA.wireCurrent;
  let rad = 0.01;
  for (const w of DATA.wires) rad = Math.max(rad, w.r * s);
  rad *= 1.6;
  for (let q = 0; q < wc.mag.length; q++) {
    const mat = new THREE.MeshPhongMaterial({shininess: 30});
    mat.color.setHSL(0.7 * (1 - wc.mag[q]), 1.0, 0.5);
    const p0 = new THREE.Vector3(wc.segs[6*q] * s, wc.segs[6*q+1] * s,
                                 wc.segs[6*q+2] * s);
    const p1 = new THREE.Vector3(wc.segs[6*q+3] * s, wc.segs[6*q+4] * s,
                                 wc.segs[6*q+5] * s);
    const dir = p1.clone().sub(p0);
    const cyl = new THREE.Mesh(
        new THREE.CylinderGeometry(rad, rad, dir.length(), 12), mat);
    cyl.position.copy(p0).add(p1).multiplyScalar(0.5);
    cyl.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0),
                                      dir.normalize());
    group.add(cyl);
  }
  // Wire current colorbar
  const stops = [];
  for (let k = 0; k <= 10; k++) {
    const t = 1 - k / 10;  // 1 = peak, 0 = zero
    stops.push(`hsl(${252 * (1 - t)},100%,50%) ${k * 10}%`);
  }
  document.getElementById('icbar').style.display = '';
  document.getElementById('icbar').style.background =
      `linear-gradient(${stops.join(',')})`;
  document.getElementById('icbarmax').style.display = '';
  document.getElementById('icbarmax').textContent = '100%';
  document.getElementById('icbarmin').style.display = '';
  document.getElementById('icbarmin').textContent = '0%';
  document.getElementById('icbartitle').style.display = '';
}

// PCB board (orientation aid): a translucent FR-4 substrate slab with each
// copper layer represented by its |Js| surface-current pattern at its true
// height, at the same scale as the antenna model. The stack is thin relative
// to the board, so the layers render nearly coincident (true to scale).
// Slab, heatmaps, layer/substrate toggles and the |Js| colorbar come from
// the shared vizBoard3d.
if (DATA.board) vizBoard3d(THREE, group, DATA.board, s, DB_RANGE);

// Colorbar: HSL ramp for directivity, the diverging sense map for
// polarization; swapped together with the surface colors.
function setPatternColor(mode) {
  const cb = document.getElementById('colorbar');
  if (mode === 'pol' && colPolAttr) {
    geo.setAttribute('color', colPolAttr);
    cb.style.background =
        `linear-gradient(${POL_RH.getStyle()},${POL_MID.getStyle()},` +
        `${POL_LH.getStyle()})`;
    document.getElementById('cbmax').textContent = 'RHCP';
    document.getElementById('cbmin').textContent = 'LHCP';
    document.getElementById('cbtitle').textContent =
        'Polarization sense (gray = linear)';
  } else {
    geo.setAttribute('color', colDirAttr);
    cb.style.background = vizRampCss(t => `hsl(${252 * t},100%,50%)`);
    document.getElementById('cbmax').textContent = dMax == null ? 'n/a' : dMax.toFixed(1) + ' dBi';
    document.getElementById('cbmin').textContent =
        dMax == null ? 'n/a' : (dMax - DB_RANGE).toFixed(1) + ' dBi';
    document.getElementById('cbtitle').textContent = 'Directivity';
  }
}
setPatternColor('dir');
if (colPolAttr) {
  document.getElementById('patColorRow').style.display = 'flex';
  for (const r of document.querySelectorAll('input[name="patColor"]'))
    r.onchange = () => setPatternColor(r.value);
}

// ---------- 2D plots (vizPlot from the shared library) ----------
// The impedance, return-loss and VSWR panels are three views of the same
// sweep, so they share one cursor (opts.link): hovering any of them reads
// all three out at that frequency at once.
const imp = DATA.impedance;
// A report without an impedance sweep (an array beam's) has none of these.
document.getElementById('portmatch').style.display = imp.f.length ? '' : 'none';
if (imp.f.length) {
  // Z(f) and the same sweep as a locus (vizPortMatch, js/smith.js): the
  // Smith read-outs are the plotted numbers rather than a second derivation.
  vizPortMatch(imp, {zplot: 'zplot', smith: 'smith', readout: 'smithout'},
               {zref: DATA.zref, markF: DATA.pattern.freqGHz});
  // What the reflection was measured against, spelled for a label. The two
  // non-numeric cases are the same two vizSmith refuses to draw for, and the
  // curve is still plotted in both -- the solver computed it (against an
  // infinite reference it is 0 dB everywhere, which is the honest answer), so
  // what this has to get right is not claiming a reference that is not there.
  const zrefLabel = DATA.zref > 0 ? `${DATA.zref} Ω`
                  : DATA.zref === null ? 'an ideal source'
                                       : 'an unrecorded reference';
  vizPlot('splot', imp.f,
          [{ys: imp.S11, color: VIZ_SERIES[0],
            label: `|S11| vs ${zrefLabel} [dB]`}],
          {xlabel: 'f [GHz]', link: 'f'});
  if (imp.VSWR && imp.VSWR.length)
    vizPlot('vswr', imp.f,
            [{ys: imp.VSWR, color: VIZ_SERIES[0], label: 'VSWR'}],
            {xlabel: 'f [GHz]', link: 'f'});
}

// Antenna metrics
{
  const m = DATA.metrics;
  // One gain, the one everyone quotes: IEEE gain, D * eta_rad, per unit
  // power accepted at the port. Realized gain (the same figure per unit
  // *offered* power) is deliberately not shown beside it -- two numbers
  // both called gain, 0.15 dB apart, cost more in confusion than the second
  // one is worth. It is one line of arithmetic off the budget below:
  // realized = gain + 10 log10(1 - reflected).
  // Every figure is a row: name on the left, value ranged right in the mono
  // face, so the column reads as a table of one measurement per line rather
  // than a paragraph of bolded labels.
  let html = vizKv('Gain', `${m.gain.toFixed(2)} dBi`) +
             vizKv('Beam peak', `&theta;=${m.maxAngle.toFixed(2)}&deg;, ` +
                                `&phi;=${(m.maxPhi || 0).toFixed(2)}&deg;`) +
             vizKv('F/B ratio', `${m.fbRatio.toFixed(1)} dB`);
  // The main lobe on the cut through the peak (the one cut carrying it).
  const lobe = (m.cuts || []).find(c => 'hpbw' in c);
  if (lobe) {
    html += vizKv('Beamwidth (-3 dB)', lobe.hpbw === null ? 'none'
                  : `${lobe.hpbw.toFixed(1)}&deg; in &phi;=${lobe.phi.toFixed(1)}&deg;`) +
            vizKv('Sidelobe level', lobe.sll === null ? 'none'
                  : `${lobe.sll.toFixed(1)} dB`);
  }
  if (m.pol) {
    const p = m.pol;
    const sense = p.arDb > 20 ? 'Linear'
        : p.arDb < 3
        ? (p.circDb > 0 ? 'RHCP' : 'LHCP')
        : `${p.circDb > 0 ? 'Right' : 'Left'}-hand elliptical`;
    html += vizKv('Polarization', `${sense}, axis ${vizPolAxis(p.axis)} at ` +
                  `(&theta;=${p.theta.toFixed(0)}&deg;, &phi;=${p.phi.toFixed(0)}&deg;)`) +
            vizKv('Axial ratio',
                  `${p.arDb >= 60 ? '&ge;60' : p.arDb.toFixed(1)} dB`) +
            vizKv('Cross-pol',
                  `${p.xpolDb >= 60 ? '&ge;60' : p.xpolDb.toFixed(1)} dB ` +
                  'below co-pol at the peak');
  }
  if (m.bwSpan) {
    html += vizKv('Bandwidth (-10 dB)',
                  `${(m.bwF2 - m.bwF1).toFixed(0)} MHz ` +
                  `(${m.bwSpan.toFixed(1)}% @ ${m.bwFc.toFixed(0)} MHz)`);
  }
  // Figures of merit contributed by other modules (HtmlReport::addMetric).
  // An entry naming a section joins that section's block, under one heading
  // and in the order added; an entry without one stays a plain row. Each
  // carries its own label and preformatted text, so nothing here knows what
  // any of them mean -- no section is named or seeded here.
  const sections = new Map();
  for (const x of m.extra || []) {
    if (!x.section) { html += vizKv(x.label, x.text); continue; }
    if (!sections.has(x.section)) sections.set(x.section, []);
    sections.get(x.section).push(x);
  }
  // Optional visual panels this build carries (viz::reportPanelJs, spliced
  // above this script and registered on window.vizPanels). A panel that
  // names a section *owns* it: it draws those rows itself, so they drop out
  // of the text list below -- which is how a module can replace its rows
  // with a chart without the page knowing one exists.
  const panels = window.vizPanels || [];
  const claimed = new Set(panels.map(p => p.section).filter(Boolean));
  for (const [name, rows] of sections) {
    if (claimed.has(name) || !rows.length) continue;
    html += `<div class="kv-sec">${name}</div>`;
    for (const r of rows) html += vizKv(r.label, r.text);
  }
  const metricsEl = document.getElementById('metrics');
  metricsEl.innerHTML = html;
  // Each panel builds its own DOM around the metrics block it sits with; it
  // gets its own section's rows ready-grouped, so it never walks the dump.
  for (const p of panels)
    p.render({data: DATA, metrics: m, anchor: metricsEl,
              rows: sections.get(p.section) || []});
}

// Pattern cuts, side by side, one polar plot each, in the dump's order. A
// cut names its own sampling (from + i * step degrees): signed theta on a
// vertical cut, drawn with the zenith up and a negative theta (the far half
// of the plane) on the left; phi on the horizon cut, drawn from +x
// counterclockwise.
const cuts = (DATA.metrics.cuts || []).filter(c => c.dbi && c.dbi.length);
if (cuts.length) {
  const cv = document.getElementById('planes');
  const dpr = devicePixelRatio, W = cv.clientWidth * dpr, H = cv.clientHeight * dpr;
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d');

  // `cross` (optional) is the cross-pol cut, dashed, on the same scale.
  const cw = W / cuts.length, ch = H;
  const drawPolar = (xOff, angles, vals, title, cross, vertical) => {
    const cx = xOff + cw / 2, cy = ch / 2;
    const maxVal = Math.max(...vals);
    const scale = Math.min(cw, ch - 40 * dpr) / 2 * 0.85;

    // Polar grid: concentric circles and radial lines
    ctx.strokeStyle = VIZ_GRID; ctx.lineWidth = dpr;
    for (let r = 1; r <= 3; r++) {
      ctx.beginPath();
      ctx.arc(cx, cy, scale * r / 3, 0, 2 * Math.PI);
      ctx.stroke();
    }
    for (let a = 0; a < 360; a += 30) {
      const rad = a * Math.PI / 180;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + scale * Math.cos(rad), cy - scale * Math.sin(rad));
      ctx.stroke();
    }

    // A directivity curve over a 30 dB range below maxVal; the pen lifts
    // where the curve drops off scale.
    const drawCurve = ys => {
      ctx.beginPath();
      let pen = false;
      for (let i = 0; i < angles.length; i++) {
        const a = angles[i] * Math.PI / 180;
        const r = scale * (ys[i] - (maxVal - 30)) / 30;
        if (r < 0) { pen = false; continue; }
        const x = cx + r * (vertical ? Math.sin(a) : Math.cos(a));
        const y = cy - r * (vertical ? Math.cos(a) : Math.sin(a));
        if (pen) ctx.lineTo(x, y); else ctx.moveTo(x, y);
        pen = true;
      }
      ctx.stroke();
    };
    ctx.strokeStyle = VIZ_SERIES[0]; ctx.lineWidth = 2 * dpr;
    drawCurve(vals);
    if (cross && cross.length === angles.length) {
      ctx.strokeStyle = VIZ_SERIES[1]; ctx.lineWidth = 1.5 * dpr;
      ctx.setLineDash([4 * dpr, 4 * dpr]);
      drawCurve(cross);
      ctx.setLineDash([]);
    }

    // Title
    ctx.fillStyle = VIZ_INK2; ctx.font = `${10.5 * dpr}px ${VIZ_MONO}`;
    ctx.textAlign = 'center';
    ctx.fillText(title, xOff + cw / 2, 14 * dpr);
  };

  const pol = DATA.metrics.pol;
  cuts.forEach((c, n) => {
    const vertical = c.kind === 'vertical';
    const angles = c.dbi.map((_, i) => c.from + i * c.step);
    const title = vertical ? `${c.name} (φ=${c.phi.toFixed(1)}°)`
                           : `${c.name} (θ=90°)`;
    drawPolar(n * cw, angles, c.dbi, title, c.x, vertical);
  });
  if (pol) {
    ctx.fillStyle = VIZ_INK3; ctx.font = `${10 * dpr}px ${VIZ_MONO}`;
    ctx.textAlign = 'center';
    ctx.fillText('solid: total · dashed: cross-pol, against the co-pol axis '
                 + vizPolAxis(pol.axis), W / 2, H - 6 * dpr);
  }
}

// Polarization ellipse at the beam peak: axes are the co-pol reference
// (right) and the cross-pol direction (up), major axis normalized; shape =
// axial ratio, arrow = rotation sense. The ellipse sits along the co axis
// by construction -- that axis IS the peak's major axis (see
// PolarizationReport) -- so what the drawing shows is how far off linear
// the peak field is.
if (DATA.metrics.pol) {
  document.getElementById('polsec').style.display = '';
  const p = DATA.metrics.pol;
  const cv = document.getElementById('polplot');
  const dpr = devicePixelRatio;
  const W = cv.clientWidth * dpr, H = cv.clientHeight * dpr;
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d');
  const cx = W / 2, cy = H / 2;
  const scale = Math.min(W, H) / 2 * 0.78;

  // Axes.
  ctx.strokeStyle = VIZ_GRID; ctx.lineWidth = dpr;
  ctx.beginPath();
  ctx.moveTo(cx - scale * 1.15, cy); ctx.lineTo(cx + scale * 1.15, cy);
  ctx.moveTo(cx, cy - scale * 1.15); ctx.lineTo(cx, cy + scale * 1.15);
  ctx.stroke();
  ctx.fillStyle = VIZ_INK3; ctx.font = `${11 * dpr}px ${VIZ_MONO}`;
  ctx.textAlign = 'left';
  ctx.fillText('co', cx + scale * 1.15 - 14 * dpr, cy + 14 * dpr);
  ctx.fillText('cross', cx + 6 * dpr, cy - scale * 1.15 + 10 * dpr);

  // Ellipse: semi-major 1, semi-minor 1/AR, rotated by the tilt.
  // ell(psi) traces counterclockwise (theta-hat toward phi-hat), the
  // right-hand sense; canvas y points down, hence cy - y.
  const b = Math.pow(10, -p.arDb / 20);
  const tau = p.tiltDeg * Math.PI / 180;
  const ell = psi => {
    const x = Math.cos(psi) * Math.cos(tau) - b * Math.sin(psi) * Math.sin(tau);
    const y = Math.cos(psi) * Math.sin(tau) + b * Math.sin(psi) * Math.cos(tau);
    return [cx + scale * x, cy - scale * y];
  };
  ctx.strokeStyle = VIZ_SERIES[0]; ctx.lineWidth = 2 * dpr;
  ctx.beginPath();
  for (let n = 0; n <= 180; n++) {
    const [x, y] = ell(n * Math.PI / 90);
    if (n === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();

  // Rotation-sense arrowheads (meaningless for a linear state).
  if (p.arDb < 20) {
    const dir = p.circDb > 0 ? 1 : -1;
    ctx.fillStyle = VIZ_SERIES[0];
    for (const psi0 of [0.35 * Math.PI, 1.35 * Math.PI]) {
      const [x0, y0] = ell(psi0);
      const [x1, y1] = ell(psi0 + dir * 0.02);
      const a = Math.atan2(y1 - y0, x1 - x0), s = 7 * dpr;
      ctx.beginPath();
      ctx.moveTo(x1 + s * Math.cos(a), y1 + s * Math.sin(a));
      ctx.lineTo(x1 + s * Math.cos(a + 2.6), y1 + s * Math.sin(a + 2.6));
      ctx.lineTo(x1 + s * Math.cos(a - 2.6), y1 + s * Math.sin(a - 2.6));
      ctx.fill();
    }
  }

  // Caption.
  ctx.fillStyle = VIZ_INK3; ctx.font = `${10 * dpr}px ${VIZ_MONO}`;
  ctx.textAlign = 'center';
  const sense = p.arDb > 20 ? 'linear'
              : (p.circDb > 0 ? 'right-hand' : 'left-hand') +
                (p.arDb < 3 ? ' circular' : ' elliptical');
  ctx.fillText(`${sense} · AR ${p.arDb >= 60 ? '≥60' : p.arDb.toFixed(1)} dB · ` +
               `axis ${vizPolAxis(p.axis)} · ` +
               `at (θ=${p.theta.toFixed(0)}°, φ=${p.phi.toFixed(0)}°)`,
               W / 2, H - 6 * dpr);
}

if (DATA.wireCurrent) {
  document.getElementById('isec').style.display = '';
  vizPlot('iplot', DATA.wireCurrent.pos,
          [{ys: DATA.wireCurrent.mag.map(v => 100 * v), color: VIZ_SERIES[0],
            label: '|I| [% of max]'}],
          {xlabel: 'position [mm]'});
}

// ---------- summary ----------
// The four numbers a reader opens the page for, as stat tiles (vizCard) --
// the one place on the page where the figures are the layout rather than
// sentences carrying them.
const cards = [vizCard(DATA.pattern.freqGHz.toFixed(2), 'GHz',
                       'Pattern frequency'),
               vizCard(dMax.toFixed(2), 'dBi', 'Peak directivity')];
// The dip the antenna was designed for -- the one nearest the pattern
// frequency, picked by the solver (metrics::designDip), not the deepest point
// of a sweep that reaches higher-order modes -- and said to be no more than a
// dip when it never reaches -10 dB: reading these two tiles as "it resonates
// here" is the mistake that label exists to prevent.
const dip = DATA.metrics && DATA.metrics.dip;
if (dip) {
  cards.push(vizCard(dip.db.toFixed(1), 'dB',
                     dip.matched ? 'Match' : 'Nearest dip — never matched'),
             vizCard(dip.fGHz.toFixed(3), 'GHz',
                     dip.matched ? 'Match at frequency'
                                 : 'Nearest dip at frequency'));
}
document.getElementById('summary').innerHTML = cards.join('');
// How much simulated time these results cover, and how far the ports had
// rung down when they were read (vizRunLine, shared with the filter report).
if (DATA.run)
  document.getElementById('runline').innerHTML = vizRunLine(DATA.run);

// ---------- several ports: the view list and what only an array has ----------
vizArrayPanels(ROOT);

// ---------- how it measured up ----------
// The verdicts come with the run, already scored (js/verdicts.js says why they
// are never worked out here): from the sidecar beside a single run's dump, or
// from the manifest entry of one run of a set. A set is the exception -- the
// switcher is already showing the selected run's verdicts beside its row, and
// the same table twice on one page would only make the reader check whether
// they agree.
if (!window.FDTD.scan) FDTDVerdicts.show(window.FDTD.meta);

// ---------- group labels ----------
// Each .grp label heads the run of panels between it and the next label, so
// it is only meaningful while something in that run is on screen: a wire
// report hides the copper layers, a PCB report the wire current, and either
// would leave an empty heading behind. Done here, after every panel above has
// settled its own visibility, and by walking the DOM rather than by naming
// sections -- a panel added later joins a group by position alone.
for (const g of document.querySelectorAll('#side .grp')) {
  let shown = false;
  for (let el = g.nextElementSibling; el && !el.classList.contains('grp');
       el = el.nextElementSibling)
    if (el.style.display !== 'none') shown = true;
  g.style.display = shown ? '' : 'none';
}

// Pattern size slider. Assigned, not added: a page stepping through a set of
// runs renders more than once, and a listener added each time would leave the
// previous run's mesh being scaled by this run's slider.
const patScaleEl = document.getElementById('patScale');
patScaleEl.oninput = function() {
  const v = parseFloat(this.value);
  patternMesh.scale.setScalar(v);
  document.getElementById('patScaleVal').textContent = v.toFixed(2) + '\xd7';
};
patternMesh.scale.setScalar(parseFloat(patScaleEl.value));
}

// A beam's match over the sweep (beams.list[i].sweep): its TARC and each
// driven port's active |Γ|, in dB, on the shared frequency cursor.
function vizBeamMatch(sw) {
  if (!sw || !sw.f.length) return;
  document.getElementById('beammatch').style.display = '';
  vizPlot('beamplot', sw.f,
          [{ys: sw.tarc, color: VIZ_SERIES[0], label: 'TARC [dB]'}].concat(
              sw.active.map((a, i) => ({
                ys: a.db, color: VIZ_SERIES[(i + 1) % VIZ_SERIES.length],
                dash: true, label: `Port ${a.port} active |Γ| [dB]`}))),
          {xlabel: 'f [GHz]', link: 'f'});
}

// The rail sections a multi-port dump adds: the list that picks the report
// drawn (VIEW), the selected beam's active reflections, the scan table, the S
// matrix between the ports and the MIMO table. Nothing on a one-port dump.
function vizArrayPanels(R) {
  const views = vizArrayViews(R);
  if (!views.length) return;
  const show = id => { document.getElementById(id).style.display = ''; };
  const db = x => x == null ? '—' : `${x.toFixed(1)} dB`;

  // The list: one row per report, the gain it reaches beside it.
  show('viewswitch');
  vizViewList(document.getElementById('viewlist'),
              views.map(v => ({label: v.label,
                               value: `${v.data.metrics.gain.toFixed(2)} dBi`})),
              VIEW, i => { VIEW = i; vizReportPage(); });

  show('arraysec');
  const sel = views[Math.min(VIEW, views.length - 1)];
  // The beam drawn: what each driven port sees with all of them on.
  if (sel.beam) {
    const b = sel.beam;
    show('beamsec');
    let html = vizKv('Ports', b.entries.join(', ')) +
               vizKv('TARC', `${(20 * Math.log10(Math.max(b.tarc, 1e-12))).toFixed(1)} dB`);
    if (b.steer)
      html += vizKv('Steered to', `&theta;=${b.steer[0]}&deg;, &phi;=${b.steer[1]}&deg;`);
    for (const a of b.active)
      html += vizKv(`Port ${a.port} active`, `${db(a.db)}, VSWR ` +
                    `${a.vswr == null ? '—' : a.vswr.toFixed(2)}`);
    document.getElementById('beamrows').innerHTML = html;
    vizBeamMatch(b.sweep);
  }
  // The scan the steered beams make together.
  const steered = ((R.beams && R.beams.list) || []).filter(b => b.steer);
  if (steered.length > 1) {
    show('scansec');
    document.getElementById('scantable').innerHTML = vizTable(
        ['target θ', 'peak θ, φ', 'gain', 'SLL', 'worst |Γ|'],
        steered.map(b => {
          const lobe = (b.data.metrics.cuts || []).find(c => 'hpbw' in c);
          const worst = Math.max(...b.active.map(a => a.db));
          return [`${b.steer[0]}°`,
                  `${b.peak[0].toFixed(1)}°, ${b.peak[1].toFixed(1)}°`,
                  `${b.data.metrics.gain.toFixed(2)} dBi`,
                  lobe && lobe.sll != null ? lobe.sll.toFixed(1) + ' dB' : '—',
                  `${worst.toFixed(1)} dB`];
        }));
  }
  // The S matrix between the ports (js/sparams.js, as the scattering page).
  if (R.sparams) {
    const n = (R.mimo && R.mimo.ecc) ? R.mimo.ecc.length
                                    : Math.max(...(R.ports || []).map(p => p.port));
    vizSParams(R.sparams, {nPorts: n, drive: R.sparams.drive || [1],
                           magId: 'asmag', phId: 'asph', phSecId: 'asphsec',
                           legId: 'asleg'});
  }
  // Port correlation: the ECC of every pair, and each port's total efficiency.
  if (R.mimo && R.mimo.ecc) {
    show('mimosec');
    const M = R.mimo;
    const ports = M.ecc.map((_, i) => i + 1);
    const t = vizTable(['', ...ports, 'η<sub>total</sub>'], ports.map(p => {
      const i = p - 1, eta = M.totalEff[i];
      return [p, ...ports.map((_, j) => {
        const v = M.ecc[i][j], w = M.eccS ? M.eccS[i][j] : null;
        return i === j || v == null ? ''
               : `${v.toFixed(3)}${w == null ? '' : ` (${w.toFixed(3)})`}`;
      }), eta == null || !isFinite(eta) ? '—' : (100 * eta).toFixed(1) + '%'];
    }), {rowHeads: true});
    document.getElementById('mimotable').innerHTML =
        t + `<div>at ${M.fGHz.toFixed(3)} GHz</div>`;
  }
}

FDTDViewer.boot({
  data: ['pcb_data.js', 'report.js'],
  meta: 'run_verdicts.js',
  main: vizReportPage,
});
