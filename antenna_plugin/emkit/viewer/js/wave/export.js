// Saving what the wave page shows: a still (PNG) or one pass of the player
// (WebM, or MP4 where that is all the browser records).
//
// Both draw onto a 2D canvas the size of the view: the WebGL picture, then
// the caption (time, slice, and "approximate" when the steady state is) and
// the colour bar with its relative labels. A saved file therefore carries the
// same caveats the page shows, and WebGL's preserveDrawingBuffer never comes
// into it -- the 3D canvas is read in the same task it was rendered in.

function vizWaveCompose(gl, lines, bar, out) {
  const W = gl.width, H = gl.height;
  const cv = out || document.createElement('canvas');
  if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
  const ctx = cv.getContext('2d');
  ctx.drawImage(gl, 0, 0);
  const em = Math.max(12, Math.round(H / 45));
  ctx.font = `${em}px ${vizToken('--font-mono', 'monospace')}`;
  ctx.textBaseline = 'top';
  ctx.fillStyle = vizToken('--ink', '#f0f0f0');
  lines.forEach((t, k) => {
    if (t === 'approximate') ctx.fillStyle = vizToken('--warning', '#fab219');
    ctx.fillText(t, em, em + k * 1.4 * em);
  });
  // The bar, bottom right: -ref .. 0 .. +ref through the page's own colours.
  const bw = Math.round(W / 4), bh = Math.round(em * 0.8);
  const bx = W - bw - em, by = H - bh - 2.6 * em;
  const g = ctx.createLinearGradient(bx, 0, bx + bw, 0);
  const px = new Uint8Array(4);
  for (let k = 0; k <= 20; k++) {
    vizWaveMix(bar.colours.signed === false ? k / 20 : k / 10 - 1, bar.colours,
               px, 0);
    g.addColorStop(k / 20, `rgb(${px[0]},${px[1]},${px[2]})`);
  }
  ctx.fillStyle = g;
  ctx.fillRect(bx, by, bw, bh);
  ctx.fillStyle = vizToken('--ink-3', '#898781');
  ctx.textAlign = 'left';
  ctx.fillText(bar.labels[0], bx, by + bh + 0.3 * em);
  ctx.textAlign = 'center';
  ctx.fillText(bar.labels[1], bx + bw / 2, by + bh + 0.3 * em);
  ctx.textAlign = 'right';
  ctx.fillText(bar.labels[2], bx + bw, by + bh + 0.3 * em);
  ctx.textAlign = 'left';
  return cv;
}

function vizWaveDownload(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

function vizWaveSaveFrame(gl, lines, bar, name) {
  vizWaveCompose(gl, lines, bar).toBlob(b => vizWaveDownload(b, name), 'image/png');
}

// The first container this browser can record a canvas into, or null.
function vizWaveVideoType() {
  if (typeof MediaRecorder === 'undefined') return null;
  for (const t of ['video/webm;codecs=vp9', 'video/webm', 'video/mp4'])
    if (MediaRecorder.isTypeSupported(t)) return t;
  return null;
}
function vizWaveCanRecord() { return !!vizWaveVideoType(); }

// One pass of the player, `ticks` frames at `fps`: tick n puts the page on its
// n-th frame (show(n) returns that frame's caption), re-renders the 3D view
// (grab() returns its canvas, just rendered) and composes.
function vizWaveSaveVideo(grab, fps, ticks, show, bar, stem) {
  const type = vizWaveVideoType();
  if (!type) return;
  const cv = vizWaveCompose(grab(), [], bar());
  const rec = new MediaRecorder(cv.captureStream(fps), {mimeType: type});
  const chunks = [];
  rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  rec.onstop = () => vizWaveDownload(new Blob(chunks, {type}),
                                     `${stem}.${type.includes('mp4') ? 'mp4' : 'webm'}`);
  rec.start();
  let n = 0;
  const step = () => {
    if (n >= ticks) { rec.stop(); return; }
    const lines = show(n++);
    vizWaveCompose(grab(), lines, bar(), cv);
    setTimeout(step, 1000 / fps);
  };
  step();
}
