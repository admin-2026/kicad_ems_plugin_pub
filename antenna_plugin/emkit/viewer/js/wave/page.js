// The wave page (viewer/wave.html): one recorded region of a solve, played
// back as the pulse travelling across the board or as the steady state at one
// frequency. The dump is window.FDTD.s.wave (contract: Dump.hpp); the maths
// lives in js/wave/decode.js, the saving in js/wave/export.js, and the
// drawing in a scene -- this file computes where each cell sits on the colour
// bar and never a pixel, so it does not know what shape it is showing.
//
// A scene (js/wave/plane.js for a slice, js/wave/volume.js for a volume) is:
//
//   scene = {
//     frame(codes, codeT, colours),  // a pulse frame: codes per cell and
//                                    // t per code (vizWaveCodeT)
//     tone(t, colours),              // the steady state: t per cell
//     showOverlay(k, on),            // an overlay of the board, by index
//     setLook(kind, look),           // 'metal' | 'substrate', one of
//                                    // WAVE_LOOKS (js/wave/board.js)
//     control(patch),                // a patch from its own rail rows
//                                    // (vizWavePlaneControls /
//                                    // vizWaveVolumeControls)
//     canvas(),                      // freshly rendered, for export
//   }
//
// A scene that cannot draw (no WebGL2 for a volume, a texture too large)
// throws an Error whose message is shown in the view; the rest of the page
// works without it.
//
// The colours are relative, always: the reference level is the bright end of
// the bar, and the bar says "0 dB" or "x ref", never a unit.

let WAVE_TIMER = null;  // the player's interval, replaced on every render

function vizWavePage() {
const s = window.FDTD.s;
vizCreditFlow();  // both flows record this page (js/pagekit.js)
vizRenderReset();
if (WAVE_TIMER) clearInterval(WAVE_TIMER);
// The run's notices, the way every page draws them (js/notices.js).
for (const fn of (window.FDTD_OVERLAYS || [])) fn(window.THREE, {data: s});
const W = s.wave;
if (!W)
  return vizRenderEmpty(
      'This run recorded no wave. Add a <code>wave:</code> line to a feed ' +
      'port (for example <code>wave: ez under CuTop</code>) and run it again.');

const $ = id => document.getElementById(id);
const cells = vizWaveCells(W);
const F = W.frames, count = F.count;
const tone = W.tone && W.tone.length ? W.tone[0] : null;
const decades = F.decades;

// --- The run, decoded lazily: a frame's codes the first time it is shown. ---
const codes = new Array(count).fill(null);
const frameCodes = n => codes[n] || (codes[n] = vizWaveBytes(F.data[n]));
const frameRef = new Float64Array(count);
let runRef = 0;
for (let n = 0; n < count; n++) {
  frameRef[n] = vizWaveRef(frameCodes(n), F.peak[n], decades);
  runRef = Math.max(runRef, frameRef[n]);
}
// A strength (|E|, |H|) carries three components in its tone and is never
// negative; anything else is one signed component.
const signed = (W.components || 1) === 1;
const floatsOf = b64 => (Array.isArray(b64) ? b64.map(vizWaveFloats) : vizWaveFloats(b64));
const toneRe = tone && floatsOf(tone.re), toneIm = tone && floatsOf(tone.im);
const toneRef = tone ? (() => {
  const mag = new Float32Array(cells);
  const re = signed ? [toneRe] : toneRe, im = signed ? [toneIm] : toneIm;
  for (let c = 0; c < cells; c++) {
    let m2 = 0;
    for (let k = 0; k < re.length; k++) m2 += re[k][c] * re[k][c] + im[k][c] * im[k][c];
    mag[c] = Math.sqrt(m2);
  }
  return vizWaveRefFloats(mag);
})() : 0;

// --- Summary. ---
const d = W.drive;
const driven = d.mode === 'port' ? `port ${d.ports.join(', ')}`
    : d.mode === 'beam' ? `beam ${d.beam}`
    : `pair ${d.pair}, ${d.mode === 'diff' ? 'differential' : 'common'}`;
const fieldName = W.field.charAt(0).toUpperCase() + W.field.slice(1);
$('summary').innerHTML =
    vizCard(vizEsc(driven), '', d.mode === 'port' ? 'Driven'
        : d.mode === 'beam' ? `Driven (ports ${d.ports.join(', ')})`
        : `Driven (ports ${d.ports.join(' − ')})`) +
    vizCard(fieldName, '', 'Field') +
    vizCard(...(([v, u, l]) => [vizEsc(String(v)), u, l])(vizWaveRegionCard(W))) +
    vizCard(count, `frames, ${F.coveredNs.toFixed(2)} ns`, 'Pulse') +
    (tone ? vizCard(tone.fGHz.toFixed(2), 'GHz', 'Steady state') : '');
if (s.run) $('runline').innerHTML = vizRunLine(s.run);

// --- The view's state, and the controls that set it. ---
const view = {mode: count ? 'pulse' : 'tone', scale: 'db', ref: 'run',
              bright: 0, floor: 60, frame: 0, phi: 0, playing: false,
              speed: 0, loop: true};
const toneLabel = tone ? `Steady state @ ${tone.fGHz.toFixed(2)} GHz` +
                         (tone.approx ? ' (approximate)' : '') : 'Steady state';
$('wvtonetxt').textContent = toneLabel.replace(/^S/, 's');
if (tone && tone.approx)
  $('wvtonetxt').title = tone.steadyDb !== undefined
      ? 'The drive had not settled into a steady state for the whole record; ' +
        'see the notice below'
      : tone.quietDb === null
      ? 'The run stopped before its ring-down could be measured'
      : `The board was still ringing at ${tone.quietDb.toFixed(1)} dB when the ` +
        'run stopped; see the notice below';
$('wvpulse').disabled = !count;
$('wvtone').disabled = !tone;
$('wvframe').max = Math.max(0, count - 1);

const colours = () => ({
  mode: view.scale, floorDb: view.floor, decades, signed,
  bg: vizWaveRgb(vizToken('--bg', '#0d0d0c')),
  neg: vizWaveRgb(vizToken('--wave-neg', '#3987e5')),
  pos: vizWaveRgb(vizToken('--wave-pos', '#d95926')),
});
const brightness = () => Math.pow(2, view.bright / 2);
const reference = () => {
  const ref = view.mode === 'tone' ? toneRef
      : view.ref === 'run' ? runRef : frameRef[view.frame];
  return ref / brightness();
};

// The colour bar: the report's, over the view -- its gradient through the
// same colour function the cells use (positive at the top), and labels that
// are relative and only relative. What they are relative to is said in the
// column, under the controls that move it.
function drawBar() {
  const o = colours(), px = new Uint8Array(4);
  const at = t => {
    // t from the top; a strength's bar is t's upper half only.
    vizWaveMix(o.signed ? 1 - 2 * t : 1 - t, o, px, 0);
    return `rgb(${px[0]},${px[1]},${px[2]})`;
  };
  $('colorbar').style.background = vizRampCss(at, 20);
  const [lo, mid, hi] = vizWaveBarLabels(o);
  $('cbmin').textContent = lo;
  $('cbmid').textContent = mid;
  $('cbmax').textContent = hi;
  $('cbtitle').textContent = `${fieldName} · ${o.mode === 'lin' ? 'relative' : 'dB rel.'}`;
  $('wvbarnote').textContent = (o.mode === 'lin'
      ? `${fieldName} relative to the reference level`
      : `${fieldName}, dB below the reference level`) +
      (view.mode === 'pulse' && view.ref === 'frame' ? ', per frame' : '') +
      (signed ? '. Bottom negative, top positive; beyond the ends saturates.'
              : '. A strength, never negative: the background is no field, '
                + 'the top the reference; beyond it saturates.');
}

// --- The picture: where each cell sits on the colour bar; the scene paints.
const toneNow = new Float32Array(cells), tNow = new Float64Array(cells);
function paint() {
  const o = colours(), ref = reference();
  if (view.mode === 'tone') {
    if (signed) vizWaveTone(toneRe, toneIm, view.phi, toneNow);
    else vizWaveToneMag(toneRe, toneIm, view.phi, toneNow);
    for (let c = 0; c < cells; c++) tNow[c] = vizWaveT(toneNow[c], ref, o);
    scene.tone(tNow, o);
  } else if (count) {
    scene.frame(frameCodes(view.frame),
                vizWaveCodeT(F.peak[view.frame], ref, o), o);
  }
}

// The time stamp, as the page and a saved frame both say it.
function stamp() {
  if (view.mode === 'tone')
    return `${toneLabel}, phase ${Math.round(view.phi * 180 / Math.PI) % 360}°`;
  const t = F.t0Ns + view.frame * F.stepNs;
  return `t = ${t.toFixed(3)} ns (${view.frame + 1} / ${count})`;
}

// --- The 3D view. Skipped where there is no WebGL (and under node). ---
let scene = null;
$('wvscenectl').innerHTML = '';
if (window.THREE) {
  try {
    scene = (W.volume ? vizWaveVolumeScene : vizWaveScene)(W);
  } catch (e) {
    vizWaveViewMessage(e.message);
  }
}
(W.volume ? vizWaveVolumeControls : vizWavePlaneControls)($('wvscenectl'), patch => {
  if (!scene) return;
  scene.control(patch);
  show();
});

function show() {
  $('wvtime').textContent = stamp();
  $('wvframe').value = view.frame;
  if (scene) paint();
  if (strengthCursor) strengthCursor(view.frame);
}

const set = patch => { Object.assign(view, patch); drawBar(); show(); };
// The three either/or choices are radio rows, as on the report.
const pick = (id, patch) => { $(id).onchange = () => set(patch); };
pick('wvpulse', {mode: 'pulse'});
pick('wvtone', {mode: 'tone'});
if (view.mode === 'tone') $('wvtone').checked = true;
pick('wvdb', {scale: 'db'});
pick('wvlin', {scale: 'lin'});
pick('wvrefrun', {ref: 'run'});
pick('wvrefframe', {ref: 'frame'});
$('wvbright').oninput = e => {
  const b = Number(e.target.value);
  $('wvbrightv').textContent = `${Math.pow(2, b / 2).toFixed(2).replace(/\.?0+$/, '')}×`;
  set({bright: b});
};
$('wvfloor').oninput = e => {
  $('wvfloorv').textContent = `${e.target.value} dB`;
  set({floor: Number(e.target.value)});
};
$('wvframe').oninput = e => set({frame: Number(e.target.value)});
$('wvspeed').oninput = e => {
  view.speed = Number(e.target.value);
  $('wvspeedv').textContent = ['¼×', '½×', '1×', '2×', '4×'][view.speed + 2];
  restart();
};
$('wvloop').onchange = e => { view.loop = e.target.checked; };

// One tick of the player: the next frame, or the next 1/48 of a cycle.
const TONE_TICKS = 48;
function tick() {
  if (view.mode === 'tone') {
    view.phi = (view.phi + 2 * Math.PI / TONE_TICKS) % (2 * Math.PI);
  } else if (view.frame + 1 < count) {
    view.frame++;
  } else if (view.loop) {
    view.frame = 0;
  } else {
    playing(false);
  }
  show();
}
const FPS = 24;
function restart() {
  if (WAVE_TIMER) clearInterval(WAVE_TIMER);
  WAVE_TIMER = view.playing
      ? setInterval(tick, 1000 / (FPS * Math.pow(2, view.speed))) : null;
}
function playing(on) {
  view.playing = on;
  $('wvplay').textContent = on ? 'Pause' : 'Play';
  restart();
}
$('wvplay').onclick = () => playing(!view.playing);
document.onkeydown = e => {
  if (e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName || '')) return;
  if (e.key === ' ') { e.preventDefault(); playing(!view.playing); }
  if (e.key === 'ArrowRight' && view.frame + 1 < count) set({frame: view.frame + 1});
  if (e.key === 'ArrowLeft' && view.frame > 0) set({frame: view.frame - 1});
};

// --- Strength over time: each frame's peak in dB below the run's strongest.
let strengthCursor = null;
if (count) {
  const peakMax = Math.max(...F.peak.filter(p => p > 0), 1e-300);
  const times = F.peak.map((_, n) => F.t0Ns + n * F.stepNs);
  const db = F.peak.map(p => (p > 0 ? 20 * Math.log10(p / peakMax) : -120));
  vizPlot('strength', times,
          [{ys: db, color: VIZ_SERIES[0], label: 'peak [dB rel. max]'}],
          {xlabel: 't [ns]', yfloor: -100, link: 'wave-t'});
  const cursor = vizLinkGroups.get('wave-t').get('strength');
  strengthCursor = n => cursor(times[n]);
}

// --- The board: a look per kind, then one row per overlay, ticked. ---
$('wvboardctl').innerHTML = '';
vizWaveBoardControls($('wvboardctl'), W.overlays,
                     (kind, look) => scene && scene.setLook(kind, look));
const outlineList = $('outlines');
outlineList.innerHTML = '';
const overlayNames = vizWaveOverlayNames(W.overlays);
W.overlays.forEach((ov, k) => {
  const row = document.createElement('label');
  row.className = 'togglerow';
  const cb = document.createElement('input');
  cb.type = 'checkbox';
  cb.checked = true;
  cb.onchange = () => scene && scene.showOverlay(k, cb.checked);
  const name = document.createElement('span');
  name.textContent = overlayNames[k];
  if (overlayNames[k] !== ov.label) name.title = ov.label;
  const n = document.createElement('span');
  n.className = 'n';
  n.textContent = ov.seg.length / 4;
  row.append(cb, name, n);
  outlineList.appendChild(row);
});

// --- Export. ---
const caption = () => [stamp(), `${fieldName} ${vizWaveRegionLabel(W)} — ${driven}`]
    .concat(view.mode === 'tone' && tone && tone.approx ? ['approximate'] : []);
const barSpec = () => ({colours: colours(), labels: vizWaveBarLabels(colours())});
const stem = (window.FDTD.dump || 'wave').replace(/^.*\//, '').replace(/\.js$/, '');
$('wvsaveframe').onclick = () => scene &&
    vizWaveSaveFrame(scene.canvas(), caption(), barSpec(), stem + '.png');
$('wvsavevideo').disabled = !vizWaveCanRecord();
if ($('wvsavevideo').disabled)
  $('wvsavevideo').title = 'This browser cannot record a canvas (no MediaRecorder)';
$('wvsavevideo').onclick = () => {
  if (!scene) return;
  playing(false);
  // One full pass: every frame, or one steady-state cycle repeated to two
  // seconds.
  const tonePass = view.mode === 'tone';
  const ticks = tonePass ? Math.ceil(2 * FPS / TONE_TICKS) * TONE_TICKS : count;
  vizWaveSaveVideo(() => scene.canvas(), FPS, ticks, n => {
    if (tonePass) view.phi = 2 * Math.PI * (n % TONE_TICKS) / TONE_TICKS;
    else view.frame = n;
    show();
    return caption();
  }, barSpec, stem);
};

drawBar();
show();
}

// A scene's refusal, in the view where the picture would be.
function vizWaveViewMessage(text) {
  const view = document.getElementById('view3d');
  const div = document.createElement('div');
  div.className = 'info';
  div.id = 'wvviewmsg';
  div.style.cssText = 'position:absolute;top:40%;left:10%;right:10%;text-align:center';
  div.textContent = text;
  view.appendChild(div);
}

FDTDViewer.boot({
  data: ['pcb_wave.js', 'scattering_wave_p1.js'],
  main: vizWavePage,
});
