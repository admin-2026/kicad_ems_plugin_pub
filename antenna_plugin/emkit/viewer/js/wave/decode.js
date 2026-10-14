// The wave page's arithmetic, apart from any DOM or three.js so it can be run
// under node (tests/test_wave_page.py): the dump's encodings, the codec's
// decode, the reference level and the colour scale. The dump's contract is
// written down in include/fdtd/ems/wave/core/Dump.hpp.
//
// Everything is RELATIVE. The dump carries no unit, and nothing here produces
// one: a level is a multiple of the reference, or dB below it.

// The codec's step count (wave::codec::kSteps): codes 1..127 span `decades`.
const WAVE_STEPS = 126;
// The reference level is this percentile of |value| over the cells carrying
// any field, not the hottest cell: one sharp copper corner would otherwise
// set the scale and leave the board dark. The brightness control is the knob
// for a board it does not suit.
const kRefPercentile = 99.5;

// base64 -> the frame's codes, one signed byte per cell, u fastest.
function vizWaveBytes(b64) {
  const s = atob(b64);
  const out = new Int8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}

// base64 -> float32 little-endian (the steady state's re / im).
function vizWaveFloats(b64) {
  const s = atob(b64);
  const view = new DataView(new ArrayBuffer(s.length));
  for (let i = 0; i < s.length; i++) view.setUint8(i, s.charCodeAt(i));
  const out = new Float32Array(s.length >> 2);
  for (let i = 0; i < out.length; i++) out[i] = view.getFloat32(4 * i, true);
  return out;
}

// The codec's decode, twin of wave::codec::decode: the value a code stands
// for, given its frame's peak.
function vizWaveLevel(q, peak, decades) {
  if (!q) return 0;
  const a = peak * Math.pow(10, decades * ((Math.abs(q) - 1) / WAVE_STEPS - 1));
  return q < 0 ? -a : a;
}

// A frame's reference level: the kRefPercentile-th percentile of |value| over
// its non-zero cells. The codes make it exact and cheap -- a histogram of |q|
// gives the percentile's code, which decodes to a level. 0 for an empty frame.
function vizWaveRef(codes, peak, decades) {
  if (!(peak > 0)) return 0;
  const hist = new Uint32Array(128);
  let live = 0;
  for (let i = 0; i < codes.length; i++) {
    const m = Math.abs(codes[i]);
    if (m) { hist[m]++; live++; }
  }
  if (!live) return 0;
  const want = Math.ceil(live * kRefPercentile / 100);
  let seen = 0;
  for (let m = 1; m < 128; m++) {
    seen += hist[m];
    if (seen >= want) return vizWaveLevel(m, peak, decades);
  }
  return peak;
}

// The same percentile of |v| over the non-zero cells of a float slice (the
// steady state's |F|).
function vizWaveRefFloats(values) {
  const a = [];
  for (let i = 0; i < values.length; i++)
    if (values[i]) a.push(Math.abs(values[i]));
  if (!a.length) return 0;
  a.sort((x, y) => x - y);
  return a[Math.min(a.length - 1, Math.ceil(a.length * kRefPercentile / 100) - 1)];
}

// Where a value sits on the colour bar, -1..1: linear, v / ref; dB, its level
// in dB below the reference, mapped from -floorDb..0 onto 0..1 and signed.
// Beyond the reference it saturates.
function vizWaveT(v, ref, opts) {
  if (!v || !(ref > 0)) return 0;
  if (opts.mode === 'lin') return Math.max(-1, Math.min(1, v / ref));
  const db = 20 * Math.log10(Math.abs(v) / ref);
  const t = Math.max(0, Math.min(1, 1 + db / opts.floorDb));
  return v < 0 ? -t : t;
}

// The colour for t in -1..1: the background at 0, opts.neg / opts.pos (RGB
// triples) at the ends, mixed linearly between.
function vizWaveMix(t, opts, out, o) {
  const end = t < 0 ? opts.neg : opts.pos, a = Math.abs(t);
  for (let k = 0; k < 3; k++)
    out[o + k] = Math.round(opts.bg[k] + (end[k] - opts.bg[k]) * a);
  out[o + 3] = 255;
}

// Where each code sits on the colour bar for one frame, indexed by (q & 255):
// the frame's peak, the reference and the scale decide it. A scene then
// colours a cell with one lookup. -128 is never written; it maps to 0.
function vizWaveCodeT(peak, ref, opts) {
  const t = new Float64Array(256);
  for (let q = -127; q <= 127; q++)
    t[q & 255] = vizWaveT(vizWaveLevel(q, peak, opts.decades), ref, opts);
  return t;
}

// The 256-entry RGBA table for a code -> t table.
function vizWaveCodeLut(codeT, opts) {
  const lut = new Uint8Array(256 * 4);
  for (let k = 0; k < 256; k++) vizWaveMix(codeT[k], opts, lut, 4 * k);
  return lut;
}

// The 256-entry colour table of one frame, indexed by (q & 255): what each
// code looks like for that frame's peak, the reference and the scale.
function vizWaveLut(peak, ref, opts) {
  return vizWaveCodeLut(vizWaveCodeT(peak, ref, opts), opts);
}

// The colour bar's tick text, low end / middle / high end. Relative only. A
// strength (opts.signed false) is never negative: its bar is the upper half.
function vizWaveBarLabels(opts) {
  if (opts.signed === false)
    return opts.mode === 'lin' ? ['0', '', '1 × ref']
                               : [`≤ −${opts.floorDb} dB`, '', '0 dB'];
  if (opts.mode === 'lin') return ['−1 × ref', '0', '+1 × ref'];
  return ['0 dB', `≤ −${opts.floorDb} dB`, '0 dB'];
}


// The steady state at phase phi: Re(F e^{j phi}) = re cos phi - im sin phi.
function vizWaveTone(re, im, phi, out) {
  const c = Math.cos(phi), s = Math.sin(phi);
  for (let i = 0; i < re.length; i++) out[i] = re[i] * c - im[i] * s;
  return out;
}

// A strength's steady state at phase phi: the length of Re(F e^{j phi}) over
// its components, sqrt(sum_c (re_c cos phi - im_c sin phi)^2).
function vizWaveToneMag(re, im, phi, out) {
  const c = Math.cos(phi), s = Math.sin(phi);
  out.fill(0);
  for (let k = 0; k < re.length; k++)
    for (let i = 0; i < out.length; i++) {
      const v = re[k][i] * c - im[k][i] * s;
      out[i] += v * v;
    }
  for (let i = 0; i < out.length; i++) out[i] = Math.sqrt(out[i]);
  return out;
}

// A CSS colour (#rrggbb or rgb()) -> [r, g, b].
function vizWaveRgb(css) {
  const m = /^#([0-9a-f]{6})$/i.exec(css.trim());
  if (m) {
    const n = parseInt(m[1], 16);
    return [n >> 16, (n >> 8) & 255, n & 255];
  }
  const r = /rgba?\(([^)]*)\)/.exec(css);
  return r ? r[1].split(',').slice(0, 3).map(Number) : [0, 0, 0];
}

// --- The region's shape, in words: the rail and captions ask these, so
// js/wave/page.js never reads a slice's or a volume's own keys.

// The region's summary card: [value, unit, label].
function vizWaveRegionCard(W) {
  if (W.plane)
    return [W.plane.label, '',
            `Slice (${W.plane.normal} = ${(W.plane.atM * 1e3).toFixed(2)} mm)`];
  const n = [W.x, W.y, W.z].map(a => a.length - 1);
  const merged = n.some((v, k) => v !== W.cells[k]);
  return [n.join(' × '), merged ? 'voxels' : 'cells',
          merged ? `Volume (from ${W.cells.join(' × ')} cells)` : 'Volume'];
}

// Samples per frame: a slice's nu x nv, a volume's nx x ny x nz.
function vizWaveCells(W) {
  const axes = W.volume ? [W.x, W.y, W.z] : [W.u, W.v];
  return axes.reduce((n, a) => n * (a.length - 1), 1);
}

// The region in a caption: "under CuTop", "whole volume".
function vizWaveRegionLabel(W) {
  return (W.plane || W.volume).label;
}
