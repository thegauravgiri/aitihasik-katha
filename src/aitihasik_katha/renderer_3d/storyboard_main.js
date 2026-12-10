import * as THREE from 'three';
import { kit } from './kit.js';
import { createCardRig } from './props.js';

const canvas = document.getElementById('studio-canvas');
const renderer = new THREE.WebGLRenderer({
  canvas,
  antialias: true,
  powerPreference: 'high-performance',
  preserveDrawingBuffer: true,
});
renderer.setPixelRatio(1);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;

let storyboardState = null;

function disposeMaterial(mat) {
  if (!mat) return;
  const texKeys = ['map', 'alphaMap', 'aoMap', 'bumpMap', 'emissiveMap', 'envMap', 'lightMap', 'metalnessMap', 'normalMap', 'roughnessMap'];
  for (const k of texKeys) {
    const tex = mat[k];
    if (tex && typeof tex.dispose === 'function' && !(tex.userData && tex.userData.kitShared)) {
      tex.dispose();
    }
  }
  if (typeof mat.dispose === 'function') mat.dispose();
}

function disposeScene(scene) {
  if (!scene) return;
  if (scene.environment && !(scene.environment.userData && scene.environment.userData.kitShared)) {
    scene.environment.dispose();
  }
  scene.traverse((obj) => {
    if (obj.geometry && typeof obj.geometry.dispose === 'function') {
      obj.geometry.dispose();
    }
    if (Array.isArray(obj.material)) {
      obj.material.forEach(disposeMaterial);
    } else if (obj.material) {
      disposeMaterial(obj.material);
    }
  });
}

function makeDefaultCamera(width, height) {
  const cam = new THREE.PerspectiveCamera(38, width / height, 0.1, 140);
  cam.position.set(0, 2.2, 6.8);
  cam.lookAt(0, 1.0, 0);
  return cam;
}

window.probeScene = async function probeScene(sceneUrl, sceneMeta = {}, width = 360, height = 640) {
  let scene = null;
  try {
    renderer.autoClear = true;
    renderer.setSize(width, height, false);
    const bust = sceneUrl.includes('?') ? `&t=${Date.now()}` : `?t=${Date.now()}`;
    const mod = await import(sceneUrl + bust);
    if (typeof mod.buildScene !== 'function') {
      return { ok: false, error: 'Scene module missing export function buildScene(THREE, kit, scene, duration)' };
    }

    scene = new THREE.Scene();
    const palette = sceneMeta.palette || {};
    scene.environment = kit.buildStudioEnvMap(renderer, palette);
    const duration = Math.max(0.5, Number(sceneMeta.duration || 4.0));
    const camera = makeDefaultCamera(width, height);
    const instance = mod.buildScene(THREE, kit, scene, duration);
    if (!instance || typeof instance.update !== 'function') {
      return { ok: false, error: 'buildScene must return { update(p, t, camera) }' };
    }

    const frames = [];
    for (const p of [0.08, 0.5, 0.92]) {
      const t = p * duration;
      instance.update(p, t, camera);
      camera.updateProjectionMatrix();
      renderer.render(scene, camera);
      frames.push(canvas.toDataURL('image/jpeg', 0.88).split(',')[1]);
    }
    return { ok: true, frames_b64: frames };
  } catch (err) {
    return { ok: false, error: err && err.stack ? String(err.stack).slice(0, 600) : String(err) };
  } finally {
    disposeScene(scene);
  }
};

window.initStoryboard = async function initStoryboard(storyboardConfig, width = 720, height = 1280) {
  if (storyboardState && storyboardState.activeScene) {
    disposeScene(storyboardState.activeScene);
  }
  renderer.setSize(width, height, false);

  const scenes = storyboardConfig.scenes || [];
  const palette = storyboardConfig.palette || {};
  const modules = [];
  for (const s of scenes) {
    const bust = s.module_url.includes('?') ? `&t=${Date.now()}` : `?t=${Date.now()}`;
    const mod = await import(s.module_url + bust);
    if (typeof mod.buildScene !== 'function') {
      throw new Error(`Scene ${s.index} module missing buildScene`);
    }
    modules.push(mod);
  }

  // Dedicated lightweight overlay scene for top archival/stat cards and subtle cut fades.
  const overlayScene = new THREE.Scene();
  const overlayCamera = new THREE.PerspectiveCamera(34, width / height, 0.1, 40);
  overlayCamera.position.set(0, 1.32, 4.4);
  overlayCamera.lookAt(0, 1.06, 0);
  const ovLight = new THREE.AmbientLight(0xffffff, 1.2);
  overlayScene.add(ovLight);
  const cardRig = await createCardRig(overlayScene, scenes, palette);

  const fadeMat = new THREE.MeshBasicMaterial({ color: 0x06080f, transparent: true, opacity: 0.0, depthTest: false });
  const fadeQuad = new THREE.Mesh(new THREE.PlaneGeometry(8, 12), fadeMat);
  fadeQuad.position.set(0, 1.06, 2.2);
  fadeQuad.visible = false;
  overlayScene.add(fadeQuad);

  storyboardState = {
    width,
    height,
    palette,
    scenes,
    modules,
    overlayScene,
    overlayCamera,
    cardRig,
    fadeQuad,
    fadeMat,
    activeIdx: -1,
    activeScene: null,
    activeInstance: null,
    activeCamera: null,
  };

  if (scenes.length > 0) {
    window.renderAtTime(0);
  }
  return { ready: true, scenes: scenes.length };
};

window.renderAtTime = function renderAtTime(tSeconds) {
  if (!storyboardState || storyboardState.scenes.length === 0) return;
  const st = storyboardState;
  const { scenes, modules } = st;

  let idx = -1;
  for (let i = 0; i < scenes.length; i++) {
    if (tSeconds >= scenes[i].start && tSeconds <= scenes[i].end) {
      idx = i;
      break;
    }
  }
  if (idx === -1) {
    idx = tSeconds < scenes[0].start ? 0 : scenes.length - 1;
  }

  const active = scenes[idx];
  const dur = Math.max(0.25, active.end - active.start);
  const elapsed = Math.max(0, tSeconds - active.start);
  const remain = Math.max(0, active.end - tSeconds);
  const p = kit.clamp(elapsed / dur, 0, 1);

  if (idx !== st.activeIdx) {
    disposeScene(st.activeScene);
    const newScene = new THREE.Scene();
    newScene.environment = kit.buildStudioEnvMap(renderer, st.palette);
    const newCam = makeDefaultCamera(st.width, st.height);
    const newInst = modules[idx].buildScene(THREE, kit, newScene, dur);
    st.activeIdx = idx;
    st.activeScene = newScene;
    st.activeInstance = newInst;
    st.activeCamera = newCam;
  }

  st.activeInstance.update(p, tSeconds, st.activeCamera);
  st.activeCamera.updateProjectionMatrix();

  st.cardRig.update(tSeconds, active, st.overlayCamera);

  // Subtle 70ms transition dip on hard scene switches (except very start/end).
  let fadeAlpha = 0.0;
  if (idx > 0 && elapsed < 0.07) {
    fadeAlpha = (1.0 - elapsed / 0.07) * 0.45;
  } else if (idx < scenes.length - 1 && remain < 0.06) {
    fadeAlpha = (1.0 - remain / 0.06) * 0.45;
  }
  st.fadeQuad.visible = fadeAlpha > 0.01;
  st.fadeMat.opacity = fadeAlpha;

  renderer.autoClear = false;
  renderer.clear();
  renderer.render(st.activeScene, st.activeCamera);
  renderer.clearDepth();
  renderer.render(st.overlayScene, st.overlayCamera);
  renderer.autoClear = true;
};
