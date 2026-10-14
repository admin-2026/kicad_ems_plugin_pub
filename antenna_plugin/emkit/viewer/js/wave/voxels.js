// A volume's arithmetic, apart from three.js so it runs under node
// (tests/test_wave_page.py): the byte each voxel is uploaded as, the transfer
// table that colours and fades it on the GPU, the maps that put graded voxels
// where they are, and why a browser cannot draw one. Only the volume needs
// this file (execution_plan/wave-volume.md, Removing the volume again).

// The byte for colour-bar position t in -1..1: 128 + round(127 t), so 1..255
// with 128 EXACTLY zero. The obvious round((t + 1) * 127.5) puts t = 0 at
// 128 = +0.004, which would give every empty voxel a sliver of opacity and
// fog the whole picture.
function vizWaveTByte(t) {
  return 128 + Math.round(127 * Math.max(-1, Math.min(1, t)));
}
function vizWaveByteT(b) { return (b - 128) / 127; }

// How opaque a voxel at |t| = 1 is over one reference length (1/128 of the
// box's longest side) at density 1, and how fast that falls with |t|; the
// Density control scales it. Steep, so the strong field reads as a solid
// and the mid-level field that fills most of a box stays a see-through haze
// (patch_antenna `e volume`: about 3/4 of the voxels sit at -50..-24 dB;
// at 0.3 |t|^4 the median ray ended 55 % opaque, at 0.6 |t|^6 25 %, with the
// top tenth of rays 83..98 %).
const kVoxelOpacity = 0.6;
const kVoxelOpacityPower = 6;

// The 256-entry RGBA table the shader looks a voxel's byte up in: the colour
// is the bar's end colour (vizWaveMix at +-1), the opacity density *
// kVoxelOpacity * |t|^kVoxelOpacityPower -- exactly 0 at t = 0 (byte 128),
// so anything below the dB floor is see-through. The level is carried by
// opacity alone: a faded colour as well would make a strong voxel look like
// a dim glow over the dark background rather than a solid.
function vizWaveTransfer(colours, density) {
  const lut = new Uint8Array(256 * 4);
  for (let b = 0; b < 256; b++) {
    const t = b ? vizWaveByteT(b) : 0;
    vizWaveMix(Math.sign(t), colours, lut, 4 * b);
    lut[4 * b + 3] = Math.round(255 * Math.min(1,
        density * kVoxelOpacity * Math.pow(Math.abs(t), kVoxelOpacityPower)));
  }
  return lut;
}

// The byte for each code of one frame (index q & 255), from its t table.
function vizWaveCodeBytes(codeT) {
  const out = new Uint8Array(256);
  for (let k = 0; k < 256; k++) out[k] = vizWaveTByte(codeT[k]);
  return out;
}

// Physical position -> voxel index, for an axis of uneven voxels: entry s is
// the fractional index / n at nodes[0] + s / (samples - 1) * extent, by linear
// interpolation between the node lines. Exactly 0 and 1 at the ends,
// monotone. The shader looks it up (nearest) to sample the 3D texture where
// the voxels actually are.
function vizWaveAxisMap(nodes, samples = 4096) {
  const n = nodes.length - 1, lo = nodes[0], ext = nodes[n] - lo;
  const out = new Float32Array(samples);
  let i = 0;
  for (let s = 0; s < samples; s++) {
    const x = lo + ext * s / (samples - 1);
    while (i < n - 1 && nodes[i + 1] <= x) i++;
    const f = (x - nodes[i]) / (nodes[i + 1] - nodes[i]);
    out[s] = Math.max(0, Math.min(1, (i + Math.max(0, Math.min(1, f))) / n));
  }
  out[0] = 0;
  out[samples - 1] = 1;
  return out;
}

// Why this browser cannot draw a volume of n = [nx, ny, nz] voxels, or null:
// it needs WebGL2 (3D textures), and no axis past the card's 3D texture size.
function vizWaveVolumeRefusal(n, webgl2, max3d) {
  if (!webgl2)
    return 'This page needs WebGL2 to draw a volume; this browser only offers ' +
           'WebGL1. A slice (wave: ez under CuTop) draws everywhere.';
  const most = Math.max(...n);
  if (most > max3d)
    return `This volume has ${most} voxels on one axis; this graphics card ` +
           `takes at most ${max3d}.`;
  return null;
}
