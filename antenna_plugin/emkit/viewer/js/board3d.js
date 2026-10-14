function vizScene3d(THREE, OrbitControls, view, axisLen = 1.4) {
  const renderer = new THREE.WebGLRenderer({antialias: true});
  renderer.setPixelRatio(devicePixelRatio);
  view.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(vizToken('--bg', '#0d0d0c'));
  const camera = new THREE.PerspectiveCamera(50, 1, 0.01, 100);
  camera.position.set(2.0, 1.4, 2.0);
  const controls = new OrbitControls(camera, renderer.domElement);
  // KiCad-style: left-drag orbits, middle (wheel) drag pans, wheel scroll zooms.
  controls.screenSpacePanning = true;
  controls.mouseButtons.MIDDLE = THREE.MOUSE.PAN;
  scene.add(new THREE.AmbientLight(0xffffff, 0.55));
  const dl = new THREE.DirectionalLight(0xffffff, 1.1);
  dl.position.set(2, 3, 1);
  scene.add(dl);

  // Physics coordinates are right-handed with z up; rotate the group so the
  // physics z-axis points up on screen (three.js y).
  const group = new THREE.Group();
  group.rotation.x = -Math.PI / 2;
  scene.add(group);

  // Coordinate axes (physics frame), in the theme's axis triad -- the same
  // three tokens the legend under the view wears, so the line and its letter
  // cannot end up different reds.
  for (const [x, y, z, tok, fb] of [[axisLen, 0, 0, '--ax-x', '#e66767'],
                                    [0, axisLen, 0, '--ax-y', '#199e70'],
                                    [0, 0, axisLen, '--ax-z', '#3987e5']]) {
    const g = new THREE.BufferGeometry().setFromPoints(
        [new THREE.Vector3(0, 0, 0), new THREE.Vector3(x, y, z)]);
    group.add(new THREE.Line(g, new THREE.LineBasicMaterial(
        {color: new THREE.Color(vizToken(tok, fb))})));
  }

  const resize = () => {
    const w = view.clientWidth, h = view.clientHeight;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  // Watch the element, not the window: the viewport also changes width when
  // the reading column beside it is dragged, which fires no window resize.
  new ResizeObserver(resize).observe(view);
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
  return {scene, camera, renderer, controls, group};
}

// A green board's colours: the solder-masked substrate and the gold of its
// finished copper. Shared by the report's board and the wave page's.
const VIZ_PCB = {substrate: 0x1f6f3a, metal: 0xc9a33e};

// The board with another excitation's |Js| on it: `cur` is a dump's
// boardCur, one magnitude per cell and layer, laid on `board`'s own cells
// (each cell is x0,y0,x1,y1,|Js|). No `cur` is the board as it is.
function vizBoardCurrents(board, cur) {
  if (!board || !cur) return board;
  return Object.assign({}, board, {
    layers: board.layers.map((l, i) => Object.assign({}, l, {
      cur: l.cur.map((v, k) => k % 5 === 4 ? cur[i][(k - 4) / 5] : v)}))});
}

// The inside of an outline, as rectangles [u0, v0, u1, v1, ...]: even-odd
// across its constant-u segments, band by band between their ends, a band the
// same as the one below extending it. Exact on a cell mask's boundary, which
// is all a dump draws; open runs (a foil cut edge-on) have no inside.
// ponytail: O(bands x segments); sweep with an active list if a board stalls.
function vizFillRects(seg) {
  const vert = [], cuts = new Set();
  for (let k = 0; k < seg.length; k += 4) {
    if (seg[k] !== seg[k + 2] || seg[k + 1] === seg[k + 3]) continue;
    const a = Math.min(seg[k + 1], seg[k + 3]), b = Math.max(seg[k + 1], seg[k + 3]);
    vert.push([seg[k], a, b]);
    cuts.add(a);
    cuts.add(b);
  }
  const vs = [...cuts].sort((a, b) => a - b), out = [];
  let open = [], from = 0;
  const close = to => {
    for (let i = 0; i + 1 < open.length; i += 2) out.push(open[i], from, open[i + 1], to);
  };
  for (let j = 0; j + 1 < vs.length; j++) {
    const us = vert.filter(s => s[1] <= vs[j] && s[2] >= vs[j + 1])
                   .map(s => s[0]).sort((a, b) => a - b);
    if (us.length === open.length && us.every((u, i) => u === open[i])) continue;
    close(vs[j]);
    open = us;
    from = vs[j];
  }
  close(vs[vs.length - 1]);
  return out;
}

// A cell mask's outline `seg` (as vizFillRects takes it) as a prism's
// triangles [x, y, z, ...]: the inside as faces at each height in `ends`, and
// with two heights the walls along the outline between them. `place(u, v, h)`
// is a point of the prism.
function vizPrismTris(seg, ends, place) {
  const tris = [];
  const quad = (a, b, c, d) => tris.push(...a, ...b, ...c, ...a, ...c, ...d);
  const rects = vizFillRects(seg);
  for (const h of ends)
    for (let k = 0; k < rects.length; k += 4) {
      const [u0, v0, u1, v1] = rects.slice(k, k + 4);
      quad(place(u0, v0, h), place(u1, v0, h), place(u1, v1, h), place(u0, v1, h));
    }
  if (ends.length > 1)
    for (let k = 0; k < seg.length; k += 4) {
      const [u0, v0, u1, v1] = seg.slice(k, k + 4);
      quad(place(u0, v0, ends[0]), place(u1, v1, ends[0]),
           place(u1, v1, ends[1]), place(u0, v0, ends[1]));
    }
  return tris;
}

function vizBoard3d(THREE, group, b, s, dbRange) {
  const bw = (b.x1 - b.x0) * s, bh = (b.y1 - b.y0) * s;
  const th = Math.max((b.z1 - b.z0) * s, 1e-4);
  const mat = new THREE.MeshPhongMaterial({color: VIZ_PCB.substrate,
      transparent: true, opacity: 0.5, side: THREE.DoubleSide, shininess: 12});
  let sub;
  if (b.sub && b.sub.length) {
    // The substrate as simulated: its cells' outline, holes and cutouts
    // included, extruded over the laminate. Already in the |Js| cells'
    // (rotated) frame, so it is not turned.
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(
        vizPrismTris(b.sub, [b.z0 * s, b.z0 * s + th],
                     (u, v, h) => [u * s, v * s, h])), 3));
    g.computeVertexNormals();
    sub = new THREE.Mesh(g, mat);
  } else {
    // A dump from before the outline: the native (unrotated) rectangle, spun
    // about its own centre (the board z-axis) by the whole-board rotation so
    // it overlays the rotated copper.
    sub = new THREE.Mesh(new THREE.BoxGeometry(bw, bh, th), mat);
    sub.position.set(0.5 * (b.x0 + b.x1) * s, 0.5 * (b.y0 + b.y1) * s,
                     0.5 * (b.z0 + b.z1) * s);
    sub.rotation.z = (b.rot || 0) * Math.PI / 180;
  }
  group.add(sub);
  // Substrate visibility toggle (synced on load: a browser may restore an
  // unchecked box across reloads while the mesh defaults to visible).
  const subToggleEl = document.getElementById('subToggle');
  if (subToggleEl) {
    const applySubVis = () => { sub.visible = subToggleEl.checked; };
    subToggleEl.onchange = applySubVis;
    applySubVis();
  }
  const off = 0.002 * Math.max(bw, bh) + 1e-4;  // lift off the slab faces
  // Per-layer |Js| pattern handles (null where a layer has no cells); each
  // layer is represented by its surface-current pattern, toggled below.
  const heatMeshes = b.layers.map(() => null);
  const layerEnabled = b.layers.map(() => true);

  // |Js| heatmap: opaque per-cell colors floating just off each layer
  // (away from the board center, so outer layers stay visible from
  // outside). Magnitudes arrive normalized to the all-layer peak; the
  // color maps their dB value over the same dB range as the pattern.
  const zMid = 0.5 * (b.z0 + b.z1);
  b.layers.forEach((layer, li) => {
    const cur = layer.cur || [], n = cur.length / 5;
    if (n === 0) return;
    const mesh = new THREE.InstancedMesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({side: THREE.DoubleSide}), n);
    const m = new THREE.Matrix4(), p = new THREE.Vector3();
    const q = new THREE.Quaternion(), sc = new THREE.Vector3();
    const col = new THREE.Color();
    const zc = layer.z * s + (layer.z >= zMid ? 2 : -2) * off;
    for (let i = 0; i < n; i++) {
      const x0 = cur[5*i], y0 = cur[5*i+1], x1 = cur[5*i+2], y1 = cur[5*i+3];
      p.set(0.5*(x0+x1)*s, 0.5*(y0+y1)*s, zc);
      sc.set(Math.max((x1-x0)*s, 1e-4), Math.max((y1-y0)*s, 1e-4), 1);
      m.compose(p, q, sc);
      mesh.setMatrixAt(i, m);
      const db = 20 * Math.log10(Math.max(cur[5*i+4], 1e-6));
      const t = Math.min(1, Math.max(0, 1 + db / dbRange));
      col.setHSL(0.7 * (1 - t), 1.0, 0.5);
      mesh.setColorAt(i, col);
    }
    heatMeshes[li] = mesh;
    group.add(mesh);
  });
  const hasHeat = heatMeshes.some(o => o);

  // Enabled layer -> its |Js| pattern is shown.
  const applyLayerVis = () => {
    b.layers.forEach((layer, li) => {
      if (heatMeshes[li]) heatMeshes[li].visible = layerEnabled[li];
    });
  };

  // Per-layer on/off checkboxes, labeled by copper-layer name.
  const togglesEl = document.getElementById('layerToggles');
  if (togglesEl) {
    document.getElementById('layersec').style.display = '';
    b.layers.forEach((layer, li) => {
      if (!heatMeshes[li]) return;
      const lab = document.createElement('label');
      lab.className = 'togglerow';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = true;
      cb.onchange = () => { layerEnabled[li] = cb.checked; applyLayerVis(); };
      const txt = document.createElement('span');
      txt.textContent = layer.name || ('Layer ' + (li + 1));
      lab.append(cb, txt);
      togglesEl.appendChild(lab);
    });
  }

  if (hasHeat && document.getElementById('jcbar')) {
    // Sheet current colorbar (same dB range as the heat colors)
    document.getElementById('jcbar').style.display = '';
    document.getElementById('jcbar').style.background =
        vizRampCss(t => `hsl(${252 * t},100%,50%)`);
    document.getElementById('jcbarmax').style.display = '';
    document.getElementById('jcbarmax').textContent = 'peak';
    document.getElementById('jcbarmin').style.display = '';
    document.getElementById('jcbarmin').textContent = `-${dbRange}dB`;
    document.getElementById('jcbartitle').style.display = '';
  }
}

// A port's arrow: cylinder stem + cone head, centred on `at`, pointing along
// grid axis `axis` (0/1/2) with `sign`'s direction, `len` scene units long.
// Returns the two meshes (already added to `group`) so a legend can toggle
// them. Shared by the grid page's feed and the scattering page's ports.
function vizPortArrow(THREE, group, at, axis, sign, color,
                      {len = 0.25, opacity = 0.65} = {}) {
  const sgn = sign < 0 ? -1 : 1;
  const dir = new THREE.Vector3(axis === 0 ? sgn : 0, axis === 1 ? sgn : 0,
                                axis === 2 ? sgn : 0);
  const mat = new THREE.MeshPhongMaterial({
      color: new THREE.Color(color), transparent: opacity < 1, opacity,
      depthWrite: opacity >= 1, shininess: 40});
  const q = new THREE.Quaternion().setFromUnitVectors(
      new THREE.Vector3(0, 1, 0), dir);
  const k = len / 0.25, hh = 0.09 * k, hr = 0.038 * k, sr = 0.015 * k;
  // Stem centre is offset back by hh/2 so the tip of the cone lands at len/2.
  const stem = new THREE.Mesh(
      new THREE.CylinderGeometry(sr, sr, len - hh, 12), mat);
  stem.position.copy(at).addScaledVector(dir, -hh / 2);
  const head = new THREE.Mesh(new THREE.ConeGeometry(hr, hh, 12), mat);
  head.position.copy(at).addScaledVector(dir, len / 2 - hh / 2);
  for (const m of [stem, head]) { m.quaternion.copy(q); group.add(m); }
  return [stem, head];
}
