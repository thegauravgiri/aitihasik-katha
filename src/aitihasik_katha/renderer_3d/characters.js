import * as THREE from 'three';

function smoothstep01(x) {
  const t = Math.max(0, Math.min(1, x));
  return t * t * (3 - 2 * t);
}

function makeFabricTexture(baseHex, accentHex) {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 128, 128);

  // Subtle woven linen/knit crosshatch so clothes look like tactile fabric, not shiny plastic.
  ctx.fillStyle = 'rgba(255,255,255,0.045)';
  for (let y = 0; y < 128; y += 4) {
    ctx.fillRect(0, y, 128, 1);
  }
  ctx.fillStyle = 'rgba(0,0,0,0.06)';
  for (let x = 0; x < 128; x += 4) {
    ctx.fillRect(x, 0, 1, 128);
  }
  if (accentHex) {
    ctx.fillStyle = accentHex;
    ctx.globalAlpha = 0.08;
    ctx.fillRect(0, 0, 128, 128);
    ctx.globalAlpha = 1.0;
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(3, 3);
  return tex;
}

function makeDhakaTopiTexture(accent = '#e63946') {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#1b1d24';
  ctx.fillRect(0, 0, 256, 128);

  const colors = ['#d62828', '#f77f00', '#fcbf49', '#2a9d8f', '#f1faee', accent];
  const step = 16;
  for (let y = 0; y < 128; y += step) {
    for (let x = 0; x < 256; x += step) {
      const idx = ((x / step) + (y / step) * 2) % colors.length;
      ctx.fillStyle = colors[idx];
      ctx.beginPath();
      ctx.moveTo(x + step / 2, y + 1);
      ctx.lineTo(x + step - 1, y + step / 2);
      ctx.lineTo(x + step / 2, y + step - 1);
      ctx.lineTo(x + 1, y + step / 2);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = '#14161c';
      ctx.beginPath();
      ctx.arc(x + step / 2, y + step / 2, 2.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

function clayMat(color, roughness = 0.44, clearcoat = 0.14) {
  return new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(color),
    roughness,
    metalness: 0.02,
    clearcoat,
    clearcoatRoughness: 0.35,
  });
}

function addHairMesh(headGroup, style, hairMat, hatType = 'none') {
  const hairGroup = new THREE.Group();
  const hasHatOrPhones = hatType && hatType !== 'none';

  // Solid sculpted hair dome inset slightly back so front skull curvature never shows shadow-acne zigzag.
  const backCap = new THREE.Mesh(new THREE.SphereGeometry(0.398, 28, 22), hairMat);
  backCap.position.set(0, 0.085, -0.072);
  backCap.scale.set(1.01, 0.96, 1.0);
  backCap.castShadow = true;
  hairGroup.add(backCap);

  // Sculpted sideburn / temple locks wrapping neatly behind the ears.
  for (const side of [-1, 1]) {
    const sideLock = new THREE.Mesh(new THREE.SphereGeometry(0.14, 14, 12), hairMat);
    sideLock.scale.set(0.62, 1.35, 1.05);
    sideLock.position.set(side * 0.335, 0.11, 0.01);
    hairGroup.add(sideLock);
  }

  // If wearing a hat or headphones, keep top silhouette compact so nothing pokes through.
  if (hasHatOrPhones) {
    for (const [fx, fy, fz, sx, sy] of [
      [-0.14, 0.31, 0.22, 1.1, 0.55],
      [0.02, 0.32, 0.24, 1.2, 0.52],
      [0.16, 0.30, 0.21, 1.0, 0.52],
    ]) {
      const tuft = new THREE.Mesh(new THREE.SphereGeometry(0.115, 14, 12), hairMat);
      tuft.scale.set(sx, sy, 0.85);
      tuft.position.set(fx, fy, fz);
      tuft.castShadow = true;
      hairGroup.add(tuft);
    }
    headGroup.add(hairGroup);
    return;
  }

  if (style === 'spiky') {
    const spikeGeo = new THREE.ConeGeometry(0.095, 0.21, 12);
    const offsets = [
      [-0.17, 0.44, -0.01, 0.14, 0.28],
      [-0.01, 0.48, 0.04, 0.20, 0.0],
      [0.16, 0.44, 0.0, 0.14, -0.28],
      [-0.23, 0.36, -0.10, -0.10, 0.45],
      [0.23, 0.36, -0.10, -0.10, -0.45],
      [0.0, 0.42, -0.16, -0.35, 0.0],
    ];
    for (const [x, y, z, rx, rz] of offsets) {
      const s = new THREE.Mesh(spikeGeo, hairMat);
      s.position.set(x, y, z);
      s.rotation.set(rx, 0, rz);
      s.castShadow = true;
      hairGroup.add(s);
    }
  } else if (style === 'bun') {
    const bun = new THREE.Mesh(new THREE.SphereGeometry(0.16, 18, 16), hairMat);
    bun.position.set(0, 0.45, -0.18);
    bun.castShadow = true;
    hairGroup.add(bun);
    for (const side of [-1, 1]) {
      const bang = new THREE.Mesh(new THREE.SphereGeometry(0.125, 16, 14), hairMat);
      bang.scale.set(1.2, 0.52, 0.72);
      bang.position.set(side * 0.15, 0.32, 0.22);
      hairGroup.add(bang);
    }
  } else if (style === 'long') {
    const backFall = new THREE.Mesh(new THREE.CapsuleGeometry(0.25, 0.34, 8, 18), hairMat);
    backFall.position.set(0, -0.05, -0.22);
    backFall.scale.set(1.35, 1.0, 0.65);
    backFall.castShadow = true;
    hairGroup.add(backFall);
  } else if (style === 'curly') {
    for (let i = 0; i < 10; i++) {
      const ang = (i / 9) * Math.PI - Math.PI * 0.5;
      const puff = new THREE.Mesh(new THREE.SphereGeometry(0.105, 14, 12), hairMat);
      puff.position.set(Math.sin(ang) * 0.30, 0.38 + Math.cos(ang * 2) * 0.04, Math.cos(ang) * 0.12 - 0.04);
      puff.castShadow = true;
      hairGroup.add(puff);
    }
  } else {
    // Layered sculpted wavy tufts (not a flat pancake!).
    for (const [qx, qy, qz, r, sx, sy, rot] of [
      [-0.12, 0.35, 0.18, 0.125, 1.15, 0.68, 0.18],
      [0.03, 0.37, 0.19, 0.14, 1.25, 0.72, -0.06],
      [0.16, 0.34, 0.16, 0.115, 1.1, 0.64, -0.22],
    ]) {
      const tuft = new THREE.Mesh(new THREE.SphereGeometry(r, 16, 14), hairMat);
      tuft.scale.set(sx, sy, 0.9);
      tuft.position.set(qx, qy, qz);
      tuft.rotation.z = rot;
      tuft.castShadow = true;
      hairGroup.add(tuft);
    }
  }

  headGroup.add(hairGroup);
}

function addAccessory(headGroup, hatType, glasses, beard, cfg, hairMat) {
  if (hatType === 'dhaka_topi') {
    const topiTex = makeDhakaTopiTexture(cfg.accent_color || '#f4d35e');
    const topiMat = new THREE.MeshStandardMaterial({
      map: topiTex,
      roughness: 0.78,
      metalness: 0.04,
    });
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.295, 0.24, 24), topiMat);
    body.position.set(0, 0.43, -0.03);
    body.rotation.x = -0.18;
    body.rotation.z = -0.07;
    body.scale.set(0.95, 1.0, 1.12);
    body.castShadow = true;
    headGroup.add(body);
  } else if (hatType === 'bhadgaunle_topi') {
    const blackMat = clayMat('#191a20', 0.72, 0.05);
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.30, 0.23, 24), blackMat);
    body.position.set(0, 0.42, -0.03);
    body.rotation.x = -0.20;
    body.rotation.z = -0.06;
    body.scale.set(0.95, 1.0, 1.12);
    body.castShadow = true;
    headGroup.add(body);
  } else if (hatType === 'royal_crown') {
    const goldMat = new THREE.MeshStandardMaterial({
      color: 0xf4c430,
      roughness: 0.24,
      metalness: 0.85,
    });
    const gemMat = new THREE.MeshPhysicalMaterial({
      color: 0xd90429,
      roughness: 0.1,
      clearcoat: 1.0,
      emissive: 0x3b0209,
    });
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.29, 0.27, 0.13, 24), goldMat);
    base.position.set(0, 0.40, 0);
    headGroup.add(base);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const spike = new THREE.Mesh(new THREE.ConeGeometry(0.052, 0.15, 10), goldMat);
      spike.position.set(Math.sin(a) * 0.23, 0.50, Math.cos(a) * 0.23);
      headGroup.add(spike);
    }
    const frontGem = new THREE.Mesh(new THREE.OctahedronGeometry(0.048, 0), gemMat);
    frontGem.position.set(0, 0.41, 0.285);
    headGroup.add(frontGem);
  } else if (hatType === 'headphones') {
    const bandMat = clayMat('#222633', 0.32, 0.45);
    const padMat = clayMat('#11131a', 0.68, 0.08);
    const ringMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(cfg.accent_color || '#38bdf8'),
      emissive: new THREE.Color(cfg.accent_color || '#38bdf8'),
      emissiveIntensity: 0.8,
    });
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.445, 0.038, 12, 36, Math.PI), bandMat);
    band.position.set(0, 0.08, -0.01);
    headGroup.add(band);
    for (const side of [-1, 1]) {
      const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.078, 22), padMat);
      cup.rotation.z = Math.PI / 2;
      cup.position.set(side * 0.43, 0.02, 0.0);
      headGroup.add(cup);
      const glow = new THREE.Mesh(new THREE.TorusGeometry(0.084, 0.013, 10, 24), ringMat);
      glow.rotation.y = Math.PI / 2;
      glow.position.set(side * 0.47, 0.02, 0.0);
      headGroup.add(glow);
    }
  }

  if (glasses) {
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x15171e, roughness: 0.28, metalness: 0.78 });
    const glassMat = new THREE.MeshPhysicalMaterial({
      color: 0xe6f7ff,
      transparent: true,
      opacity: 0.16,
      roughness: 0.05,
      clearcoat: 1.0,
    });
    for (const side of [-1, 1]) {
      const rim = new THREE.Mesh(new THREE.TorusGeometry(0.090, 0.012, 10, 24), frameMat);
      rim.position.set(side * 0.135, 0.06, 0.388);
      headGroup.add(rim);
      const lens = new THREE.Mesh(new THREE.CircleGeometry(0.082, 20), glassMat);
      lens.position.set(side * 0.135, 0.06, 0.384);
      headGroup.add(lens);
    }
    const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.014, 0.014), frameMat);
    bridge.position.set(0, 0.075, 0.39);
    headGroup.add(bridge);
  }

  if (beard) {
    const stache = new THREE.Mesh(new THREE.CapsuleGeometry(0.030, 0.105, 6, 12), hairMat);
    stache.rotation.z = Math.PI / 2;
    stache.position.set(0, -0.075, 0.382);
    headGroup.add(stache);

    const goatee = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 12), hairMat);
    goatee.scale.set(1.02, 0.72, 0.65);
    goatee.position.set(0, -0.25, 0.27);
    headGroup.add(goatee);
  }
}

function poseTargets(speaking, expression, gesture, partnerLookX, t, phase) {
  let lookYaw = speaking ? partnerLookX * 0.20 : partnerLookX * 0.56;
  let leanForward = speaking ? 0.06 : 0.0;
  if (gesture === 'lean_in' && speaking) leanForward = 0.16;
  if (gesture === 'facepalm' && speaking) leanForward = 0.10;

  let headTilt = Math.sin(t * 2.1 + phase) * 0.04;
  if (expression === 'confused') headTilt = 0.16;
  else if (expression === 'smug') headTilt = -0.09;

  // Arms stay smoothly connected and above the table (y_table ~ 0.28 in world, shoulder world y ~ 0.76).
  let lSh = [-0.42, 0.06, 0.12];
  let lEl = [-0.88, 0.0, 0.0];
  let rSh = [-0.42, -0.06, -0.12];
  let rEl = [-0.88, 0.0, 0.0];

  if (!speaking) {
    lSh = [-0.48 + Math.sin(t * 1.6) * 0.03, 0.10, 0.12];
    lEl = [-0.85, 0.0, 0.12];
    rSh = [-0.48 - Math.sin(t * 1.6) * 0.03, -0.10, -0.12];
    rEl = [-0.85, 0.0, -0.12];
  } else if (gesture === 'shrug') {
    lSh = [-0.62, 0.18, 0.44];
    lEl = [-1.05, 0.0, -0.22];
    rSh = [-0.62, -0.18, -0.44];
    rEl = [-1.05, 0.0, 0.22];
  } else if (gesture === 'point') {
    const wave = Math.sin(t * 7.2) * 0.11;
    rSh = [-1.08 + wave, -0.16, -0.14];
    rEl = [-0.28, 0.0, 0.0];
    lSh = [-0.45, 0.08, 0.14];
    lEl = [-0.82, 0.0, 0.10];
  } else if (gesture === 'facepalm') {
    rSh = [-1.35, 0.30, 0.34];
    rEl = [-1.42, 0.0, 0.28];
    lSh = [-0.45, 0.08, 0.14];
    lEl = [-0.82, 0.0, 0.10];
  } else if (gesture === 'table_slam') {
    const slam = Math.max(0, Math.sin(t * 7.5)) * 0.26;
    lSh = [-0.55 - slam, 0.05, 0.16];
    lEl = [-0.72, 0.0, 0.0];
    rSh = [-0.55 - slam, -0.05, -0.16];
    rEl = [-0.72, 0.0, 0.0];
  } else {
    const beat = Math.sin(t * 7.4 + phase) * 0.16;
    const alt = Math.cos(t * 5.8 + phase) * 0.13;
    lSh = [-0.62 + beat, 0.10, 0.16 + Math.abs(beat) * 0.16];
    lEl = [-0.86 + alt * 0.28, 0.0, 0.08];
    rSh = [-0.62 - alt, -0.10, -0.16 - Math.abs(alt) * 0.16];
    rEl = [-0.88 + beat * 0.28, 0.0, -0.08];
  }

  return { lookYaw, leanForward, headTilt, lSh, lEl, rSh, rEl };
}

export function createCharacterRig(cfg) {
  const root = new THREE.Group();
  root.name = `char_${cfg.id}`;

  const skinMat = clayMat(cfg.skin_color || '#d49b72', 0.46, 0.10);
  const fabricTex = makeFabricTexture(cfg.shirt_color || '#e07a24', cfg.accent_color);
  const shirtMat = new THREE.MeshStandardMaterial({
    map: fabricTex,
    roughness: 0.78,
    metalness: 0.02,
  });
  const accentMat = clayMat(cfg.accent_color || '#f4d35e', 0.55, 0.12);
  const hairMat = clayMat(cfg.hair_color || '#1b1817', 0.65, 0.05);

  // Spine/torso pivot for squash, stretch, and lean.
  const bodyPivot = new THREE.Group();
  root.add(bodyPivot);

  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.28, 0.36, 12, 24), shirtMat);
  torso.position.y = 0.39;
  torso.scale.set(1.06, 1.0, 0.86);
  torso.castShadow = true;
  torso.receiveShadow = true;
  bodyPivot.add(torso);

  // Snug crewneck collar wrapping the neck base.
  const collar = new THREE.Mesh(new THREE.TorusGeometry(0.115, 0.030, 12, 24), accentMat);
  collar.rotation.x = Math.PI / 2;
  collar.position.set(0, 0.69, 0.0);
  collar.castShadow = true;
  bodyPivot.add(collar);

  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.10, 0.16, 16), skinMat);
  neck.position.set(0, 0.74, 0);
  bodyPivot.add(neck);

  // Grounded shoulders + elbow joint spheres + cuffs + thumb hands (no detached floating tubes!).
  function makeArm(side) {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.285, 0.59, 0.02);

    const shoulderJoint = new THREE.Mesh(new THREE.SphereGeometry(0.082, 14, 12), shirtMat);
    shoulderJoint.castShadow = true;
    shoulder.add(shoulderJoint);

    const upper = new THREE.Mesh(new THREE.CapsuleGeometry(0.068, 0.18, 8, 14), shirtMat);
    upper.position.set(0, -0.11, 0);
    upper.castShadow = true;
    shoulder.add(upper);

    const elbow = new THREE.Group();
    elbow.position.set(0, -0.22, 0);
    shoulder.add(elbow);

    const elbowJoint = new THREE.Mesh(new THREE.SphereGeometry(0.064, 12, 10), shirtMat);
    elbow.add(elbowJoint);

    const sleeveCuff = new THREE.Mesh(new THREE.CapsuleGeometry(0.058, 0.07, 8, 12), shirtMat);
    sleeveCuff.position.set(0, -0.055, 0);
    elbow.add(sleeveCuff);

    const fore = new THREE.Mesh(new THREE.CapsuleGeometry(0.054, 0.12, 8, 14), skinMat);
    fore.position.set(0, -0.145, 0.01);
    fore.castShadow = true;
    elbow.add(fore);

    const hand = new THREE.Group();
    hand.position.set(0, -0.225, 0.015);
    const palm = new THREE.Mesh(new THREE.SphereGeometry(0.068, 14, 12), skinMat);
    palm.scale.set(0.95, 1.0, 1.15);
    palm.castShadow = true;
    hand.add(palm);

    const thumb = new THREE.Mesh(new THREE.CapsuleGeometry(0.021, 0.032, 6, 8), skinMat);
    thumb.position.set(-side * 0.048, 0.025, 0.032);
    thumb.rotation.z = side * 0.5;
    hand.add(thumb);

    elbow.add(hand);
    bodyPivot.add(shoulder);
    return { shoulder, elbow, hand };
  }

  const leftArm = makeArm(-1);
  const rightArm = makeArm(1);

  // Head pivot.
  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.86, 0.02);
  bodyPivot.add(headPivot);

  const head = new THREE.Group();
  head.position.set(0, 0.30, 0);
  headPivot.add(head);

  const skull = new THREE.Mesh(new THREE.SphereGeometry(0.39, 32, 24), skinMat);
  skull.scale.set(1.0, 1.05, 0.96);
  skull.castShadow = true;
  skull.receiveShadow = true;
  head.add(skull);

  // Ears.
  for (const side of [-1, 1]) {
    const ear = new THREE.Mesh(new THREE.SphereGeometry(0.076, 14, 12), skinMat);
    ear.scale.set(0.55, 1.0, 0.72);
    ear.position.set(side * 0.38, -0.02, -0.02);
    head.add(ear);
  }

  // Soft stylized nose.
  const nose = new THREE.Mesh(new THREE.SphereGeometry(0.055, 14, 12), skinMat);
  nose.scale.set(1.05, 0.85, 1.2);
  nose.position.set(0, -0.01, 0.375);
  head.add(nose);

  // Rosy cheek warmth.
  const cheekMat = new THREE.MeshStandardMaterial({
    color: 0xe97468,
    roughness: 0.72,
    transparent: true,
    opacity: 0.30,
  });
  for (const side of [-1, 1]) {
    const cheek = new THREE.Mesh(new THREE.SphereGeometry(0.066, 12, 10), cheekMat);
    cheek.scale.set(1.18, 0.70, 0.32);
    cheek.position.set(side * 0.21, -0.065, 0.315);
    head.add(cheek);
  }

  // Expressive Eyes & Eyelids.
  const scleraMat = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.08, clearcoat: 0.9 });
  const irisMat = new THREE.MeshStandardMaterial({ color: 0x261810, roughness: 0.18 });
  const pupilMat = new THREE.MeshBasicMaterial({ color: 0x050507 });
  const catchMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const browMat = clayMat(cfg.hair_color || '#1b1817', 0.55, 0.08);

  const eyes = [];
  const brows = [];
  for (const side of [-1, 1]) {
    const eyeGroup = new THREE.Group();
    eyeGroup.position.set(side * 0.135, 0.065, 0.315);

    const sclera = new THREE.Mesh(new THREE.SphereGeometry(0.072, 20, 16), scleraMat);
    sclera.scale.set(0.96, 1.12, 0.65);
    eyeGroup.add(sclera);

    const irisGroup = new THREE.Group();
    irisGroup.position.set(0, 0, 0.036);
    const iris = new THREE.Mesh(new THREE.SphereGeometry(0.042, 16, 12), irisMat);
    iris.scale.set(1, 1.08, 0.45);
    irisGroup.add(iris);

    const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.025, 14, 10), pupilMat);
    pupil.scale.set(1, 1.06, 0.45);
    pupil.position.z = 0.009;
    irisGroup.add(pupil);

    const catchlight = new THREE.Mesh(new THREE.SphereGeometry(0.011, 8, 8), catchMat);
    catchlight.position.set(0.014, 0.015, 0.018);
    irisGroup.add(catchlight);

    eyeGroup.add(irisGroup);

    const upperLid = new THREE.Mesh(
      new THREE.SphereGeometry(0.074, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.50),
      skinMat
    );
    upperLid.scale.set(0.98, 1.08, 0.68);
    upperLid.rotation.x = -0.98;
    eyeGroup.add(upperLid);

    head.add(eyeGroup);
    eyes.push({ eyeGroup, irisGroup, upperLid, side });

    const brow = new THREE.Mesh(new THREE.CapsuleGeometry(0.019, 0.092, 6, 10), browMat);
    brow.rotation.z = Math.PI / 2;
    brow.position.set(side * 0.135, 0.175, 0.345);
    head.add(brow);
    brows.push({ mesh: brow, side, baseY: 0.175 });
  }

  // Natural Curved Stylized 3D Mouth (recessed oral interior + curved upper dental arc + tongue + soft smile line).
  const mouthRoot = new THREE.Group();
  mouthRoot.position.set(0, -0.145, 0.355);
  head.add(mouthRoot);

  const cavityMat = new THREE.MeshBasicMaterial({ color: 0x381018 });
  const smileLineMat = clayMat('#9a6044', 0.48, 0.08);
  const teethMat = new THREE.MeshPhysicalMaterial({ color: 0xf9f7f2, roughness: 0.18, clearcoat: 0.6 });
  const tongueMat = clayMat('#d95b68', 0.5, 0.1);

  const cavity = new THREE.Mesh(new THREE.SphereGeometry(0.058, 18, 14), cavityMat);
  cavity.scale.set(1.12, 0.16, 0.24);
  mouthRoot.add(cavity);

  // Curved upper dental arc sitting inside top of mouth (replaces flat buck-tooth box!).
  const teeth = new THREE.Mesh(
    new THREE.TorusGeometry(0.036, 0.0085, 8, 16, Math.PI * 0.78),
    teethMat
  );
  teeth.rotation.z = Math.PI * 0.11;
  teeth.rotation.x = Math.PI * 0.42;
  teeth.position.set(0, 0.016, 0.006);
  mouthRoot.add(teeth);

  const tongue = new THREE.Mesh(new THREE.SphereGeometry(0.028, 12, 10), tongueMat);
  tongue.scale.set(1.1, 0.40, 0.65);
  tongue.position.set(0, -0.020, 0.007);
  mouthRoot.add(tongue);

  const smileCurve = new THREE.Mesh(
    new THREE.TorusGeometry(0.044, 0.0075, 8, 18, Math.PI),
    smileLineMat
  );
  smileCurve.rotation.z = Math.PI;
  smileCurve.position.set(0, 0.008, 0.014);
  mouthRoot.add(smileCurve);

  addHairMesh(head, cfg.hair_style || 'short', hairMat, cfg.hat || 'none');
  addAccessory(head, cfg.hat || 'none', Boolean(cfg.glasses), Boolean(cfg.beard), cfg, hairMat);

  function update(t, opts) {
    const {
      speaking = false,
      jaw = 0,
      wide = 0.2,
      energy = 0,
      expression = 'neutral',
      gesture = 'talk',
      partnerLookX = 0,
      prevSpeaking = speaking,
      prevExpression = expression,
      prevGesture = gesture,
      prevPartnerLookX = partnerLookX,
      turnBlend = 1.0,
    } = opts;

    const w = smoothstep01(turnBlend);
    const phase = cfg.side === 'right' ? 1.7 : 0.0;
    const breath = Math.sin(t * 2.1 + phase) * 0.016;
    const talkPulse = speaking ? energy * 0.045 : 0;

    // Gentle squash & stretch.
    const squashY = 1.0 + breath * 0.42 + Math.sin(t * 9.0) * talkPulse * 0.55;
    const stretchXZ = 1.0 / Math.sqrt(squashY);
    bodyPivot.scale.set(stretchXZ, squashY, stretchXZ);

    // Smooth blended posture & arm targets between previous turn and active turn (no 1-frame snap!).
    const prevPose = poseTargets(prevSpeaking, prevExpression, prevGesture, prevPartnerLookX, t, phase);
    const currPose = poseTargets(speaking, expression, gesture, partnerLookX, t, phase);

    const leanForward = THREE.MathUtils.lerp(prevPose.leanForward, currPose.leanForward, w);
    const lookYaw = THREE.MathUtils.lerp(prevPose.lookYaw, currPose.lookYaw, w);
    const headTilt = THREE.MathUtils.lerp(prevPose.headTilt, currPose.headTilt, w);

    bodyPivot.rotation.x = leanForward;
    const swaySpeed = speaking ? 4.0 : 1.4;
    const swayAmt = speaking ? 0.042 + energy * 0.05 : 0.022;
    bodyPivot.rotation.z = Math.sin(t * swaySpeed + phase) * swayAmt;

    const nod =
      gesture === 'nod'
        ? Math.sin(t * 6.2) * 0.14
        : speaking
          ? Math.sin(t * 7.0 + phase) * (0.035 + energy * 0.095)
          : Math.sin(t * 2.6 + phase) * 0.035;
    headPivot.rotation.set(nod, lookYaw, headTilt);

    // Deterministic blinking every ~3.4s.
    const blinkCycle = (t + phase * 1.1) % 3.4;
    const isBlinking = blinkCycle > 3.24;
    const lidBase = expression === 'smug' ? -0.46 : expression === 'shocked' ? -1.32 : -0.98;
    const prevLidBase = prevExpression === 'smug' ? -0.46 : prevExpression === 'shocked' ? -1.32 : -0.98;
    const lidAngle = isBlinking ? 0.05 : THREE.MathUtils.lerp(prevLidBase, lidBase, w);

    for (const eye of eyes) {
      eye.upperLid.rotation.x = lidAngle;
      eye.irisGroup.position.x = THREE.MathUtils.clamp(lookYaw * 0.028, -0.02, 0.02);
      eye.irisGroup.scale.setScalar(expression === 'shocked' ? 0.86 : 1.0);
    }

    // Eyebrows emotion (blended).
    for (const b of brows) {
      let dy = 0;
      let rot = 0;
      if (expression === 'shocked' || (speaking && energy > 0.65)) {
        dy = 0.040;
        rot = b.side * -0.14;
      } else if (expression === 'angry') {
        dy = -0.026;
        rot = b.side * 0.26;
      } else if (expression === 'smug') {
        dy = b.side > 0 ? 0.030 : -0.010;
        rot = b.side > 0 ? -0.15 : 0.06;
      } else if (expression === 'confused') {
        dy = b.side < 0 ? 0.028 : -0.014;
        rot = b.side < 0 ? 0.12 : -0.16;
      } else if (expression === 'laughing') {
        dy = 0.022;
        rot = b.side * -0.09;
      }
      b.mesh.position.y = b.baseY + dy * w + jaw * 0.010;
      b.mesh.rotation.z = Math.PI / 2 + rot * w;
    }

    // Audio-driven stylized mouth morph.
    const activeJaw = speaking ? jaw : 0.0;
    const activeWide = speaking ? wide : 0.25;
    const openY = 0.12 + activeJaw * 1.02 + (expression === 'shocked' ? 0.30 * w : 0);
    const widthX =
      expression === 'laughing'
        ? 1.32
        : expression === 'whispering'
          ? 0.66
          : 0.86 + activeWide * 0.44 - activeJaw * 0.12;

    const isMostlyClosed = activeJaw < 0.12 && expression !== 'shocked';
    cavity.visible = !isMostlyClosed;
    cavity.scale.set(1.02 * widthX, Math.max(0.16, openY * 0.88), 0.24);

    smileCurve.visible = isMostlyClosed;
    smileCurve.scale.set(widthX, expression === 'laughing' ? 1.2 : 0.9, 1);

    teeth.visible = !isMostlyClosed && (activeJaw > 0.24 || expression === 'laughing');
    teeth.position.y = 0.015 + openY * 0.010;
    tongue.visible = !isMostlyClosed && activeJaw > 0.32;
    tongue.position.y = -0.017 - openY * 0.016;

    // Smooth blended arm kinematics (never jumps in 1 frame or clips into table).
    leftArm.shoulder.rotation.set(
      THREE.MathUtils.lerp(prevPose.lSh[0], currPose.lSh[0], w),
      THREE.MathUtils.lerp(prevPose.lSh[1], currPose.lSh[1], w),
      THREE.MathUtils.lerp(prevPose.lSh[2], currPose.lSh[2], w)
    );
    leftArm.elbow.rotation.set(
      THREE.MathUtils.lerp(prevPose.lEl[0], currPose.lEl[0], w),
      THREE.MathUtils.lerp(prevPose.lEl[1], currPose.lEl[1], w),
      THREE.MathUtils.lerp(prevPose.lEl[2], currPose.lEl[2], w)
    );
    rightArm.shoulder.rotation.set(
      THREE.MathUtils.lerp(prevPose.rSh[0], currPose.rSh[0], w),
      THREE.MathUtils.lerp(prevPose.rSh[1], currPose.rSh[1], w),
      THREE.MathUtils.lerp(prevPose.rSh[2], currPose.rSh[2], w)
    );
    rightArm.elbow.rotation.set(
      THREE.MathUtils.lerp(prevPose.rEl[0], currPose.rEl[0], w),
      THREE.MathUtils.lerp(prevPose.rEl[1], currPose.rEl[1], w),
      THREE.MathUtils.lerp(prevPose.rEl[2], currPose.rEl[2], w)
    );
  }

  return { root, bodyPivot, headPivot, leftArm, rightArm, update };
}
