import * as THREE from 'three';
import { kit } from './kit.js';
import { buildDioramaScene } from './dioramas.js';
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

function isDescendant(parent, child) {
  let cur = child.parent;
  while (cur) {
    if (cur === parent) return true;
    cur = cur.parent;
  }
  return false;
}

function computeColliderBox(rootObj) {
  const box = new THREE.Box3();
  const meshBox = new THREE.Box3();
  rootObj.traverse((node) => {
    if (!node.visible || node.userData.noCollide || node.userData.ignoreHostVehicle) return;
    if (node.isMesh && node.geometry) {
      if (!node.geometry.boundingBox) node.geometry.computeBoundingBox();
      if (node.geometry.boundingBox) {
        meshBox.copy(node.geometry.boundingBox).applyMatrix4(node.matrixWorld);
        box.union(meshBox);
      }
    }
  });
  if (box.isEmpty()) return box;
  // Slightly inset X/Z by 8% so exact surface contacts (hands near poles/wheels) never false-trigger.
  const size = new THREE.Vector3();
  box.getSize(size);
  box.min.x += size.x * 0.08;
  box.max.x -= size.x * 0.08;
  box.min.z += size.z * 0.08;
  box.max.z -= size.z * 0.08;
  box.min.y += size.y * 0.05;
  box.max.y -= size.y * 0.05;
  return box;
}

function checkSceneCollisions(scene) {
  scene.updateMatrixWorld(true);
  const colliders = [];
  scene.traverse((obj) => {
    if (obj.visible && obj.userData && obj.userData.collider && !obj.userData.ignoreHostVehicle) {
      const box = computeColliderBox(obj);
      if (!box.isEmpty()) {
        colliders.push({ obj, meta: obj.userData.collider, box });
      }
    }
  });

  const hits = [];
  for (let i = 0; i < colliders.length; i++) {
    for (let j = i + 1; j < colliders.length; j++) {
      const a = colliders[i];
      const b = colliders[j];
      if (isDescendant(a.obj, b.obj) || isDescendant(b.obj, a.obj)) continue;
      if (a.meta.ignoreGroup && a.meta.ignoreGroup === b.meta.group) continue;
      if (b.meta.ignoreGroup && b.meta.ignoreGroup === a.meta.group) continue;
      if (a.box.intersectsBox(b.box)) {
        hits.push(`${a.meta.id} overlaps ${b.meta.id}`);
      }
    }
  }
  return hits;
}

window.probeScene = async function probeScene(sceneUrl, sceneMeta = {}, width = 360, height = 640) {
  let scene = null;
  try {
    renderer.autoClear = true;
    renderer.setSize(width, height, false);
    scene = new THREE.Scene();
    const palette = (sceneMeta.style_bible && sceneMeta.style_bible.palette) || sceneMeta.palette || {};
    scene.environment = kit.buildStudioEnvMap(renderer, palette);
    const duration = Math.max(0.5, Number(sceneMeta.duration || 4.0));
    const camera = makeDefaultCamera(width, height);

    let instance;
    if (sceneMeta && sceneMeta.archetype) {
      instance = buildDioramaScene(THREE, kit, scene, sceneMeta, sceneMeta.style_bible || {}, duration);
    } else {
      const bust = sceneUrl.includes('?') ? `&t=${Date.now()}` : `?t=${Date.now()}`;
      const mod = await import(sceneUrl + bust);
      if (typeof mod.buildScene !== 'function') {
        return { ok: false, error: 'Scene module missing export function buildScene(THREE, kit, scene, duration)', collisions: [] };
      }
      instance = mod.buildScene(THREE, kit, scene, duration);
    }

    if (!instance || typeof instance.update !== 'function') {
      return { ok: false, error: 'Scene instance missing update(p, t, camera)', collisions: [] };
    }

    const frames = [];
    const allCollisions = new Set();
    for (const p of [0.08, 0.5, 0.92]) {
      const t = p * duration;
      instance.update(p, t, camera);
      camera.updateProjectionMatrix();
      for (const hit of checkSceneCollisions(scene)) {
        allCollisions.add(hit);
      }
      renderer.render(scene, camera);
      frames.push(canvas.toDataURL('image/jpeg', 0.88).split(',')[1]);
    }
    const collisions = Array.from(allCollisions);
    return {
      ok: collisions.length === 0,
      error: collisions.length ? `Collision(s): ${collisions.join(', ')}` : null,
      collisions,
      frames_b64: frames,
    };
  } catch (err) {
    return {
      ok: false,
      error: err && err.stack ? String(err.stack).slice(0, 600) : String(err),
      collisions: [],
    };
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
  const styleBible = storyboardConfig.style_bible || {};
  const palette = storyboardConfig.palette || styleBible.palette || {};

  const modules = [];
  for (const s of scenes) {
    if (s.archetype) {
      modules.push(null);
    } else {
      const bust = s.module_url.includes('?') ? `&t=${Date.now()}` : `?t=${Date.now()}`;
      const mod = await import(s.module_url + bust);
      if (typeof mod.buildScene !== 'function') {
        throw new Error(`Scene ${s.index} module missing buildScene`);
      }
      modules.push(mod);
    }
  }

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
    styleBible,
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
    const newInst = active.archetype
      ? buildDioramaScene(THREE, kit, newScene, active, st.styleBible, dur)
      : modules[idx].buildScene(THREE, kit, newScene, dur);
    st.activeIdx = idx;
    st.activeScene = newScene;
    st.activeInstance = newInst;
    st.activeCamera = newCam;
  }

  st.activeInstance.update(p, tSeconds, st.activeCamera);
  st.activeCamera.updateProjectionMatrix();

  st.cardRig.update(tSeconds, active, st.overlayCamera);

  let fadeAlpha = 0.0;
  if (idx > 0 && elapsed < 0.06) {
    fadeAlpha = (1.0 - elapsed / 0.06) * 0.42;
  } else if (idx < scenes.length - 1 && remain < 0.05) {
    fadeAlpha = (1.0 - remain / 0.05) * 0.42;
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
