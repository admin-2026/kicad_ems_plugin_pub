// The slice's scene (the contract is at the top of js/wave/page.js): one
// textured mesh whose vertices sit on the node lines, so a graded mesh is
// drawn cell for cell; the board over it (js/wave/board.js); the camera
// looking down the slice's normal. Colours each cell on the CPU, one RGBA
// texel per cell; with Transparency on, its alpha is its level too, so a
// strong field reads solid and a weak one see-through.

// Whether a slice opens with Transparency on.
const WAVE_FADE_DEFAULT = true;

function vizWaveScene(W) {
  const nu = W.u.length - 1, nv = W.v.length - 1;
  const {THREE} = window;
  const {camera, controls, renderer, scene, content: group} = vizWaveStage();
  const normal = W.plane.normal, at = W.plane.atM;
  // (u, v) on the slice -> physics (x, y, z).
  const place = (u, v, lift = 0) =>
      normal === 'z' ? [u, v, at + lift] : normal === 'y' ? [u, at - lift, v]
                                                           : [at + lift, u, v];
  const u0 = W.u[0], u1 = W.u[nu], v0 = W.v[0], v1 = W.v[nv];
  // The window's low corner on the origin, so the axes run along its edges
  // rather than across the picture; the camera aims at its middle.
  const scale = 2 / Math.max(u1 - u0, v1 - v0);
  // On a horizontal slice the camera frames the outlines -- the board --
  // rather than the whole window, since a coarse-air margin can be most of
  // it; a vertical cut is there for the air above and below, so it frames
  // everything.
  let fu0 = Infinity, fu1 = -Infinity, fv0 = Infinity, fv1 = -Infinity;
  for (const ov of normal === 'z' ? W.overlays : [])
    for (let k = 0; k < ov.seg.length; k += 2) {
      fu0 = Math.min(fu0, ov.seg[k]); fu1 = Math.max(fu1, ov.seg[k]);
      fv0 = Math.min(fv0, ov.seg[k + 1]); fv1 = Math.max(fv1, ov.seg[k + 1]);
    }
  if (!(fu1 > fu0 && fv1 > fv0)) [fu0, fu1, fv0, fv1] = [u0, u1, v0, v1];
  const o = place(u0, v0), c = place(0.5 * (fu0 + fu1), 0.5 * (fv0 + fv1));
  const zoom = Math.max(fu1 - fu0, fv1 - fv0) * scale / 2;
  group.scale.setScalar(scale);
  group.position.set(-o[0] * scale, -o[1] * scale, -o[2] * scale);
  // Physics (x, y, z) is world (x, z, -y) under the scene's z-up rotation.
  const mid = [(c[0] - o[0]) * scale, (c[2] - o[2]) * scale, -(c[1] - o[1]) * scale];

  const pos = new Float32Array((nu + 1) * (nv + 1) * 3);
  const uv = new Float32Array((nu + 1) * (nv + 1) * 2);
  for (let j = 0, p = 0; j <= nv; j++)
    for (let i = 0; i <= nu; i++, p++) {
      pos.set(place(W.u[i], W.v[j]), 3 * p);
      uv[2 * p] = i / nu;
      uv[2 * p + 1] = j / nv;
    }
  const index = [];
  for (let j = 0; j < nv; j++)
    for (let i = 0; i < nu; i++) {
      const a = j * (nu + 1) + i, b = a + 1, d = a + nu + 1, e = d + 1;
      index.push(a, b, e, a, e, d);
    }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setIndex(index);
  const tex = new THREE.DataTexture(new Uint8Array(nu * nv * 4), nu, nv,
                                    THREE.RGBAFormat);
  tex.magFilter = tex.minFilter = THREE.NearestFilter;
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.MeshBasicMaterial({map: tex, side: THREE.DoubleSide,
                                           toneMapped: false});
  let fade;
  const setFade = on => {
    fade = on;
    // No depth write when see-through, so the board's fills still draw.
    Object.assign(mat, {transparent: on, depthWrite: !on});
    mat.needsUpdate = true;
  };
  setFade(WAVE_FADE_DEFAULT);
  const alpha = t => (fade ? Math.round(255 * Math.min(1, Math.abs(t))) : 255);
  group.add(new THREE.Mesh(geo, mat));

  // The board, a hair off the slice on the camera's side.
  const lift = 1e-3 / scale;
  const board = vizWaveBoard(group, W.overlays, place, () => [lift]);

  // The window's edge, faintly: where the recording stops (the absorber).
  const edge = new THREE.BufferGeometry();
  edge.setAttribute('position', new THREE.BufferAttribute(new Float32Array(
      [].concat(place(u0, v0), place(u1, v0), place(u1, v1), place(u0, v1))), 3));
  group.add(new THREE.LineLoop(edge, new THREE.LineBasicMaterial(
      {color: new THREE.Color(vizToken('--line-2', '#383835'))})));

  // Look down the normal (physics z is world y; physics y is world -z).
  const eye = normal === 'z' ? [0, 2.3, 0.35] : normal === 'y' ? [0, 0.35, 2.3]
                                                                 : [2.3, 0.35, 0];
  camera.position.set(mid[0] + zoom * eye[0], mid[1] + zoom * eye[1],
                      mid[2] + zoom * eye[2]);
  controls.target.set(...mid);
  controls.update();
  const rgba = tex.image.data;
  return {
    frame(codes, codeT, colours) {
      const lut = vizWaveCodeLut(codeT, colours);
      for (let k = 0; k < 256; k++) lut[4 * k + 3] = alpha(codeT[k]);
      for (let c = 0; c < codes.length; c++) {
        const k = (codes[c] & 255) * 4;
        for (let i = 0; i < 4; i++) rgba[4 * c + i] = lut[k + i];
      }
      tex.needsUpdate = true;
    },
    tone(t, colours) {
      for (let c = 0; c < t.length; c++) {
        vizWaveMix(t[c], colours, rgba, 4 * c);
        rgba[4 * c + 3] = alpha(t[c]);
      }
      tex.needsUpdate = true;
    },
    control(patch) { setFade(patch.fade); },
    showOverlay: board.show,
    setLook: board.setLook,
    // The WebGL canvas, freshly rendered: read in the same task, so its
    // buffer is still there without preserveDrawingBuffer.
    canvas() { renderer.render(scene, camera); return renderer.domElement; },
  };
}

// The slice's own rail row, into `el`: Transparency, a checkbox. Plain DOM,
// so it runs under node; `onChange({fade})` reaches the scene.
function vizWavePlaneControls(el, onChange) {
  const lab = document.createElement('label');
  lab.className = 'togglerow';
  lab.title = 'Strong field solid, weak field see-through';
  const box = document.createElement('input');
  box.type = 'checkbox';
  box.checked = WAVE_FADE_DEFAULT;
  box.onchange = () => onChange({fade: box.checked});
  const text = document.createElement('span');
  text.textContent = 'Transparency';
  lab.append(box, text);
  el.appendChild(lab);
}
