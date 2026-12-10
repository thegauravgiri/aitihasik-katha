import * as THREE from 'three';

function easeOutCubic(x) {
  const t = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - t, 3);
}

const PRESETS = {
  two_shot: { pos: [0.0, 1.34, 5.45], look: [0.0, 1.06, 0.0] },
  closeup_left: { pos: [-0.74, 1.24, 3.18], look: [-0.64, 1.05, 0.0] },
  closeup_right: { pos: [0.74, 1.24, 3.18], look: [0.64, 1.05, 0.0] },
  closeup_center: { pos: [0.0, 1.24, 3.05], look: [0.0, 1.06, 0.0] },
  medium_center: { pos: [0.0, 1.32, 4.30], look: [0.0, 1.06, 0.0] },
  angle_left: { pos: [-0.62, 1.28, 3.50], look: [0.0, 1.06, 0.0] },
  angle_right: { pos: [0.62, 1.28, 3.50], look: [0.0, 1.06, 0.0] },
  ots_left: { pos: [-1.20, 1.32, 2.95], look: [0.58, 1.04, 0.0] },
  ots_right: { pos: [1.20, 1.32, 2.95], look: [-0.58, 1.04, 0.0] },
  orbit_reveal: { pos: [0.65, 1.44, 5.25], look: [0.0, 1.08, 0.0] },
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
      const cardPullbackZ = hasCard ? 0.62 : 0.0;

      let base = PRESETS[presetName];
      if (presetName === 'crash_zoom') {
        const side = activeTurn ? characterSideMap.get(activeTurn.speaker_id) : 'center';
        const anchorX = side === 'left' ? -0.64 : side === 'right' ? 0.64 : 0.0;
        const zoomP = easeOutCubic(Math.min(1, elapsed / 0.25));
        targetPos.set(
          anchorX * 1.12,
          THREE.MathUtils.lerp(1.32, 1.25, zoomP) + cardHeadroomY * 0.5,
          THREE.MathUtils.lerp(3.95, 3.05, zoomP) + cardPullbackZ
        );
        targetLook.set(anchorX, 1.08 + cardHeadroomY, 0.0);
      } else if (presetName === 'orbit_reveal') {
        const sweep = THREE.MathUtils.lerp(-0.65, 0.65, easeOutCubic(progress));
        targetPos.set(sweep, 1.44 + cardHeadroomY * 0.5, 5.25 + cardPullbackZ);
        targetLook.set(0.0, 1.08 + cardHeadroomY, 0.0);
      } else {
        base = base || PRESETS.two_shot;
        const pushZ = progress * -0.14;
        targetPos.set(base.pos[0], base.pos[1] + cardHeadroomY * 0.5, base.pos[2] + pushZ + cardPullbackZ);
        targetLook.set(base.look[0], base.look[1] + cardHeadroomY, base.look[2]);
      }

      // Subtle cinematic handheld drift.
      const swayX = Math.sin(t * 1.1) * 0.015;
      const swayY = Math.cos(t * 1.4) * 0.012;

      // Impact micro-shake on shocked/table_slam beats.
      let shakeX = 0;
      let shakeY = 0;
      if (activeTurn && (activeTurn.gesture === 'table_slam' || activeTurn.expression === 'shocked') && elapsed < 0.35) {
        const decay = 1.0 - elapsed / 0.35;
        shakeX = Math.sin(elapsed * 55) * 0.022 * decay;
        shakeY = Math.cos(elapsed * 68) * 0.018 * decay;
      }

      camera.position.set(targetPos.x + swayX + shakeX, targetPos.y + swayY + shakeY, targetPos.z);
      camera.lookAt(targetLook);
      return camera.position;
    },
  };
}
