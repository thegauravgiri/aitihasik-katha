import * as THREE from 'three';

function makeWoodTexture(baseHex = '#52301b', grainHex = '#381e0e') {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 256, 256);

  // Warm plank seams and horizontal wood grain lines.
  for (let y = 0; y < 256; y += 64) {
    ctx.fillStyle = 'rgba(0,0,0,0.28)';
    ctx.fillRect(0, y, 256, 3);
  }
  ctx.strokeStyle = grainHex;
  ctx.lineWidth = 1.5;
  for (let i = 0; i < 42; i++) {
    ctx.globalAlpha = 0.16 + ((i * 7) % 10) * 0.02;
    const y0 = (i * 6.1) % 256;
    ctx.beginPath();
    ctx.moveTo(0, y0);
    ctx.bezierCurveTo(85, y0 + Math.sin(i) * 5, 170, y0 - Math.cos(i) * 5, 256, y0);
    ctx.stroke();
  }
  ctx.globalAlpha = 1.0;

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2, 1);
  return tex;
}

function makeMoodyWallTexture(baseHex = '#1c1f2c', trimHex = '#2a221d') {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');

  const grad = ctx.createRadialGradient(128, 128, 25, 128, 128, 175);
  grad.addColorStop(0, trimHex);
  grad.addColorStop(1, baseHex);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);

  // Subtle vertical wood/brick paneling pattern.
  ctx.fillStyle = 'rgba(255,255,255,0.03)';
  for (let x = 0; x < 256; x += 32) {
    ctx.fillRect(x, 0, 2, 256);
  }
  ctx.fillStyle = 'rgba(0,0,0,0.16)';
  for (let y = 0; y < 256; y += 64) {
    ctx.fillRect(0, y, 256, 2);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(3, 2);
  return tex;
}

function makeSoftGlowTexture(rgbaInner = 'rgba(255, 200, 110, 0.95)', rgbaMid = 'rgba(255, 165, 60, 0.35)') {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createRadialGradient(64, 64, 4, 64, 64, 60);
  grad.addColorStop(0, rgbaInner);
  grad.addColorStop(0.35, rgbaMid);
  grad.addColorStop(1, 'rgba(255, 150, 50, 0.0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function buildStudioEnvMap(renderer, palette = {}) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color('#0c111e');

  const panelGeo = new THREE.PlaneGeometry(6, 4);
  const warmMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(palette.accent_primary || '#ffb347').multiplyScalar(1.6),
    side: THREE.DoubleSide,
  });
  const coolMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(palette.accent_secondary || '#38bdf8').multiplyScalar(1.4),
    side: THREE.DoubleSide,
  });

  const warmPanel = new THREE.Mesh(panelGeo, warmMat);
  warmPanel.position.set(-5, 4, 4);
  warmPanel.lookAt(0, 1, 0);
  envScene.add(warmPanel);

  const coolPanel = new THREE.Mesh(panelGeo, coolMat);
  coolPanel.position.set(5, 3, -4);
  coolPanel.lookAt(0, 1, 0);
  envScene.add(coolPanel);

  const topPanel = new THREE.Mesh(
    new THREE.PlaneGeometry(8, 8),
    new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide })
  );
  topPanel.position.set(0, 7, 0);
  topPanel.rotation.x = Math.PI / 2;
  envScene.add(topPanel);

  const rt = pmrem.fromScene(envScene, 0.04);
  pmrem.dispose();
  return rt.texture;
}

function makeTeaCup(x, y, z) {
  const g = new THREE.Group();
  g.position.set(x, y, z);

  const glassMat = new THREE.MeshPhysicalMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.34,
    roughness: 0.08,
    clearcoat: 1.0,
  });
  const teaMat = new THREE.MeshStandardMaterial({
    color: 0xb45309,
    emissive: 0x3b1702,
    roughness: 0.25,
  });
  const glass = new THREE.Mesh(new THREE.CylinderGeometry(0.064, 0.048, 0.125, 20), glassMat);
  glass.position.y = 0.068;
  glass.castShadow = true;
  g.add(glass);

  const rim = new THREE.Mesh(
    new THREE.TorusGeometry(0.064, 0.004, 8, 20),
    new THREE.MeshBasicMaterial({ color: 0xfff8eb, transparent: true, opacity: 0.5 })
  );
  rim.rotation.x = Math.PI / 2;
  rim.position.y = 0.13;
  g.add(rim);

  const tea = new THREE.Mesh(new THREE.CylinderGeometry(0.056, 0.044, 0.085, 18), teaMat);
  tea.position.y = 0.050;
  g.add(tea);

  const saucer = new THREE.Mesh(
    new THREE.CylinderGeometry(0.090, 0.062, 0.016, 20),
    new THREE.MeshStandardMaterial({ color: 0x262932, roughness: 0.4 })
  );
  g.add(saucer);
  return g;
}

function makeStudioMic(x, y, z, tiltDir = 1, accentHex = '#38bdf8') {
  const g = new THREE.Group();
  g.position.set(x, y, z);
  const metal = new THREE.MeshStandardMaterial({ color: 0x1f2430, roughness: 0.32, metalness: 0.78 });
  const meshMat = new THREE.MeshStandardMaterial({ color: 0x525866, roughness: 0.45, metalness: 0.65 });
  const glow = new THREE.MeshStandardMaterial({
    color: new THREE.Color(accentHex),
    emissive: new THREE.Color(accentHex),
    emissiveIntensity: 1.1,
  });

  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.022, 18), metal);
  g.add(base);
  const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.016, 0.24, 12), metal);
  stand.position.y = 0.12;
  g.add(stand);

  const head = new THREE.Group();
  head.position.set(tiltDir * 0.03, 0.27, 0);
  head.rotation.z = tiltDir * -0.45;

  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.040, 0.085, 8, 14), meshMat);
  head.add(body);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.042, 0.008, 8, 20), glow);
  ring.rotation.x = Math.PI / 2;
  ring.position.y = -0.025;
  head.add(ring);

  g.add(head);
  return g;
}

function makeDiyoLamp(x, y, z) {
  const g = new THREE.Group();
  g.position.set(x, y, z);
  const brass = new THREE.MeshStandardMaterial({ color: 0xd99b26, roughness: 0.28, metalness: 0.86 });
  const bowl = new THREE.Mesh(new THREE.CylinderGeometry(0.080, 0.042, 0.050, 16), brass);
  bowl.position.y = 0.025;
  g.add(bowl);

  const flameMat = new THREE.MeshBasicMaterial({ color: 0xffd166 });
  const flame = new THREE.Mesh(new THREE.ConeGeometry(0.024, 0.075, 10), flameMat);
  flame.position.set(0, 0.085, 0.032);
  g.add(flame);

  const glowLight = new THREE.PointLight(0xff9f1c, 2.2, 3.2, 1.8);
  glowLight.position.set(0, 0.14, 0.04);
  g.add(glowLight);

  return { group: g, flame, glowLight };
}

export function buildEnvironment(envType, scene, palette = {}) {
  const envGroup = new THREE.Group();
  scene.add(envGroup);

  const fogHex = palette.fog_color || '#0c101b';
  scene.background = new THREE.Color(fogHex);
  scene.fog = new THREE.FogExp2(fogHex, 0.065);

  const tableCenterY = 0.25;
  const tableTopY = tableCenterY + 0.055; // 0.305 — arms stay safely above!

  const wallTex =
    envType === 'chiya_pasal'
      ? makeMoodyWallTexture('#181312', '#2c1f17')
      : envType === 'durbar_courtyard'
        ? makeMoodyWallTexture('#1e1410', '#382117')
        : makeMoodyWallTexture('#121624', '#1d2438');
  const wallMat = new THREE.MeshStandardMaterial({ map: wallTex, roughness: 0.86, metalness: 0.04 });

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(24, 24),
    new THREE.MeshStandardMaterial({ color: 0x0d1018, roughness: 0.9 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.25;
  floor.receiveShadow = true;
  envGroup.add(floor);

  const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 10, 0.4), wallMat);
  backWall.position.set(0, 2.5, -2.6);
  backWall.receiveShadow = true;
  envGroup.add(backWall);

  const woodTex = makeWoodTexture(
    envType === 'durbar_courtyard' ? '#4a2916' : '#5c361d',
    '#2e180b'
  );
  const deskMat =
    envType === 'podcast_studio' || envType === 'night_runway'
      ? new THREE.MeshStandardMaterial({ color: 0x1a1e2a, roughness: 0.48, metalness: 0.15 })
      : new THREE.MeshStandardMaterial({ map: woodTex, roughness: 0.62, metalness: 0.06 });

  const desk = new THREE.Mesh(new THREE.BoxGeometry(4.4, 0.11, 1.35), deskMat);
  desk.position.set(0, tableCenterY, 0.48);
  desk.receiveShadow = true;
  desk.castShadow = true;
  envGroup.add(desk);

  const updaters = [];

  if (envType === 'chiya_pasal') {
    envGroup.add(makeTeaCup(-0.46, tableTopY, 0.48));
    envGroup.add(makeTeaCup(0.46, tableTopY, 0.48));

    // Small ceramic plate with 2 golden biscuits/cookies in center for authentic chiya pasal vibe.
    const plate = new THREE.Mesh(
      new THREE.CylinderGeometry(0.11, 0.08, 0.014, 20),
      new THREE.MeshStandardMaterial({ color: 0xd9cbb8, roughness: 0.35 })
    );
    plate.position.set(0.0, tableTopY + 0.007, 0.46);
    envGroup.add(plate);

    const biscuitMat = new THREE.MeshStandardMaterial({ color: 0xc88a42, roughness: 0.72 });
    for (const [bx, bz, rot] of [[-0.028, 0.44, 0.2], [0.028, 0.48, -0.35]]) {
      const b = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.034, 0.014, 14), biscuitMat);
      b.position.set(bx, tableTopY + 0.021, bz);
      b.rotation.z = rot * 0.25;
      envGroup.add(b);
    }

    // Metallic industrial pendant lamp shade + warm glowing bulb high in background.
    const cord = new THREE.Mesh(
      new THREE.CylinderGeometry(0.01, 0.01, 2.0, 8),
      new THREE.MeshBasicMaterial({ color: 0x111111 })
    );
    cord.position.set(0, 3.05, -0.7);
    envGroup.add(cord);

    const shade = new THREE.Mesh(
      new THREE.ConeGeometry(0.22, 0.16, 20, 1, true),
      new THREE.MeshStandardMaterial({ color: 0x242834, roughness: 0.4, metalness: 0.65, side: THREE.DoubleSide })
    );
    shade.position.set(0, 2.06, -0.7);
    envGroup.add(shade);

    const bulb = new THREE.Mesh(
      new THREE.SphereGeometry(0.065, 14, 12),
      new THREE.MeshBasicMaterial({ color: 0xffe19c })
    );
    bulb.position.set(0, 1.98, -0.7);
    envGroup.add(bulb);

    const warmSpot = new THREE.PointLight(0xffaa44, 4.2, 7.5, 1.5);
    warmSpot.position.set(0, 1.88, -0.6);
    envGroup.add(warmSpot);

    // Soft feathered glowing bokeh street lanterns (no hard-edged flat yellow circles!).
    const bokehTex = makeSoftGlowTexture('rgba(255, 224, 150, 0.95)', 'rgba(255, 158, 44, 0.38)');
    for (let i = -3; i <= 3; i++) {
      const spriteMat = new THREE.SpriteMaterial({
        map: bokehTex,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      });
      const glow = new THREE.Sprite(spriteMat);
      glow.position.set(i * 0.78, 2.05 + Math.sin(i * 1.4) * 0.18, -2.25);
      const sz = i % 2 === 0 ? 0.52 : 0.36;
      glow.scale.set(sz, sz, 1);
      envGroup.add(glow);
    }

    // Wooden shelves & spice/tea jars in background.
    const shelf = new THREE.Mesh(
      new THREE.BoxGeometry(4.2, 0.07, 0.35),
      new THREE.MeshStandardMaterial({ map: woodTex, roughness: 0.75 })
    );
    shelf.position.set(0, 1.15, -2.25);
    envGroup.add(shelf);

    for (const jx of [-1.25, -0.95, 0.95, 1.25]) {
      const jar = new THREE.Mesh(
        new THREE.CylinderGeometry(0.07, 0.07, 0.18, 14),
        new THREE.MeshStandardMaterial({ color: 0x8b4513, roughness: 0.5 })
      );
      jar.position.set(jx, 1.27, -2.22);
      envGroup.add(jar);
    }

    // Delicate radial-gradient steam wisps rising gently above chiya cups.
    const steamTex = makeSoftGlowTexture('rgba(255, 245, 230, 0.52)', 'rgba(255, 245, 230, 0.16)');
    const steams = [];
    for (let c = 0; c < 6; c++) {
      const mat = new THREE.SpriteMaterial({
        map: steamTex,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
      });
      const puff = new THREE.Sprite(mat);
      const cupX = c < 3 ? -0.46 : 0.46;
      envGroup.add(puff);
      steams.push({ mesh: puff, mat, baseX: cupX, offset: (c % 3) * 0.33 });
    }
    updaters.push((t) => {
      for (const s of steams) {
        const cycle = (t * 0.52 + s.offset) % 1.0;
        s.mesh.position.set(
          s.baseX + Math.sin(t * 2.4 + s.offset * 6) * 0.025,
          tableTopY + 0.14 + cycle * 0.28,
          0.48 + Math.cos(t * 1.8) * 0.015
        );
        const size = 0.055 + cycle * 0.085;
        s.mesh.scale.set(size, size * 1.25, 1);
        s.mat.opacity = 0.18 * (1.0 - cycle);
      }
    });
  } else if (envType === 'podcast_studio') {
    envGroup.add(makeStudioMic(-0.36, tableTopY, 0.34, 1, palette.accent_primary || '#ff9e2c'));
    envGroup.add(makeStudioMic(0.36, tableTopY, 0.34, -1, palette.accent_secondary || '#38bdf8'));

    for (const [x, color] of [
      [-1.45, palette.accent_primary || '#ff9e2c'],
      [1.45, palette.accent_secondary || '#38bdf8'],
    ]) {
      const neon = new THREE.Mesh(
        new THREE.BoxGeometry(0.08, 3.4, 0.08),
        new THREE.MeshBasicMaterial({ color: new THREE.Color(color) })
      );
      neon.position.set(x, 1.7, -2.3);
      envGroup.add(neon);

      const nLight = new THREE.PointLight(color, 3.2, 5.5, 1.6);
      nLight.position.set(x, 1.6, -1.5);
      envGroup.add(nLight);
    }
  } else if (envType === 'durbar_courtyard') {
    const pillarMat = new THREE.MeshStandardMaterial({ map: woodTex, roughness: 0.78 });
    for (const x of [-1.55, 1.55]) {
      const p = new THREE.Mesh(new THREE.BoxGeometry(0.28, 3.8, 0.28), pillarMat);
      p.position.set(x, 1.6, -1.6);
      p.castShadow = true;
      envGroup.add(p);
    }
    const lattice = new THREE.Mesh(
      new THREE.TorusGeometry(0.75, 0.06, 10, 28, Math.PI),
      pillarMat
    );
    lattice.position.set(0, 1.55, -2.32);
    envGroup.add(lattice);

    const lampL = makeDiyoLamp(-0.48, tableTopY, 0.44);
    const lampR = makeDiyoLamp(0.48, tableTopY, 0.44);
    envGroup.add(lampL.group, lampR.group);
    updaters.push((t) => {
      for (const [idx, lamp] of [lampL, lampR].entries()) {
        const flicker = 1.0 + Math.sin(t * 13 + idx * 2) * 0.14 + Math.cos(t * 21) * 0.08;
        lamp.flame.scale.set(1, flicker, 1);
        lamp.glowLight.intensity = 2.0 * flicker;
      }
    });
  } else if (envType === 'night_runway') {
    for (let i = 0; i < 6; i++) {
      for (const side of [-1.1, 1.1]) {
        const marker = new THREE.Mesh(
          new THREE.SphereGeometry(0.045, 8, 8),
          new THREE.MeshBasicMaterial({ color: i % 2 === 0 ? 0x38bdf8 : 0xffbe0b })
        );
        marker.position.set(side, 0.1 + i * 0.05, -0.6 - i * 0.35);
        envGroup.add(marker);
      }
    }
    const planeMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.35, metalness: 0.6 });
    const fuselage = new THREE.Mesh(new THREE.CapsuleGeometry(0.14, 0.8, 8, 14), planeMat);
    fuselage.rotation.z = Math.PI / 2;
    fuselage.rotation.y = 0.28;
    fuselage.position.set(0.2, 1.75, -1.9);
    envGroup.add(fuselage);

    const wing = new THREE.Mesh(new THREE.BoxGeometry(0.25, 0.03, 1.25), planeMat);
    wing.rotation.y = 0.28;
    wing.position.set(0.2, 1.76, -1.9);
    envGroup.add(wing);
  } else {
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.15, 0.035, 12, 48),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(palette.accent_primary || '#ff9e2c') })
    );
    ring.position.set(0, 1.55, -2.35);
    envGroup.add(ring);
  }

  // Subtle glowing atmospheric dust motes.
  const moteTex = makeSoftGlowTexture('rgba(255, 232, 180, 0.85)', 'rgba(120, 200, 255, 0.25)');
  const motes = [];
  for (let i = 0; i < 16; i++) {
    const mat = new THREE.SpriteMaterial({ map: moteTex, transparent: true, opacity: 0.35, depthWrite: false });
    const m = new THREE.Sprite(mat);
    m.scale.setScalar(0.055);
    envGroup.add(m);
    motes.push({
      mesh: m,
      x: ((i * 73) % 100) / 100 * 3.4 - 1.7,
      y: ((i * 41) % 100) / 100 * 2.2 + 0.5,
      z: -1.8 + ((i * 29) % 100) / 100 * 1.8,
      speed: 0.4 + (i % 5) * 0.14,
    });
  }
  updaters.push((t) => {
    for (let i = 0; i < motes.length; i++) {
      const d = motes[i];
      d.mesh.position.set(
        d.x + Math.sin(t * d.speed + i) * 0.12,
        d.y + Math.cos(t * d.speed * 0.8 + i) * 0.10,
        d.z
      );
    }
  });

  return {
    update(t) {
      for (const fn of updaters) fn(t);
    },
  };
}
