import * as THREE from 'three';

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

function addHairMesh(headGroup, style, hairMat) {
  const hairGroup = new THREE.Group();

  // Base hair cap tilted back cleanly so the hairline always sits high above the eyebrows.
  const cap = new THREE.Mesh(
    new THREE.SphereGeometry(0.41, 28, 20, 0, Math.PI * 2, 0, Math.PI * 0.40),
    hairMat
  );
  cap.position.set(0, 0.05, -0.05);
  cap.rotation.x = -0.38;
  cap.castShadow = true;
  hairGroup.add(cap);

  if (style === 'spiky') {
    const spikeGeo = new THREE.ConeGeometry(0.10, 0.23, 10);
    const offsets = [
      [-0.18, 0.41, -0.01, 0.15, 0.3],
      [-0.02, 0.46, 0.05, 0.22, 0.0],
      [0.16, 0.42, 0.0, 0.15, -0.32],
      [-0.24, 0.32, -0.10, -0.12, 0.5],
      [0.24, 0.33, -0.10, -0.12, -0.5],
      [0.0, 0.39, -0.18, -0.4, 0.0],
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
    bun.position.set(0, 0.44, -0.18);
    bun.castShadow = true;
    hairGroup.add(bun);

    const bangL = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 14), hairMat);
    bangL.scale.set(1.2, 0.55, 0.72);
    bangL.position.set(-0.16, 0.31, 0.22);
    hairGroup.add(bangL);

    const bangR = bangL.clone();
    bangR.position.x = 0.16;
    hairGroup.add(bangR);
  } else if (style === 'long') {
    const backFall = new THREE.Mesh(new THREE.CapsuleGeometry(0.26, 0.36, 8, 18), hairMat);
    backFall.position.set(0, -0.06, -0.22);
    backFall.scale.set(1.35, 1.0, 0.65);
    backFall.castShadow = true;
    hairGroup.add(backFall);
  } else if (style === 'curly') {
    for (let i = 0; i < 11; i++) {
      const ang = (i / 10) * Math.PI - Math.PI * 0.5;
      const puff = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 12), hairMat);
      puff.position.set(Math.sin(ang) * 0.33, 0.35 + Math.cos(ang * 2) * 0.05, Math.cos(ang) * 0.10 - 0.07);
      puff.castShadow = true;
      hairGroup.add(puff);
    }
  } else {
    // Neat textured crop sitting high above brows.
    const quiff = new THREE.Mesh(new THREE.SphereGeometry(0.22, 18, 14), hairMat);
    quiff.scale.set(1.22, 0.48, 0.85);
    quiff.position.set(0, 0.36, 0.11);
    quiff.rotation.x = 0.08;
    hairGroup.add(quiff);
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
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.27, 0.30, 0.25, 24), topiMat);
    body.position.set(0, 0.42, -0.02);
    body.rotation.x = -0.18;
    body.rotation.z = -0.08;
    body.scale.set(0.95, 1.0, 1.15);
    body.castShadow = true;
    headGroup.add(body);
  } else if (hatType === 'bhadgaunle_topi') {
    const blackMat = clayMat('#191a20', 0.72, 0.05);
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.27, 0.31, 0.24, 24), blackMat);
    body.position.set(0, 0.41, -0.02);
    body.rotation.x = -0.2;
    body.rotation.z = -0.07;
    body.scale.set(0.95, 1.0, 1.15);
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
    base.position.set(0, 0.39, 0);
    headGroup.add(base);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const spike = new THREE.Mesh(new THREE.ConeGeometry(0.055, 0.16, 10), goldMat);
      spike.position.set(Math.sin(a) * 0.24, 0.50, Math.cos(a) * 0.24);
      headGroup.add(spike);
    }
    const frontGem = new THREE.Mesh(new THREE.OctahedronGeometry(0.05, 0), gemMat);
    frontGem.position.set(0, 0.40, 0.29);
    headGroup.add(frontGem);
  } else if (hatType === 'headphones') {
    const bandMat = clayMat('#222633', 0.3, 0.5);
    const padMat = clayMat('#11131a', 0.65, 0.1);
    const ringMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(cfg.accent_color || '#38bdf8'),
      emissive: new THREE.Color(cfg.accent_color || '#38bdf8'),
      emissiveIntensity: 0.75,
    });
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.43, 0.04, 12, 32, Math.PI), bandMat);
    band.position.set(0, 0.06, 0);
    headGroup.add(band);
    for (const side of [-1, 1]) {
      const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.08, 20), padMat);
      cup.rotation.z = Math.PI / 2;
      cup.position.set(side * 0.42, 0.02, 0.01);
      headGroup.add(cup);
      const glow = new THREE.Mesh(new THREE.TorusGeometry(0.085, 0.014, 10, 24), ringMat);
      glow.rotation.y = Math.PI / 2;
      glow.position.set(side * 0.46, 0.02, 0.01);
      headGroup.add(glow);
    }
  }

  if (glasses) {
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x15171e, roughness: 0.28, metalness: 0.75 });
    const glassMat = new THREE.MeshPhysicalMaterial({
      color: 0xe6f7ff,
      transparent: true,
      opacity: 0.22,
      roughness: 0.05,
      clearcoat: 1.0,
    });
    for (const side of [-1, 1]) {
      const rim = new THREE.Mesh(new THREE.TorusGeometry(0.092, 0.013, 10, 24), frameMat);
      rim.position.set(side * 0.135, 0.06, 0.385);
      headGroup.add(rim);
      const lens = new THREE.Mesh(new THREE.CircleGeometry(0.084, 20), glassMat);
      lens.position.set(side * 0.135, 0.06, 0.382);
      headGroup.add(lens);
    }
    const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.016, 0.016), frameMat);
    bridge.position.set(0, 0.075, 0.39);
    headGroup.add(bridge);
  }

  if (beard) {
    const stache = new THREE.Mesh(new THREE.CapsuleGeometry(0.032, 0.11, 6, 12), hairMat);
    stache.rotation.z = Math.PI / 2;
    stache.position.set(0, -0.07, 0.385);
    headGroup.add(stache);

    const goatee = new THREE.Mesh(new THREE.SphereGeometry(0.12, 14, 12), hairMat);
    goatee.scale.set(1.05, 0.75, 0.7);
    goatee.position.set(0, -0.25, 0.28);
    headGroup.add(goatee);
  }
}

export function createCharacterRig(cfg) {
  const root = new THREE.Group();
  root.name = `char_${cfg.id}`;

  const skinMat = clayMat(cfg.skin_color || '#d49b72', 0.42, 0.12);
  const shirtMat = clayMat(cfg.shirt_color || '#e07a24', 0.56, 0.08);
  const accentMat = clayMat(cfg.accent_color || '#f4d35e', 0.45, 0.18);
  const hairMat = clayMat(cfg.hair_color || '#1b1817', 0.62, 0.06);

  // Spine/torso pivot for squash, stretch, and lean.
  const bodyPivot = new THREE.Group();
  root.add(bodyPivot);

  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.29, 0.34, 12, 24), shirtMat);
  torso.position.y = 0.38;
  torso.scale.set(1.08, 1.0, 0.86);
  torso.castShadow = true;
  torso.receiveShadow = true;
  bodyPivot.add(torso);

  // Clean crewneck collar wrapping the neck base without poking out of chest.
  const collar = new THREE.Mesh(new THREE.TorusGeometry(0.115, 0.032, 12, 24), accentMat);
  collar.rotation.x = Math.PI / 2;
  collar.position.set(0, 0.69, 0.0);
  collar.castShadow = true;
  bodyPivot.add(collar);

  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.10, 0.16, 16), skinMat);
  neck.position.set(0, 0.74, 0);
  bodyPivot.add(neck);

  // Arms & hands.
  function makeArm(side) {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.34, 0.60, 0.02);

    const upper = new THREE.Mesh(new THREE.CapsuleGeometry(0.072, 0.22, 8, 14), shirtMat);
    upper.position.set(0, -0.14, 0);
    upper.castShadow = true;
    shoulder.add(upper);

    const elbow = new THREE.Group();
    elbow.position.set(0, -0.28, 0);
    shoulder.add(elbow);

    const fore = new THREE.Mesh(new THREE.CapsuleGeometry(0.06, 0.18, 8, 14), skinMat);
    fore.position.set(0, -0.11, 0.06);
    fore.rotation.x = -0.45;
    fore.castShadow = true;
    elbow.add(fore);

    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.078, 14, 12), skinMat);
    hand.position.set(0, -0.22, 0.13);
    hand.castShadow = true;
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
    const ear = new THREE.Mesh(new THREE.SphereGeometry(0.078, 14, 12), skinMat);
    ear.scale.set(0.55, 1.0, 0.72);
    ear.position.set(side * 0.38, -0.02, -0.02);
    head.add(ear);
  }

  // Soft stylized nose.
  const nose = new THREE.Mesh(new THREE.SphereGeometry(0.056, 14, 12), skinMat);
  nose.scale.set(1.05, 0.85, 1.2);
  nose.position.set(0, -0.01, 0.375);
  head.add(nose);

  // Rosy cheek warmth.
  const cheekMat = new THREE.MeshStandardMaterial({
    color: 0xe97468,
    roughness: 0.7,
    transparent: true,
    opacity: 0.34,
  });
  for (const side of [-1, 1]) {
    const cheek = new THREE.Mesh(new THREE.SphereGeometry(0.068, 12, 10), cheekMat);
    cheek.scale.set(1.2, 0.72, 0.32);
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
    upperLid.rotation.x = -0.98; // open by default
    eyeGroup.add(upperLid);

    head.add(eyeGroup);
    eyes.push({ eyeGroup, irisGroup, upperLid, side });

    const brow = new THREE.Mesh(new THREE.CapsuleGeometry(0.020, 0.095, 6, 10), browMat);
    brow.rotation.z = Math.PI / 2;
    brow.position.set(side * 0.135, 0.175, 0.345);
    head.add(brow);
    brows.push({ mesh: brow, side, baseY: 0.175 });
  }

  // Audio-Driven Stylized 3D Mouth (clean Pixar-style pill cavity + teeth + tongue + subtle smile line).
  const mouthRoot = new THREE.Group();
  mouthRoot.position.set(0, -0.14, 0.355);
  head.add(mouthRoot);

  const cavityMat = new THREE.MeshBasicMaterial({ color: 0x3b1219 });
  const smileLineMat = clayMat('#9e6246', 0.45, 0.1);
  const teethMat = new THREE.MeshPhysicalMaterial({ color: 0xfbfaf5, roughness: 0.15, clearcoat: 0.7 });
  const tongueMat = clayMat('#d95b68', 0.5, 0.1);

  const cavity = new THREE.Mesh(new THREE.SphereGeometry(0.062, 18, 14), cavityMat);
  cavity.scale.set(1.15, 0.16, 0.28);
  mouthRoot.add(cavity);

  const teeth = new THREE.Mesh(new THREE.BoxGeometry(0.068, 0.018, 0.025), teethMat);
  teeth.position.set(0, 0.022, 0.012);
  mouthRoot.add(teeth);

  const tongue = new THREE.Mesh(new THREE.SphereGeometry(0.032, 12, 10), tongueMat);
  tongue.scale.set(1.1, 0.42, 0.72);
  tongue.position.set(0, -0.02, 0.01);
  mouthRoot.add(tongue);

  const smileCurve = new THREE.Mesh(
    new THREE.TorusGeometry(0.048, 0.008, 8, 18, Math.PI),
    smileLineMat
  );
  smileCurve.rotation.z = Math.PI;
  smileCurve.position.set(0, 0.01, 0.018);
  mouthRoot.add(smileCurve);

  addHairMesh(head, cfg.hair_style || 'short', hairMat);
  addAccessory(head, cfg.hat || 'none', Boolean(cfg.glasses), Boolean(cfg.beard), cfg, hairMat);

  // Animation update helper per frame.
  function update(t, { speaking = false, jaw = 0, wide = 0.2, energy = 0, expression = 'neutral', gesture = 'talk', partnerLookX = 0 }) {
    const phase = (cfg.side === 'right' ? 1.7 : 0.0);
    const breath = Math.sin(t * 2.1 + phase) * 0.018;
    const talkPulse = speaking ? energy * 0.055 : 0;

    // Gentle squash & stretch + posture.
    const squashY = 1.0 + breath * 0.45 + Math.sin(t * 9.5) * talkPulse * 0.6;
    const stretchXZ = 1.0 / Math.sqrt(squashY);
    bodyPivot.scale.set(stretchXZ, squashY, stretchXZ);

    let leanForward = speaking ? 0.07 : 0.0;
    if (gesture === 'lean_in' && speaking) leanForward = 0.18;
    if (gesture === 'facepalm' && speaking) leanForward = 0.12;
    bodyPivot.rotation.x = THREE.MathUtils.lerp(bodyPivot.rotation.x, leanForward, 0.25);

    // Subtle torso sway.
    const swaySpeed = speaking ? 4.2 : 1.4;
    const swayAmt = speaking ? 0.05 + energy * 0.06 : 0.025;
    bodyPivot.rotation.z = Math.sin(t * swaySpeed + phase) * swayAmt;

    // Head bob + looking subtly toward camera or partner.
    const lookYaw = speaking ? partnerLookX * 0.22 : partnerLookX * 0.58;
    const nod =
      gesture === 'nod'
        ? Math.sin(t * 6.5) * 0.16
        : speaking
          ? Math.sin(t * 7.2 + phase) * (0.04 + energy * 0.11)
          : Math.sin(t * 2.8 + phase) * 0.04;
    const headTilt =
      expression === 'confused'
        ? 0.18
        : expression === 'smug'
          ? -0.10
          : Math.sin(t * 2.3 + phase) * 0.05;
    headPivot.rotation.set(nod, lookYaw, headTilt);

    // Blinking every ~3.4s cleanly.
    const blinkCycle = (t + phase * 1.1) % 3.4;
    const isBlinking = blinkCycle > 3.24;
    const lidBase = expression === 'smug' ? -0.42 : expression === 'shocked' ? -1.35 : -0.98;
    const lidAngle = isBlinking ? 0.05 : lidBase;

    for (const eye of eyes) {
      eye.upperLid.rotation.x = lidAngle;
      eye.irisGroup.position.x = THREE.MathUtils.clamp(partnerLookX * 0.018, -0.02, 0.02);
      const scalePupil = expression === 'shocked' ? 0.85 : 1.0;
      eye.irisGroup.scale.setScalar(scalePupil);
    }

    // Eyebrows emotion.
    for (const b of brows) {
      let dy = 0;
      let rot = 0;
      if (expression === 'shocked' || (speaking && energy > 0.65)) {
        dy = 0.042;
        rot = b.side * -0.14;
      } else if (expression === 'angry') {
        dy = -0.028;
        rot = b.side * 0.28;
      } else if (expression === 'smug') {
        dy = b.side > 0 ? 0.032 : -0.012;
        rot = b.side > 0 ? -0.16 : 0.06;
      } else if (expression === 'confused') {
        dy = b.side < 0 ? 0.03 : -0.015;
        rot = b.side < 0 ? 0.12 : -0.18;
      } else if (expression === 'laughing') {
        dy = 0.024;
        rot = b.side * -0.1;
      }
      b.mesh.position.y = b.baseY + dy + jaw * 0.012;
      b.mesh.rotation.z = Math.PI / 2 + rot;
    }

    // Audio-driven stylized 3D mouth morph.
    const activeJaw = speaking ? jaw : 0.0;
    const activeWide = speaking ? wide : 0.25;
    const openY = 0.12 + activeJaw * 1.05 + (expression === 'shocked' ? 0.35 : 0);
    const widthX =
      expression === 'laughing'
        ? 1.38
        : expression === 'whispering'
          ? 0.65
          : 0.88 + activeWide * 0.48 - activeJaw * 0.14;

    const isMostlyClosed = activeJaw < 0.12 && expression !== 'shocked';
    cavity.visible = !isMostlyClosed;
    cavity.scale.set(1.05 * widthX, Math.max(0.16, openY * 0.9), 0.28);

    smileCurve.visible = isMostlyClosed;
    smileCurve.scale.set(widthX, expression === 'laughing' ? 1.25 : 0.9, 1);

    teeth.visible = !isMostlyClosed && (activeJaw > 0.22 || expression === 'laughing');
    teeth.position.y = 0.018 + openY * 0.014;
    tongue.visible = !isMostlyClosed && activeJaw > 0.30;
    tongue.position.y = -0.016 - openY * 0.018;

    // Expressive arm gestures.
    if (!speaking) {
      leftArm.shoulder.rotation.set(-0.22, 0, 0.14 + Math.sin(t * 1.8) * 0.03);
      leftArm.elbow.rotation.set(-0.55, 0, 0);
      rightArm.shoulder.rotation.set(-0.22, 0, -0.14 - Math.sin(t * 1.8) * 0.03);
      rightArm.elbow.rotation.set(-0.55, 0, 0);
    } else if (gesture === 'shrug') {
      leftArm.shoulder.rotation.set(-0.55, 0.2, 0.62);
      leftArm.elbow.rotation.set(-1.1, 0, -0.35);
      rightArm.shoulder.rotation.set(-0.55, -0.2, -0.62);
      rightArm.elbow.rotation.set(-1.1, 0, 0.35);
    } else if (gesture === 'point') {
      const wave = Math.sin(t * 7.5) * 0.14;
      rightArm.shoulder.rotation.set(-1.25 + wave, -0.2, -0.18);
      rightArm.elbow.rotation.set(-0.15, 0, 0);
      leftArm.shoulder.rotation.set(-0.3, 0, 0.18);
      leftArm.elbow.rotation.set(-0.6, 0, 0);
    } else if (gesture === 'facepalm') {
      rightArm.shoulder.rotation.set(-1.48, 0.35, 0.42);
      rightArm.elbow.rotation.set(-1.55, 0, 0.35);
      leftArm.shoulder.rotation.set(-0.3, 0, 0.16);
      leftArm.elbow.rotation.set(-0.55, 0, 0);
    } else if (gesture === 'table_slam') {
      const slam = Math.max(0, Math.sin(t * 8.0)) * 0.48;
      leftArm.shoulder.rotation.set(-0.7 - slam, 0, 0.22);
      leftArm.elbow.rotation.set(-0.8, 0, 0);
      rightArm.shoulder.rotation.set(-0.7 - slam, 0, -0.22);
      rightArm.elbow.rotation.set(-0.8, 0, 0);
    } else {
      // Natural lively conversational hand talk synced loosely with speech energy.
      const beat = Math.sin(t * 7.8 + phase) * (0.14 + energy * 0.32);
      const alt = Math.cos(t * 6.1 + phase) * (0.12 + energy * 0.26);
      leftArm.shoulder.rotation.set(-0.55 + beat, 0.12, 0.22 + Math.abs(beat) * 0.25);
      leftArm.elbow.rotation.set(-0.92 + alt * 0.35, 0, 0);
      rightArm.shoulder.rotation.set(-0.58 - alt, -0.12, -0.22 - Math.abs(alt) * 0.25);
      rightArm.elbow.rotation.set(-0.95 + beat * 0.35, 0, 0);
    }
  }

  return { root, headPivot, update };
}
