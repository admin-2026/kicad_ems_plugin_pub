// The volume's scene (the contract is at the top of js/wave/page.js): the
// recorded box drawn as a cloud by ray-marching a 3D texture -- each voxel
// tinted by the field and made more opaque the stronger it is, empty air
// see-through -- with the board at its heights (js/wave/board.js). The
// arithmetic (bytes, transfer table, axis maps) is js/wave/voxels.js.
//
// A solid board hides the cloud behind it: a depth pass draws the solid
// fills alone (WAVE_SOLID_LAYER) and each ray stops at that depth. A
// see-through board sits IN the cloud: a second pass finds its nearest face
// (WAVE_SEE_LAYER) and the cloud is drawn twice, the part behind that face
// before the board and the part in front of it after, so the field in front
// fogs the board as much as it should.
//
// One byte per voxel goes to the GPU (vizWaveTByte); the shader looks it up
// in the transfer table, so a new frame is one table lookup per voxel and one
// texture upload. Uneven voxels are drawn where they are: the shader maps a
// physical position to a voxel index through three lookup rows.
//
// Two styles: the cloud above, or a surface -- each ray stops at the first
// voxel whose |t| reaches the chosen level and draws it opaque in the bar's
// end colour, lit by the field's gradient, so the strong field reads as a
// solid shape.

const WAVE_AXIS_SAMPLES = 4096;

const WAVE_VOLUME_VERT = `
out vec3 vOrigin;
out vec3 vDir;
void main() {
  // The ray in the box's own frame: the unit box [-0.5, 0.5]^3.
  vOrigin = (inverse(modelMatrix) * vec4(cameraPosition, 1.0)).xyz;
  vDir = position - vOrigin;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

const WAVE_VOLUME_FRAG = `
precision highp float;
precision highp sampler3D;
uniform sampler3D uVol;    // one byte per voxel, t = (b - 128) / 127
uniform sampler2D uLut;    // 256 x 1 RGBA, by byte (vizWaveTransfer)
uniform sampler2D uAxis;   // 4096 x 3, physical -> voxel index, x / y / z rows
uniform vec3 uExtent;      // the box's sides, longest = 1
uniform float uStep;       // in box units
uniform int uCutAxis;      // -1 none, 0 / 1 / 2
uniform float uCutAt;      // 0..1 of the box: samples beyond it are skipped
uniform bool uDepthOn;     // a solid board is drawn: stop at uDepth
uniform sampler2D uDepth;  // the solid board's depth, one texel per pixel
uniform bool uSplitOn;     // a see-through board is drawn: split at uSplit
uniform sampler2D uSplit;  // its nearest face's depth, the same way
uniform int uPart;         // 0 the cloud in front of the split, 1 behind it
uniform vec2 uDepthSize;   // their size in pixels
uniform mat4 uNdcToBox;    // clip space -> the box's own frame
uniform float uLevel;      // < 0 the cloud; else the surface at |t| = uLevel
in vec3 vOrigin;
in vec3 vDir;
out highp vec4 fragColor;  // GLSL3: the shader declares its own output

vec2 hitBox(vec3 o, vec3 d) {
  vec3 inv = 1.0 / d;
  vec3 t0 = (vec3(-0.5) - o) * inv, t1 = (vec3(0.5) - o) * inv;
  vec3 lo = min(t0, t1), hi = max(t0, t1);
  return vec2(max(max(lo.x, lo.y), lo.z), min(min(hi.x, hi.y), hi.z));
}
// How far along the ray a depth texture's surface is; far off for none.
float along(sampler2D depth, vec3 d) {
  vec2 s = gl_FragCoord.xy / uDepthSize;
  float z = texture(depth, s).r;
  if (z >= 1.0) return 1e9;
  vec4 q = uNdcToBox * vec4(vec3(s, z) * 2.0 - 1.0, 1.0);
  return dot(q.xyz / q.w - vOrigin, d);
}
float axisMap(float p, float row) {
  return texture(uAxis, vec2(p, (row + 0.5) / 3.0)).r;
}
// The voxel byte (0..1) at p in the unit box [0, 1]^3.
float byteAt(vec3 p) {
  return texture(uVol, vec3(axisMap(p.x, 0.0), axisMap(p.y, 1.0), axisMap(p.z, 2.0))).r;
}
float levelAt(vec3 p) { return abs(byteAt(p) * 255.0 - 128.0) / 127.0; }
bool cutAway(vec3 p) {
  return (uCutAxis == 0 && p.x > uCutAt) || (uCutAxis == 1 && p.y > uCutAt) ||
         (uCutAxis == 2 && p.z > uCutAt);
}
// The surface between a sample below the level (a) and one at or above it
// (b): bisected, then lit from the camera by the gradient of |t|.
vec4 surfaceAt(vec3 a, vec3 b, vec3 d) {
  for (int k = 0; k < 6; k++) {
    vec3 m = 0.5 * (a + b);
    if (levelAt(m) >= uLevel) b = m; else a = m;
  }
  float h = 0.75 * uStep;
  vec3 g = vec3(levelAt(b + vec3(h, 0, 0)) - levelAt(b - vec3(h, 0, 0)),
                levelAt(b + vec3(0, h, 0)) - levelAt(b - vec3(0, h, 0)),
                levelAt(b + vec3(0, 0, h)) - levelAt(b - vec3(0, 0, h))) / uExtent;
  float lit = length(g) > 1e-6 ? abs(dot(normalize(g), d)) : 1.0;
  vec3 c = texture(uLut, vec2((byteAt(b) * 255.0 + 0.5) / 256.0, 0.5)).rgb;
  return vec4(c * (0.3 + 0.7 * lit), 1.0);
}
void main() {
  vec3 d = normalize(vDir);
  vec2 b = hitBox(vOrigin, d);
  b.x = max(b.x, 0.0);
  if (uDepthOn) b.y = min(b.y, along(uDepth, d));
  float split = uSplitOn ? along(uSplit, d) : 1e9;
  if (uPart == 0) b.y = min(b.y, split);
  else b.x = max(b.x, split);
  if (b.x > b.y) discard;
  // The physical length of one step, against the reference length (1/128
  // of the longest side) the transfer table's opacities are for.
  float lengthRatio = length(d * uExtent) * uStep * 128.0;
  // Jitter the start: banding becomes fine noise.
  float t = b.x + uStep * fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
  if (uLevel >= 0.0) {
    vec3 prev = vOrigin + d * t + 0.5;
    for (int i = 0; i < 2048; i++) {
      if (t > b.y) break;
      vec3 p = vOrigin + d * t + 0.5;
      t += uStep;
      if (cutAway(p)) { prev = p; continue; }
      if (levelAt(p) >= uLevel) {
        fragColor = surfaceAt(cutAway(prev) ? p : prev, p, d);
        return;
      }
      prev = p;
    }
    discard;
  }
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 2048; i++) {
    if (t > b.y || acc.a > 0.98) break;
    vec3 p = vOrigin + d * t + 0.5;
    t += uStep;
    if (cutAway(p)) continue;
    float v = byteAt(p);
    vec4 c = texture(uLut, vec2((v * 255.0 + 0.5) / 256.0, 0.5));
    float a = 1.0 - pow(1.0 - c.a, lengthRatio);
    acc.rgb += (1.0 - acc.a) * a * c.rgb;
    acc.a += (1.0 - acc.a) * a;
  }
  if (acc.a < 1e-3) discard;
  fragColor = vec4(acc.rgb / acc.a, acc.a);
}`;

function vizWaveVolumeScene(W) {
  const {THREE} = window;
  const stage = vizWaveStage();
  const {camera, controls, renderer, scene, content: group} = stage;
  const n = [W.x.length - 1, W.y.length - 1, W.z.length - 1];
  const gl = renderer.getContext();
  const webgl2 = typeof WebGL2RenderingContext !== 'undefined' &&
                 gl instanceof WebGL2RenderingContext;
  const refusal = vizWaveVolumeRefusal(n, webgl2,
                                       webgl2 ? gl.getParameter(gl.MAX_3D_TEXTURE_SIZE) : 0);
  if (refusal) throw new Error(refusal);

  // The box in physics coordinates, its low corner on the origin and its
  // longest side 2 units, as the slice's scene frames its window.
  const lo = [W.x[0], W.y[0], W.z[0]];
  const hi = [W.x[n[0]], W.y[n[1]], W.z[n[2]]];
  const ext = hi.map((h, k) => h - lo[k]);
  const longest = Math.max(...ext);
  const scale = 2 / longest;
  group.scale.setScalar(scale);
  group.position.set(-lo[0] * scale, -lo[1] * scale, -lo[2] * scale);

  const voxels = new Uint8Array(n[0] * n[1] * n[2]).fill(128);
  const vol = new THREE.Data3DTexture(voxels, n[0], n[1], n[2]);
  vol.format = THREE.RedFormat;
  vol.type = THREE.UnsignedByteType;
  vol.minFilter = vol.magFilter = THREE.LinearFilter;
  vol.unpackAlignment = 1;
  vol.needsUpdate = true;
  const lut = new THREE.DataTexture(new Uint8Array(256 * 4), 256, 1, THREE.RGBAFormat);
  lut.minFilter = lut.magFilter = THREE.LinearFilter;
  lut.needsUpdate = true;
  const axisRows = new Float32Array(WAVE_AXIS_SAMPLES * 3);
  [W.x, W.y, W.z].forEach((nodes, k) =>
      axisRows.set(vizWaveAxisMap(nodes, WAVE_AXIS_SAMPLES), k * WAVE_AXIS_SAMPLES));
  const axes = new THREE.DataTexture(axisRows, WAVE_AXIS_SAMPLES, 3,
                                     THREE.RedFormat, THREE.FloatType);
  axes.minFilter = axes.magFilter = THREE.NearestFilter;
  axes.needsUpdate = true;

  const u = {
    uVol: {value: vol}, uLut: {value: lut}, uAxis: {value: axes},
    uExtent: {value: new THREE.Vector3(...ext.map(e => e / longest))},
    uStep: {value: 1 / (2 * Math.max(...n))},
    uCutAxis: {value: -1}, uCutAt: {value: 1},
    uDepthOn: {value: false}, uDepth: {value: null},
    uSplitOn: {value: false}, uSplit: {value: null},
    uDepthSize: {value: new THREE.Vector2(1, 1)}, uNdcToBox: {value: new THREE.Matrix4()},
    uLevel: {value: -1},
  };
  // The cloud's two parts: one box each, sharing every uniform but uPart.
  // Behind is drawn before anything see-through (renderOrder -1), in front
  // after the see-through fills (1 and 2, js/wave/board.js). No depth test:
  // the box's back faces lie behind a solid board, and the depth passes
  // already end each ray there.
  const [behind, box] = [[1, -1], [0, 3]].map(([part, order]) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: WAVE_VOLUME_VERT,
      fragmentShader: WAVE_VOLUME_FRAG,
      uniforms: {...u, uPart: {value: part}},
      side: THREE.BackSide, transparent: true, depthWrite: false, depthTest: false,
    }));
    m.renderOrder = order;
    m.scale.set(...ext);
    m.position.set(...lo.map((l, k) => l + ext[k] / 2));
    group.add(m);
    return m;
  });

  // The cut-away also clips the board, so it does not float in front of
  // the half that was removed.
  renderer.localClippingEnabled = true;
  const clip = new THREE.Plane(new THREE.Vector3(1, 0, 0), 1e9);
  const board = vizWaveBoard(group, W.overlays, (u, v, z) => [u, v, z],
                             ov => ov.atM || [], [clip]);
  const depthTarget = () => {
    const t = new THREE.WebGLRenderTarget(1, 1);
    t.depthTexture = new THREE.DepthTexture(1, 1);
    return t;
  };
  const solidDepth = depthTarget(), seeDepth = depthTarget();
  // A see-through fill writes no depth of its own: its pass draws it with
  // this instead, clipped as it is.
  const seeMat = new THREE.MeshBasicMaterial({side: THREE.DoubleSide, clippingPlanes: [clip]});
  const pixels = new THREE.Vector2();
  // One depth pass: the fills on `layer` alone, into `target`; whether any
  // was there to draw.
  const depthPass = (r, sc, cam, on, layer, target, override, uOn, uTex) => {
    uOn.value = on;
    if (!on) return;
    target.setSize(pixels.x, pixels.y);
    cam.layers.set(layer);
    sc.overrideMaterial = override;
    r.setRenderTarget(target);
    r.render(sc, cam);
    uTex.value = target.depthTexture;
  };
  // The depth passes, just before the cloud's first part is drawn (three.js
  // allows a render inside onBeforeRender: its Reflector does it).
  behind.onBeforeRender = (r, sc, cam) => {
    r.getDrawingBufferSize(pixels);
    const target = r.getRenderTarget(), mask = cam.layers.mask;
    depthPass(r, sc, cam, board.anyLook('solid'), WAVE_SOLID_LAYER, solidDepth,
              null, u.uDepthOn, u.uDepth);
    depthPass(r, sc, cam, board.anyLook('transparent'), WAVE_SEE_LAYER, seeDepth,
              seeMat, u.uSplitOn, u.uSplit);
    sc.overrideMaterial = null;
    r.setRenderTarget(target);
    cam.layers.mask = mask;
    u.uDepthSize.value.copy(pixels);
    u.uNdcToBox.value.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse)
        .multiply(box.matrixWorld).invert();
  };
  // The box's edges, faintly: where the recording stops (the absorber).
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)),
      new THREE.LineBasicMaterial({color: new THREE.Color(vizToken('--line-2', '#383835'))}));
  edges.scale.copy(box.scale);
  edges.position.copy(box.position);
  group.add(edges);

  // A three-quarter view from above the front corner, the whole box in view.
  const mid = [ext[0] * scale / 2, ext[2] * scale / 2, -ext[1] * scale / 2];
  const r = 1.6 * Math.hypot(...ext) * scale / 2;
  camera.position.set(mid[0] + 0.55 * r, mid[1] + 0.75 * r, mid[2] + 1.1 * r);
  controls.target.set(...mid);
  controls.update();

  let density = 1, lastColours = null;
  const setLut = colours => {
    lastColours = colours;
    lut.image.data.set(vizWaveTransfer(colours, density));
    lut.needsUpdate = true;
  };
  // axis -1 (none) or 0 / 1 / 2, at = 0..1 of the box along it.
  const setCut = (axis, at) => {
    u.uCutAxis.value = axis;
    u.uCutAt.value = at;
    if (axis < 0) {
      clip.set(new THREE.Vector3(1, 0, 0), 1e9);
      return;
    }
    // Keep physics coordinate < cut: a plane in the group's frame, carried
    // into the world (the group is scaled, moved and turned z-up).
    const normal = new THREE.Vector3(0, 0, 0).setComponent(axis, -1);
    const point = new THREE.Vector3(...lo).setComponent(axis, lo[axis] + at * ext[axis]);
    group.updateMatrixWorld(true);
    clip.setFromNormalAndCoplanarPoint(normal, point).applyMatrix4(group.matrixWorld);
  };
  return {
    frame(codes, codeT, colours) {
      setLut(colours);
      const bytes = vizWaveCodeBytes(codeT);
      for (let c = 0; c < codes.length; c++) voxels[c] = bytes[codes[c] & 255];
      vol.needsUpdate = true;
    },
    tone(t, colours) {
      setLut(colours);
      for (let c = 0; c < t.length; c++) voxels[c] = vizWaveTByte(t[c]);
      vol.needsUpdate = true;
    },
    showOverlay: board.show,
    setLook: board.setLook,
    canvas() { renderer.render(scene, camera); return renderer.domElement; },
    // A patch from vizWaveVolumeControls: {density}, {level} (< 0 the
    // cloud, else the surface's |t|) or {cutAxis, cutAt}.
    control(patch) {
      if ('level' in patch) {
        u.uLevel.value = patch.level;
      } else if ('density' in patch) {
        density = patch.density;
        if (lastColours) setLut(lastColours);
      } else {
        setCut(patch.cutAxis, patch.cutAt);
      }
    },
  };
}

// The volume's own rail rows, into `el`: the style (cloud / surface), the
// cloud's Density (1/4x .. 4x in sqrt2 steps), the surface's Level (how far
// up the colour bar) and a cut-away (none / x / y / z, and where). Plain DOM,
// so it runs under node; `onChange({density})` / `onChange({level})` /
// `onChange({cutAxis, cutAt})` reach the scene.
function vizWaveVolumeControls(el, onChange) {
  const range = (min, max, step, value) => {
    const i = document.createElement('input');
    i.type = 'range';
    Object.assign(i, {min, max, step, value});
    return i;
  };
  const shown = document.createElement('span');
  shown.className = 'n';
  shown.textContent = '1×';
  const dens = range(-4, 4, 1, 0);
  dens.oninput = e => {
    const d = Math.pow(2, Number(e.target.value) / 2);
    shown.textContent = `${d.toFixed(2).replace(/\.?0+$/, '')}×`;
    onChange({density: d});
  };
  const level = range(5, 95, 5, 50);
  const levelShown = document.createElement('span');
  levelShown.className = 'n';
  levelShown.textContent = '50 %';
  let surface = false;
  const restyle = () => {
    dens.disabled = surface;
    level.disabled = !surface;
    levelShown.textContent = `${level.value} %`;
    onChange({level: surface ? Number(level.value) / 100 : -1});
  };
  level.oninput = restyle;
  vizWaveRow(el, 'Style', ...vizWaveRadios('wvstyle', ['cloud', 'surface'], k => {
    surface = k === 1;
    restyle();
  }));
  vizWaveRow(el, 'Density', dens, shown);
  vizWaveRow(el, 'Level', level, levelShown).title =
      'The surface encloses the field above this share of the colour bar';
  level.disabled = true;
  const at = range(0, 100, 1, 50);
  let axis = -1;
  vizWaveRow(el, 'Cut away', ...vizWaveRadios('wvcut', ['none', 'x', 'y', 'z'], k => {
    axis = k - 1;
    onChange({cutAxis: axis, cutAt: Number(at.value) / 100});
  }));
  at.oninput = () => onChange({cutAxis: axis, cutAt: Number(at.value) / 100});
  vizWaveRow(el, 'Cut at', at);
}
