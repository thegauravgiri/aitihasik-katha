import * as THREE from 'three';

export function buildStudioEnvMap(renderer, palette = {}) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color('#0c111e');

  const panelGeo = new THREE.PlaneGeometry(6, 4);
  const warmMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(palette.accent_primary || '#ffb347').multiplyScalar(1.8),
    side: THREE.DoubleSide,
  });
  const coolMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(palette.accent_secondary || '#38bdf8').multiplyScalar(1.6),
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
    opacity: 0.36,
    roughness: 0.08,
    clearcoat: 1.0,
  });
  const teaMat = new THREE.MeshStandardMaterial({
    color: 0xb45309,
    emissive: 0x3b1702,
    roughness: 0.25,
  });
  const glass = new THREE.Mesh(new THREE.CylinderGeometry(0.068, 0.052, 0.14, 18), glassMat);
  glass.position.y = 0.07;
  glass.castShadow = true;
  g.add(glass);

  const tea = new THREE.Mesh(new THREE.CylinderGeometry(0.060, 0.048, 0.095, 16), teaMat);
  tea.position.y = 0.052;
  g.add(tea);

  const saucer = new THREE.Mesh(
    new THREE.CylinderGeometry(0.095, 0.065, 0.018, 18),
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

  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.09, 0.025, 18), metal);
  g.add(base);
  const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.018, 0.28, 12), metal);
  stand.position.y = 0.14;
  g.add(stand);

  const head = new THREE.Group();
  head.position.set(tiltDir * 0.03, 0.31, 0);
  head.rotation.z = tiltDir * -0.45;

  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.042, 0.09, 8, 14), meshMat);
  head.add(body);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.044, 0.008, 8, 20), glow);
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
  const bowl = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.045, 0.055, 16), brass);
  bowl.position.y = 0.028;
  g.add(bowl);

  const flameMat = new THREE.MeshBasicMaterial({ color: 0xffd166 });
  const flame = new THREE.Mesh(new THREE.ConeGeometry(0.025, 0.08, 10), flameMat);
  flame.position.set(0, 0.09, 0.035);
  g.add(flame);

  const glowLight = new THREE.PointLight(0xff9f1c, 2.2, 3.2, 1.8);
  glowLight.position.set(0, 0.15, 0.04);
  g.add(glowLight);

  return { group: g, flame, glowLight };
}

export function buildEnvironment(envType, scene, palette = {}) {
  const envGroup = new THREE.Group();
  scene.add(envGroup);

  const fogHex = palette.fog_color || '#0a0f1d';
  scene.background = new THREE.Color(fogHex);
  scene.fog = new THREE.FogExp2(fogHex, 0.075);

  const tableY = 0.42;
  const wallMat = new THREE.MeshStandardMaterial({ color: 0x161925, roughness: 0.88, metalness: 0.05 });

  // Ground floor & shared table/counter in front of characters.
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(24, 24),
    new THREE.MeshStandardMaterial({ color: 0x0e111a, roughness: 0.9 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.25;
  floor.receiveShadow = true;
  envGroup.add(floor);

  const backWall = new THREE.Mesh(new THREE.BoxGeometry(14, 9, 0.4), wallMat);
  backWall.position.set(0, 2.5, -2.6);
  backWall.receiveShadow = true;
  envGroup.add(backWall);

  const deskColor =
    envType === 'chiya_pasal'
      ? 0x4a2c18
      : envType === 'durbar_courtyard'
        ? 0x3b2316
        : 0x1a1e2a;
  const desk = new THREE.Mesh(
    new THREE.BoxGeometry(3.8, 0.14, 1.35),
    new THREE.MeshStandardMaterial({ color: deskColor, roughness: 0.58, metalness: 0.08 })
  );
  desk.position.set(0, tableY, 0.55);
  desk.receiveShadow = true;
  desk.castShadow = true;
  envGroup.add(desk);

  const updaters = [];

  if (envType === 'chiya_pasal') {
    // Cozy warm Kathmandu tea stall table + steamed tea glasses + bokeh string bulbs.
    envGroup.add(makeTeaCup(-0.42, tableY + 0.07, 0.48));
    envGroup.add(makeTeaCup(0.45, tableY + 0.07, 0.46));

    // Hanging tungsten pendant bulb high in background frame.
    const cord = new THREE.Mesh(
      new THREE.CylinderGeometry(0.01, 0.01, 2.0, 8),
      new THREE.MeshBasicMaterial({ color: 0x111111 })
    );
    cord.position.set(0, 3.0, -0.5);
    envGroup.add(cord);

    const bulb = new THREE.Mesh(
      new THREE.SphereGeometry(0.11, 16, 14),
      new THREE.MeshBasicMaterial({ color: 0xffd27d })
    );
    bulb.position.set(0, 2.02, -0.5);
    envGroup.add(bulb);

    const warmSpot = new THREE.PointLight(0xffaa44, 4.5, 7, 1.5);
    warmSpot.position.set(0, 1.9, -0.3);
    envGroup.add(warmSpot);

    // Glowing bokeh warm street lights along the back wall.
    for (let i = -3; i <= 3; i++) {
      const bokeh = new THREE.Mesh(
        new THREE.SphereGeometry(0.08, 12, 10),
        new THREE.MeshBasicMaterial({ color: i % 2 === 0 ? 0xff9f1c : 0xffd166 })
      );
      bokeh.position.set(i * 0.72, 2.1 + Math.sin(i * 1.4) * 0.18, -2.3);
      envGroup.add(bokeh);
    }

    // Wooden shelves & tin tea jars in the background.
    const shelf = new THREE.Mesh(
      new THREE.BoxGeometry(3.6, 0.08, 0.35),
      new THREE.MeshStandardMaterial({ color: 0x3b2213, roughness: 0.75 })
    );
    shelf.position.set(0, 1.15, -2.25);
    envGroup.add(shelf);

    // Delicate radial-gradient steam wisps rising cleanly above chiya cups.
    const steamCanvas = document.createElement('canvas');
    steamCanvas.width = 64;
    steamCanvas.height = 64;
    const sctx = steamCanvas.getContext('2d');
    const grad = sctx.createRadialGradient(32, 32, 2, 32, 32, 30);
    grad.addColorStop(0, 'rgba(255, 245, 230, 0.55)');
    grad.addColorStop(0.5, 'rgba(255, 245, 230, 0.18)');
    grad.addColorStop(1, 'rgba(255, 245, 230, 0.0)');
    sctx.fillStyle = grad;
    sctx.fillRect(0, 0, 64, 64);
    const steamTex = new THREE.CanvasTexture(steamCanvas);

    const steams = [];
    for (let c = 0; c < 6; c++) {
      const mat = new THREE.SpriteMaterial({
        map: steamTex,
        transparent: true,
        opacity: 0.18,
        depthWrite: false,
      });
      const puff = new THREE.Sprite(mat);
      const cupX = c < 3 ? -0.45 : 0.45;
      envGroup.add(puff);
      steams.push({ mesh: puff, mat, baseX: cupX, offset: (c % 3) * 0.33 });
    }
    updaters.push((t) => {
      for (const s of steams) {
        const cycle = (t * 0.52 + s.offset) % 1.0;
        s.mesh.position.set(
          s.baseX + Math.sin(t * 2.4 + s.offset * 6) * 0.028,
          tableY + 0.19 + cycle * 0.32,
          0.47 + Math.cos(t * 1.8) * 0.015
        );
        const size = 0.06 + cycle * 0.09;
        s.mesh.scale.set(size, size * 1.25, 1);
        s.mat.opacity = 0.20 * (1.0 - cycle);
      }
    });
  } else if (envType === 'podcast_studio') {
    envGroup.add(makeStudioMic(-0.35, tableY + 0.07, 0.32, 1, palette.accent_primary || '#ff9e2c'));
    envGroup.add(makeStudioMic(0.35, tableY + 0.07, 0.32, -1, palette.accent_secondary || '#38bdf8'));

    // Acoustic dark panels + dual vertical neon bars.
    for (const [x, color] of [
      [-1.35, palette.accent_primary || '#ff9e2c'],
      [1.35, palette.accent_secondary || '#38bdf8'],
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
    const pillarMat = new THREE.MeshStandardMaterial({ color: 0x3b1f14, roughness: 0.78 });
    for (const x of [-1.45, 1.45]) {
      const p = new THREE.Mesh(new THREE.BoxGeometry(0.28, 3.8, 0.28), pillarMat);
      p.position.set(x, 1.6, -1.6);
      p.castShadow = true;
      envGroup.add(p);
    }
    // Traditional carved Newari arched lattice accent behind them.
    const lattice = new THREE.Mesh(
      new THREE.TorusGeometry(0.75, 0.06, 10, 28, Math.PI),
      new THREE.MeshStandardMaterial({ color: 0x542c1a, roughness: 0.7 })
    );
    lattice.position.set(0, 1.55, -2.32);
    envGroup.add(lattice);

    const lampL = makeDiyoLamp(-0.55, tableY + 0.07, 0.44);
    const lampR = makeDiyoLamp(0.55, tableY + 0.07, 0.44);
    envGroup.add(lampL.group, lampR.group);
    updaters.push((t) => {
      for (const [idx, lamp] of [lampL, lampR].entries()) {
        const flicker = 1.0 + Math.sin(t * 13 + idx * 2) * 0.14 + Math.cos(t * 21) * 0.08;
        lamp.flame.scale.set(1, flicker, 1);
        lamp.glowLight.intensity = 2.0 * flicker;
      }
    });
  } else if (envType === 'night_runway') {
    // Stylized runway strip & distant twin-engine plane silhouette.
    for (let i = 0; i < 6; i++) {
      for (const side of [-1.1, 1.1]) {
        const marker = new THREE.Mesh(
          new THREE.SphereGeometry(0.05, 8, 8),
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
    // Dramatic stage spotlight ring.
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.15, 0.035, 12, 48),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(palette.accent_primary || '#ff9e2c') })
    );
    ring.position.set(0, 1.55, -2.35);
    envGroup.add(ring);
  }

  // Ambient floating luminous dust particles across all presets for cinematic depth.
  const moteGeo = new THREE.SphereGeometry(0.015, 6, 6);
  const moteMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(palette.accent_secondary || '#ffd166'),
    transparent: true,
    opacity: 0.45,
  });
  const motes = [];
  for (let i = 0; i < 20; i++) {
    const m = new THREE.Mesh(moteGeo, moteMat);
    envGroup.add(m);
    motes.push({
      mesh: m,
      x: ((i * 73) % 100) / 100 * 3.2 - 1.6,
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
