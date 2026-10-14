// The board drawn with the field, shared by the two scenes (js/wave/plane.js,
// js/wave/volume.js): each of the dump's overlays -- a foil's or a material's
// cells, traced as the boundary of their mask -- as an outline, a solid or a
// see-through fill, metal and substrate chosen apart, in a green board's
// colours (VIZ_PCB, js/board3d.js), filled by vizPrismTris there.

const WAVE_LOOKS = ['outline', 'solid', 'transparent'];
// The look each kind opens in: the copper solid, the substrate see-through.
const WAVE_LOOK_DEFAULT = {metal: 'solid', substrate: 'transparent'};
const WAVE_LOOK_OPACITY = 0.35;
// The camera layers a fill is also on, by look: the volume's depth passes
// draw one each -- the cloud stops at a solid fill, and is split at a
// see-through one, the part behind drawn before it and the part in front
// after it (js/wave/volume.js).
const WAVE_SOLID_LAYER = 1;
const WAVE_SEE_LAYER = 2;

// The overlays under `group`. `place(u, v, h)` is an overlay's point at one
// of its heights `heights(ov)`; two or more heights make a prism, faces at the
// ends and walls along the outline. `clip` cuts everything as it cuts the
// field. Returns {show(k, on), setLook(kind, look), anyLook(look)}, kind
// 'metal' | 'substrate', look one of WAVE_LOOKS; each kind starts at
// WAVE_LOOK_DEFAULT.
function vizWaveBoard(group, overlays, place, heights, clip = []) {
  const {THREE} = window;
  const white = new THREE.Color(0xffffff);
  const kindOf = ov => (ov.metal ? 'metal' : 'substrate');
  const parts = overlays.map(ov => {
    const colour = new THREE.Color(VIZ_PCB[kindOf(ov)]);
    const hs = heights(ov), ends = hs.length > 1 ? [hs[0], hs[hs.length - 1]] : hs;
    const lines = [];
    for (const h of hs)
      for (let k = 0; k < ov.seg.length; k += 4)
        lines.push(...place(ov.seg[k], ov.seg[k + 1], h),
                   ...place(ov.seg[k + 2], ov.seg[k + 3], h));
    const tris = vizPrismTris(ov.seg, ends, place);
    const lg = new THREE.BufferGeometry();
    lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(lines), 3));
    const line = new THREE.LineSegments(lg, new THREE.LineBasicMaterial(
        {color: colour.clone().lerp(white, 0.35), transparent: true, opacity: 0.8,
         clippingPlanes: clip}));
    group.add(line);
    let fill = null;
    if (tris.length) {
      const fg = new THREE.BufferGeometry();
      fg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(tris), 3));
      fg.computeVertexNormals();
      // Pushed back a little, so its own outline is drawn over it; a
      // substrate further, so a foil on its face is drawn over it too.
      const back = ov.metal ? 1 : 2;
      fill = new THREE.Mesh(fg, new THREE.MeshLambertMaterial(
          {color: colour, side: THREE.DoubleSide, clippingPlanes: clip,
           polygonOffset: true, polygonOffsetFactor: back,
           polygonOffsetUnits: 4 * back}));
      group.add(fill);
    }
    return {kind: kindOf(ov), line, fill, shown: true};
  });
  const look = {...WAVE_LOOK_DEFAULT};
  const apply = p => {
    p.line.visible = p.shown;
    if (!p.fill) return;
    const l = look[p.kind], see = l === 'transparent';
    p.fill.visible = p.shown && l !== 'outline';
    Object.assign(p.fill.material, {transparent: see, depthWrite: !see,
                                    opacity: see ? WAVE_LOOK_OPACITY : 1});
    p.fill.material.needsUpdate = true;
    // A see-through fill is drawn after the field (a volume's cloud: after
    // the part behind it); metal last, so a foil on a substrate's face keeps
    // its colour.
    p.fill.renderOrder = see ? (p.kind === 'metal' ? 2 : 1) : 0;
    p.fill.layers[l === 'solid' ? 'enable' : 'disable'](WAVE_SOLID_LAYER);
    p.fill.layers[see ? 'enable' : 'disable'](WAVE_SEE_LAYER);
  };
  parts.forEach(apply);
  return {
    show(k, on) { parts[k].shown = on; apply(parts[k]); },
    setLook(kind, l) { look[kind] = l; parts.forEach(apply); },
    anyLook: l => parts.some(p => p.fill && p.fill.visible && look[p.kind] === l),
  };
}

// The overlays' names on the rail: a dielectric is "Substrate" (numbered when
// a board has several), its eps_r / sigma label kept for the hover. A dump
// from before the metal key names nothing a substrate.
function vizWaveOverlayNames(overlays) {
  const subs = overlays.filter(ov => ov.metal === false).length;
  let k = 0;
  return overlays.map(ov => (ov.metal !== false ? ov.label
      : subs > 1 ? `Substrate ${++k}` : 'Substrate'));
}

// One rail row into `el`: a label, then the controls. Plain DOM.
function vizWaveRow(el, label, ...kids) {
  const r = document.createElement('div');
  r.className = 'ctlrow';
  const l = document.createElement('span');
  l.className = 'lbl';
  l.textContent = label;
  r.append(l, ...kids);
  el.appendChild(r);
  return r;
}

// A radio group `name` of `labels`, the `checked`-th checked; `onPick(k)`.
function vizWaveRadios(name, labels, onPick, checked = 0) {
  return labels.map((text, k) => {
    const lab = document.createElement('label');
    lab.className = 'togglerow';
    const r = document.createElement('input');
    r.type = 'radio';
    r.name = name;
    r.checked = k === checked;
    r.onchange = () => onPick(k);
    lab.append(r, text);
    return lab;
  });
}

// The board's rail rows: a look per kind the dump has (metal, substrate);
// `onChange(kind, look)` reaches the scene.
function vizWaveBoardControls(el, overlays, onChange) {
  for (const kind of ['metal', 'substrate']) {
    if (!overlays.some(ov => !!ov.metal === (kind === 'metal'))) continue;
    vizWaveRow(el, kind === 'metal' ? 'Metal' : 'Substrate',
               ...vizWaveRadios('wvlook' + kind, WAVE_LOOKS,
                                k => onChange(kind, WAVE_LOOKS[k]),
                                WAVE_LOOKS.indexOf(WAVE_LOOK_DEFAULT[kind])));
  }
}
