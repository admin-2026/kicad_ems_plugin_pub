// The wave page's three.js stage, shared by its two scenes (js/wave/plane.js,
// js/wave/volume.js): the renderer, camera and controls made once per page
// (vizScene3d, js/board3d.js), and an emptied `content` group under the
// physics-frame group for the scene being shown.

let WAVE_SCENE = null;

function vizWaveStage() {
  const {THREE, OrbitControls} = window;
  if (!WAVE_SCENE) {
    WAVE_SCENE = vizScene3d(THREE, OrbitControls, document.getElementById('view3d'));
    WAVE_SCENE.content = new THREE.Group();
    WAVE_SCENE.group.add(WAVE_SCENE.content);
  }
  vizClearGroup(WAVE_SCENE.content);
  return WAVE_SCENE;
}
