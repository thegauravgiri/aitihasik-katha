import * as THREE from 'three';
import { createCharacterRig } from './characters.js';
import { buildEnvironment, buildStudioEnvMap } from './environments.js';
import { createCardRig } from './props.js';
import { createCameraController } from './camera.js';

const canvas = document.getElementById('studio-canvas');
const renderer = new THREE.WebGLRenderer({
  canvas,
  antialias: true,
  powerPreference: 'high-performance',
  preserveDrawingBuffer: true,
});
renderer.setSize(720, 1280, false);
renderer.setPixelRatio(1);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;

let state = null;

function setupLights(scene, palette = {}) {
  const hemi = new THREE.HemisphereLight(0xffe8d6, 0x1c2541, 0.98);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight(0xfff1dc, 2.25);
  keyLight.position.set(1.9, 3.6, 3.4);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.camera.near = 0.5;
  keyLight.shadow.camera.far = 12;
  keyLight.shadow.bias = -0.001;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(
    new THREE.Color(palette.accent_secondary || '#60a5fa'),
    0.85
  );
  fillLight.position.set(-2.8, 2.2, 2.4);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(
    new THREE.Color(palette.accent_primary || '#ff9e2c'),
    1.45
  );
  rimLight.position.set(0.0, 2.9, -2.5);
  scene.add(rimLight);
}

window.initStudio = async function initStudio(sceneConfig, lipsyncData, width = 720, height = 1280) {
  renderer.setSize(width, height, false);
  const scene = new THREE.Scene();
  const palette = sceneConfig.palette || {};
  scene.environment = buildStudioEnvMap(renderer, palette);

  setupLights(scene, palette);
  const envController = buildEnvironment(sceneConfig.environment || 'chiya_pasal', scene, palette);

  // Tighter 34deg portrait lens prevents edge distortion and eliminates closeup photobombing.
  const camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 40);
  const camController = createCameraController(camera);

  const characters = new Map();
  const sideMap = new Map();
  const seatPositions = {
    left: { x: -0.64, y: 0.14, z: 0.0, yaw: 0.24 },
    right: { x: 0.64, y: 0.14, z: 0.0, yaw: -0.24 },
    center: { x: 0.0, y: 0.14, z: 0.0, yaw: 0.0 },
  };

  for (const cfg of sceneConfig.characters || []) {
    const rig = createCharacterRig(cfg);
    const seat = seatPositions[cfg.side] || seatPositions.center;
    rig.root.position.set(seat.x, seat.y, seat.z);
    rig.root.rotation.y = seat.yaw;
    scene.add(rig.root);
    characters.set(cfg.id, { rig, cfg });
    sideMap.set(cfg.id, cfg.side || 'center');
  }

  const turns = sceneConfig.turns || [];
  const cardRig = await createCardRig(scene, turns, palette);

  state = {
    scene,
    camera,
    camController,
    envController,
    characters,
    sideMap,
    cardRig,
    turns,
    fps: (lipsyncData && lipsyncData.fps) || 30,
    tracks: (lipsyncData && lipsyncData.tracks) || {},
  };

  window.renderAtTime(0);
  return { ready: true, characters: Array.from(characters.keys()), turns: turns.length };
};

window.renderAtTime = function renderAtTime(tSeconds) {
  if (!state) return;
  const { scene, camera, camController, envController, characters, sideMap, cardRig, turns, fps, tracks } = state;

  let activeIdx = -1;
  for (let i = 0; i < turns.length; i++) {
    if (tSeconds >= turns[i].start && tSeconds <= turns[i].end) {
      activeIdx = i;
      break;
    }
  }
  if (activeIdx === -1 && turns.length > 0) {
    activeIdx = tSeconds < turns[0].start ? 0 : turns.length - 1;
  }
  const activeTurn = activeIdx >= 0 ? turns[activeIdx] : null;
  const prevTurn = activeIdx > 0 ? turns[activeIdx - 1] : activeTurn;
  const turnBlend =
    activeTurn && activeIdx > 0
      ? Math.max(0.0, Math.min(1.0, (tSeconds - activeTurn.start) / 0.18))
      : 1.0;

  const frameIdx = Math.max(0, Math.round(tSeconds * fps));
  envController.update(tSeconds);

  const activeSpeakerId = activeTurn ? activeTurn.speaker_id : null;
  const prevSpeakerId = prevTurn ? prevTurn.speaker_id : activeSpeakerId;

  for (const [sid, { rig, cfg }] of characters.entries()) {
    const isSpeaking = sid === activeSpeakerId;
    const wasSpeaking = sid === prevSpeakerId;
    const track = tracks[sid];
    const jaw = track && track.jaw && frameIdx < track.jaw.length ? track.jaw[frameIdx] : 0.0;
    const wide = track && track.wide && frameIdx < track.wide.length ? track.wide[frameIdx] : 0.25;
    const energy = track && track.energy && frameIdx < track.energy.length ? track.energy[frameIdx] : 0.0;

    let partnerLookX = 0;
    let prevPartnerLookX = 0;
    if (cfg.side === 'left') {
      partnerLookX = isSpeaking ? 0.22 : 0.96;
      prevPartnerLookX = wasSpeaking ? 0.22 : 0.96;
    } else if (cfg.side === 'right') {
      partnerLookX = isSpeaking ? -0.22 : -0.96;
      prevPartnerLookX = wasSpeaking ? -0.22 : -0.96;
    }

    const activeExpr = isSpeaking && activeTurn
      ? activeTurn.expression
      : (activeTurn && activeTurn.expression === 'shocked' ? 'shocked' : 'neutral');
    const prevExpr = wasSpeaking && prevTurn
      ? prevTurn.expression
      : (prevTurn && prevTurn.expression === 'shocked' ? 'shocked' : 'neutral');

    rig.update(tSeconds, {
      speaking: isSpeaking,
      jaw,
      wide,
      energy,
      expression: activeExpr,
      gesture: isSpeaking && activeTurn ? activeTurn.gesture : 'talk',
      partnerLookX,
      prevSpeaking: wasSpeaking,
      prevExpression: prevExpr,
      prevGesture: wasSpeaking && prevTurn ? prevTurn.gesture : 'talk',
      prevPartnerLookX,
      turnBlend,
    });
  }

  camController.update(tSeconds, activeTurn, sideMap);
  cardRig.update(tSeconds, activeTurn, camera);

  renderer.render(scene, camera);
};
