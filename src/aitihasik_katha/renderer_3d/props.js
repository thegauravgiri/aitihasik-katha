import * as THREE from 'three';

function easeOutBack(x) {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  const t = Math.max(0, Math.min(1, x));
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

function loadImageElement(src) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function buildCardCanvasTexture(turn, photoImg, accentHex) {
  const W = 520;
  const H = photoImg ? 420 : 210;
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');

  // Sleek dark translucent glassmorphism plaque.
  ctx.fillStyle = 'rgba(13, 18, 32, 0.94)';
  drawRoundedRect(ctx, 8, 8, W - 16, H - 16, 28);
  ctx.fill();

  ctx.lineWidth = 5;
  ctx.strokeStyle = accentHex || '#ffd166';
  drawRoundedRect(ctx, 8, 8, W - 16, H - 16, 28);
  ctx.stroke();

  let textStartY = 72;
  if (photoImg) {
    const pad = 22;
    const imgW = W - pad * 2;
    const imgH = 260;
    ctx.save();
    drawRoundedRect(ctx, pad, pad, imgW, imgH, 18);
    ctx.clip();
    const scale = Math.max(imgW / photoImg.width, imgH / photoImg.height);
    const dw = photoImg.width * scale;
    const dh = photoImg.height * scale;
    // Bias vertical crop upward so historical portraits keep faces/heads visible.
    ctx.drawImage(photoImg, pad + (imgW - dw) / 2, pad + (imgH - dh) * 0.18, dw, dh);
    ctx.restore();
    textStartY = 326;
  }

  if (turn.card_title) {
    ctx.fillStyle = accentHex || '#ffd166';
    ctx.font = 'bold 40px "Noto Sans Devanagari", "Helvetica Neue", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(turn.card_title).slice(0, 26), W / 2, textStartY);
  }

  if (turn.card_subtitle) {
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '600 24px "Noto Sans Devanagari", "Helvetica Neue", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(turn.card_subtitle).slice(0, 42), W / 2, textStartY + 46);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export async function createCardRig(scene, turns, palette = {}) {
  const cardGroup = new THREE.Group();
  cardGroup.visible = false;
  scene.add(cardGroup);

  const frameMat = new THREE.MeshPhysicalMaterial({
    color: 0x0d1220,
    roughness: 0.2,
    metalness: 0.4,
    clearcoat: 0.85,
  });

  const textures = new Map();
  for (const turn of turns) {
    if (!turn.card_title && !turn.photo_data_uri) continue;
    const img = turn.photo_data_uri ? await loadImageElement(turn.photo_data_uri) : null;
    const hasPhoto = Boolean(img);
    const tex = buildCardCanvasTexture(turn, img, palette.accent_primary || '#ffd166');
    textures.set(turn.index, { tex, hasPhoto });
  }

  const photoPlane = new THREE.Mesh(
    new THREE.PlaneGeometry(0.92, 0.74),
    new THREE.MeshBasicMaterial({ transparent: true })
  );
  const photoBacking = new THREE.Mesh(new THREE.BoxGeometry(0.96, 0.78, 0.03), frameMat);
  photoBacking.position.z = -0.02;

  const statPlane = new THREE.Mesh(
    new THREE.PlaneGeometry(0.96, 0.39),
    new THREE.MeshBasicMaterial({ transparent: true })
  );
  const statBacking = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.43, 0.03), frameMat);
  statBacking.position.z = -0.02;

  const photoWrap = new THREE.Group();
  photoWrap.add(photoBacking, photoPlane);

  const statWrap = new THREE.Group();
  statWrap.add(statBacking, statPlane);

  cardGroup.add(photoWrap, statWrap);

  return {
    update(t, activeTurn, camera) {
      const entry = activeTurn ? textures.get(activeTurn.index) : null;
      if (!entry || !camera) {
        cardGroup.visible = false;
        return;
      }
      cardGroup.visible = true;
      const elapsed = Math.max(0, t - activeTurn.start);
      const remain = Math.max(0, activeTurn.end - t);
      const popIn = easeOutBack(elapsed / 0.26);
      const popOut = remain < 0.16 ? Math.max(0, remain / 0.16) : 1.0;
      const s = popIn * popOut * (entry.hasPhoto ? 0.48 : 0.45);

      photoWrap.visible = entry.hasPhoto;
      statWrap.visible = !entry.hasPhoto;
      if (entry.hasPhoto) {
        photoPlane.material.map = entry.tex;
        photoPlane.material.needsUpdate = true;
      } else {
        statPlane.material.map = entry.tex;
        statPlane.material.needsUpdate = true;
      }

      // Position card cleanly at z=-1.75 (in front of characters) in upper safe zone (~20-34% from top).
      camera.updateMatrixWorld();
      const localOffset = new THREE.Vector3(0, 0.35 + Math.sin(t * 2.5) * 0.01, -1.75);
      cardGroup.position.copy(localOffset.applyMatrix4(camera.matrixWorld));
      cardGroup.quaternion.copy(camera.quaternion);
      cardGroup.rotateY(Math.sin(t * 2.1) * 0.06);
      cardGroup.rotateX(0.05);
      cardGroup.scale.setScalar(Math.max(0.001, s));
    },
  };
}
