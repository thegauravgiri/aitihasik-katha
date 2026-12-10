import * as THREE from 'three';

function easeOutCubic(x) {
  const t = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - t, 3);
}

const PRESETS = {
  two_shot: { pos: [0.0, 1.38, 4.45], look: [0.0, 1.14, 0.0] },
  closeup_left: { pos: [-0.40, 1.30, 3.00], look: [-0.47, 1.16, 0.0] },
  closeup_right: { pos: [0.40, 1.30, 3.00], look: [0.47, 1.16, 0.0] },
  ots_left: { pos: [-0.96, 1.38, 2.72], look: [0.42, 1.12, 0.0] },
  ots_right: { pos: [0.96, 1.38, 2.72], look: [-0.42, 1.12, 0.0] },
  orbit_reveal: { pos: [0.65, 1.48, 4.05], look: [0.0, 1.15, 0.0] },
};

export function createCameraController(camera) {
  const targetPos = new THREE.Vector3();
  const targetLook = new THREE.Vector3();

  return {
    update(t, activeTurn, characterSideMap) {
      const presetName = (activeTurn && activeTurn.camera) || 'two_shot';
      const elapsed = activeTurn ? Math.max(0, t - activeTurn.start) : t;
      const dur = activeTurn ? Math.max(0.4, activeTurn.end - activeTurn.start) : 2.0;
      const progress = Math.min(1, elapsed / dur);

      const hasCard = Boolean(activeTurn && (activeTurn.card_title || activeTurn.photo_data_uri));
      const cardHeadroomY = hasCard ? 0.24 : 0.0;
      const cardPullbackZ = hasCard ? 0.55 : 0.0;

      let base = PRESETS[presetName];
      if (presetName === 'crash_zoom') {
        const side = activeTurn ? characterSideMap.get(activeTurn.speaker_id) : 'center';
        const anchorX = side === 'left' ? -0.47 : side === 'right' ? 0.47 : 0.0;
        const zoomP = easeOutCubic(Math.min(1, elapsed / 0.24));
        targetPos.set(
          anchorX * 0.85,
          THREE.MathUtils.lerp(1.36, 1.30, zoomP) + cardHeadroomY * 0.5,
          THREE.MathUtils.lerp(3.60, 2.75, zoomP) + cardPullbackZ
        );
        targetLook.set(anchorX, 1.18 + cardHeadroomY, 0.0);
      } else if (presetName === 'orbit_reveal') {
        const sweep = THREE.MathUtils.lerp(-0.55, 0.55, easeOutCubic(progress));
        targetPos.set(sweep, 1.48 + cardHeadroomY * 0.5, 4.05 + cardPullbackZ);
        targetLook.set(0.0, 1.15 + cardHeadroomY, 0.0);
      } else {
        base = base || PRESETS.two_shot;
        const pushZ = progress * -0.14;
        targetPos.set(base.pos[0], base.pos[1] + cardHeadroomY * 0.5, base.pos[2] + pushZ + cardPullbackZ);
        targetLook.set(base.look[0], base.look[1] + cardHeadroomY, base.look[2]);
      }

      // Subtle cinematic handheld drift.
      const swayX = Math.sin(t * 1.15) * 0.018;
      const swayY = Math.cos(t * 1.45) * 0.014;

      // Punchy impact micro-shake on shocked/slam beats.
      let shakeX = 0;
      let shakeY = 0;
      if (activeTurn && (activeTurn.gesture === 'table_slam' || activeTurn.expression === 'shocked') && elapsed < 0.35) {
        const decay = 1.0 - elapsed / 0.35;
        shakeX = Math.sin(elapsed * 55) * 0.025 * decay;
        shakeY = Math.cos(elapsed * 68) * 0.022 * decay;
      }

      camera.position.set(targetPos.x + swayX + shakeX, targetPos.y + swayY + shakeY, targetPos.z);
      camera.lookAt(targetLook);
      return camera.position;
    },
  };
}
