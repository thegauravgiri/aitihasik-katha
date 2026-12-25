import * as THREE from 'three';
import { createCharacterRig } from './characters.js';
import { buildStudioEnvMap } from './environments.js';

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function easeOut(t) {
  const x = clamp(t, 0, 1);
  return 1 - Math.pow(1 - x, 3);
}

function easeInOut(t) {
  const x = clamp(t, 0, 1);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

function easeOutBack(t) {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  const x = clamp(t, 0, 1);
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0 || 1), 0, 1);
  return t * t * (3 - 2 * t);
}

const _sharedTextures = new Map();

function _getNoiseTexture(kind) {
  if (_sharedTextures.has(kind)) return _sharedTextures.get(kind);
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d');

  if (kind === 'shadow') {
    const grad = ctx.createRadialGradient(64, 64, 4, 64, 64, 60);
    grad.addColorStop(0, 'rgba(5, 8, 16, 0.55)');
    grad.addColorStop(0.55, 'rgba(5, 8, 16, 0.25)');
    grad.addColorStop(1, 'rgba(5, 8, 16, 0.0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 128, 128);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.userData.kitShared = true;
    _sharedTextures.set(kind, tex);
    return tex;
  }

  ctx.fillStyle = '#dcdcdc';
  ctx.fillRect(0, 0, 128, 128);
  if (kind === 'wood') {
    for (let y = 0; y < 128; y += 8) {
      ctx.fillStyle = y % 16 === 0 ? 'rgba(0,0,0,0.16)' : 'rgba(255,255,255,0.06)';
      ctx.fillRect(0, y, 128, 3);
    }
  } else if (kind === 'marble') {
    ctx.fillStyle = '#e2e8f0';
    ctx.fillRect(0, 0, 128, 128);
    for (let y = 0; y < 128; y += 32) {
      for (let x = 0; x < 128; x += 32) {
        const alt = ((x + y) / 32) % 2 === 0;
        ctx.fillStyle = alt ? '#f1f5f9' : '#cbd5e1';
        ctx.fillRect(x + 1, y + 1, 30, 30);
      }
    }
  } else if (kind === 'cobble' || kind === 'stone' || kind === 'brick') {
    for (let y = 0; y < 128; y += 16) {
      const off = (y / 16) % 2 === 0 ? 0 : 12;
      for (let x = -16; x < 128; x += 24) {
        if (kind === 'brick') {
          ctx.fillStyle = (x + y) % 3 === 0 ? '#b91c1c' : '#c2410c';
        } else {
          ctx.fillStyle = (x + y) % 3 === 0 ? '#c4c4c4' : '#ececec';
        }
        ctx.fillRect(x + off + 1, y + 1, 21, 13);
      }
    }
  } else {
    for (let i = 0; i < 220; i++) {
      const x = (i * 53) % 128;
      const y = (i * 97) % 128;
      ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
      ctx.fillRect(x, y, 3, 3);
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  const rep = kind === 'cobble' || kind === 'brick' || kind === 'marble' ? 6 : 2;
  tex.repeat.set(rep, rep);
  tex.userData.kitShared = true;
  _sharedTextures.set(kind, tex);
  return tex;
}

function makeShadowDisc(rx = 0.4, rz = 0.4) {
  const matDisc = new THREE.MeshBasicMaterial({
    map: _getNoiseTexture('shadow'),
    transparent: true,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.CircleGeometry(1, 24), matDisc);
  mesh.rotation.x = -Math.PI / 2;
  mesh.scale.set(rx, rz, 1);
  mesh.position.y = 0.015;
  mesh.userData.noCollide = true;
  return mesh;
}

function mat(color = '#cbd5e1', kind = 'clay') {
  const c = new THREE.Color(color);
  switch (kind) {
    case 'metal':
      return new THREE.MeshStandardMaterial({ color: c, roughness: 0.28, metalness: 0.72 });
    case 'chrome':
      return new THREE.MeshStandardMaterial({ color: c, roughness: 0.14, metalness: 0.92 });
    case 'gold':
      return new THREE.MeshStandardMaterial({
        color: c,
        roughness: 0.22,
        metalness: 0.85,
        emissive: c.clone().multiplyScalar(0.12),
      });
    case 'wood':
      return new THREE.MeshStandardMaterial({ map: _getNoiseTexture('wood'), color: c, roughness: 0.72, metalness: 0.04 });
    case 'cobble':
      return new THREE.MeshStandardMaterial({ map: _getNoiseTexture('cobble'), color: c, roughness: 0.85, metalness: 0.03 });
    case 'brick':
      return new THREE.MeshStandardMaterial({ map: _getNoiseTexture('brick'), color: c, roughness: 0.78, metalness: 0.04 });
    case 'marble':
      return new THREE.MeshStandardMaterial({ map: _getNoiseTexture('marble'), color: c, roughness: 0.22, metalness: 0.06 });
    case 'stone':
    case 'dirt':
    case 'grass':
    case 'asphalt':
      return new THREE.MeshStandardMaterial({
        map: _getNoiseTexture(kind === 'stone' ? 'stone' : 'grain'),
        color: c,
        roughness: kind === 'asphalt' ? 0.88 : 0.84,
        metalness: 0.02,
      });
    case 'snow':
      return new THREE.MeshStandardMaterial({ color: c, roughness: 0.6, metalness: 0.02, emissive: 0x0f172a });
    case 'glass':
      return new THREE.MeshPhysicalMaterial({
        color: c,
        roughness: 0.08,
        metalness: 0.05,
        transparent: true,
        opacity: 0.45,
        clearcoat: 1.0,
      });
    case 'emissive':
      return new THREE.MeshStandardMaterial({
        color: c,
        emissive: c,
        emissiveIntensity: 1.35,
        roughness: 0.25,
      });
    case 'clay':
    default:
      return new THREE.MeshPhysicalMaterial({
        color: c,
        roughness: 0.48,
        metalness: 0.04,
        clearcoat: 0.16,
        clearcoatRoughness: 0.38,
      });
  }
}

function makeActor(opts = {}) {
  const cfg = {
    id: opts.id || 'actor',
    name: opts.name || 'Character',
    side: 'center',
    skin_color: opts.skin_color || '#cf8e5c',
    hair_color: opts.hair_color || '#1c1917',
    hair_style: opts.hair_style || 'short',
    shirt_color: opts.shirt_color || '#e07a24',
    accent_color: opts.accent_color || '#f4d35e',
    hat: opts.hat || 'none',
    glasses: Boolean(opts.glasses),
    beard: Boolean(opts.beard),
  };

  const root = new THREE.Group();
  const rig = createCharacterRig(cfg);
  rig.root.position.y = 0.44;
  rig.root.scale.setScalar(0.88);
  root.add(rig.root);

  const pantsMat = mat(opts.pants_color || '#1e293b', 'clay');
  const bootMat = mat('#111827', 'clay');

  function makeLeg(sideX) {
    const hip = new THREE.Group();
    hip.position.set(sideX * 0.125, 0.46, 0);
    const thigh = new THREE.Mesh(new THREE.CapsuleGeometry(0.068, 0.22, 6, 12), pantsMat);
    thigh.position.set(0, -0.17, 0);
    thigh.castShadow = true;
    hip.add(thigh);

    const boot = new THREE.Mesh(new THREE.BoxGeometry(0.115, 0.085, 0.19), bootMat);
    boot.position.set(0, -0.415, 0.035);
    boot.castShadow = true;
    hip.add(boot);

    root.add(hip);
    return hip;
  }

  const leftLeg = makeLeg(-1);
  const rightLeg = makeLeg(1);
  const shadowDisc = makeShadowDisc(0.36, 0.28);
  root.add(shadowDisc);

  if (typeof opts.scale === 'number') {
    root.scale.setScalar(opts.scale);
  }

  function animate(t, anim = {}) {
    const walkAmp = clamp(anim.walk || 0, 0, 1);
    const carrySide = anim.carrySide || 0; // -1 = left of rig (hold inner/right pole), +1 = right of rig (hold inner/left pole)
    const carry = Boolean(anim.carry || carrySide !== 0);
    const drive = Boolean(anim.drive);
    const panic = Boolean(anim.panic);
    const celebrate = Boolean(anim.celebrate);

    let expression = anim.expression || 'neutral';
    let gesture = anim.gesture || 'talk';
    if (panic) {
      expression = 'shocked';
      gesture = 'table_slam';
    } else if (celebrate) {
      expression = 'laughing';
      gesture = 'point';
    } else if (drive) {
      gesture = 'lean_in';
    }

    rig.update(t, {
      speaking: Boolean(anim.speaking),
      jaw: anim.jaw ?? (anim.speaking ? 0.35 + Math.abs(Math.sin(t * 9)) * 0.45 : 0.0),
      wide: 0.25,
      energy: anim.speaking ? 0.55 : 0.2,
      expression,
      gesture,
      partnerLookX: anim.lookYaw || 0,
      turnBlend: 1.0,
    });

    if (drive) {
      leftLeg.visible = false;
      rightLeg.visible = false;
      rig.root.position.y = 0.0;
    } else {
      leftLeg.visible = true;
      rightLeg.visible = true;
      const phaseAngle = typeof anim.walkPhase === 'number' ? anim.walkPhase : t * (anim.walkSpeed || 6.8);
      const stride = Math.sin(phaseAngle) * 0.52 * walkAmp;
      const bounce = Math.abs(Math.sin(phaseAngle)) * 0.04 * walkAmp;
      leftLeg.rotation.x = stride;
      rightLeg.rotation.x = -stride;
      rig.root.position.y = 0.44 + bounce;
      leftLeg.position.y = 0.46 + bounce;
      rightLeg.position.y = 0.46 + bounce;
    }

    if (carry && rig.leftArm && rig.rightArm) {
      // Raise shoulder arm smoothly up to shoulder pole level without poking out awkwardly.
      if (carrySide < 0) {
        // Porter stands on left (x < 0): right arm braces the pole on right shoulder.
        rig.rightArm.shoulder.rotation.set(-1.15, 0.15, 0.22);
        rig.rightArm.elbow.rotation.set(-1.45, 0, 0);
        rig.leftArm.shoulder.rotation.set(0.25, 0, -0.18);
        rig.leftArm.elbow.rotation.set(-0.35, 0, 0);
      } else if (carrySide > 0) {
        // Porter stands on right (x > 0): left arm braces the pole on left shoulder.
        rig.leftArm.shoulder.rotation.set(-1.15, -0.15, -0.22);
        rig.leftArm.elbow.rotation.set(-1.45, 0, 0);
        rig.rightArm.shoulder.rotation.set(0.25, 0, 0.18);
        rig.rightArm.elbow.rotation.set(-0.35, 0, 0);
      } else {
        rig.leftArm.shoulder.rotation.set(-1.25, 0, -0.18);
        rig.leftArm.elbow.rotation.set(-1.30, 0, 0);
        rig.rightArm.shoulder.rotation.set(-1.25, 0, 0.18);
        rig.rightArm.elbow.rotation.set(-1.30, 0, 0);
      }
    } else if (drive && rig.leftArm && rig.rightArm) {
      const steer = Math.sin(t * 2.8) * 0.14;
      rig.leftArm.shoulder.rotation.set(-1.05, 0.15, -0.10);
      rig.leftArm.elbow.rotation.set(-0.55 + steer, 0, 0);
      rig.rightArm.shoulder.rotation.set(-1.05, -0.15, 0.10);
      rig.rightArm.elbow.rotation.set(-0.55 - steer, 0, 0);
    } else if (panic && rig.leftArm && rig.rightArm) {
      const flail = Math.sin(t * 13.0) * 0.30;
      rig.leftArm.shoulder.rotation.set(-2.45 + flail, 0, -0.38);
      rig.leftArm.elbow.rotation.set(-0.35, 0, 0);
      rig.rightArm.shoulder.rotation.set(-2.45 - flail, 0, 0.38);
      rig.rightArm.elbow.rotation.set(-0.35, 0, 0);
    } else if (celebrate && rig.leftArm && rig.rightArm) {
      const pump = Math.sin(t * 8.5) * 0.28;
      rig.leftArm.shoulder.rotation.set(-2.30 + pump, 0, -0.28);
      rig.rightArm.shoulder.rotation.set(-2.30 - pump, 0, 0.28);
    }
  }

  return {
    root,
    rig,
    leftLeg,
    rightLeg,
    shadowDisc,
    shoulderY: 0.96,
    height: 1.72,
    radius: 0.34,
    animate,
  };
}

function mountDoko(actor, contents = 'petrol_cans') {
  const doko = makeProp('doko_basket', { contents, noShadow: true });
  doko.scale.setScalar(0.86);
  doko.position.set(0, 0.42, -0.44);
  doko.rotation.x = -0.16;
  actor.rig.bodyPivot.add(doko);
  return doko;
}

function makeVehicle(type = 'vintage_car', opts = {}) {
  const root = new THREE.Group();
  const body = new THREE.Group();
  root.add(body);
  const wheels = [];
  const props = [];

  const bodyColor = opts.color || '#7f1d1d';
  const trimColor = opts.trimColor || '#fbbf24';
  const bodyMat = mat(bodyColor, 'metal');
  const trimMat = mat(trimColor, 'gold');
  const darkMat = mat('#1e293b', 'clay');
  const tireMat = mat('#111827', 'clay');
  const chromeMat = mat('#e2e8f0', 'chrome');
  const glassMat = mat('#bae6fd', 'glass');
  const lampMat = mat(opts.headlightsOn === false ? '#94a3b8' : '#fef08a', opts.headlightsOn === false ? 'glass' : 'emissive');
  const tailMat = mat('#ef4444', 'emissive');

  if (type === 'airplane') {
    const fuseMat = mat(opts.color || '#f8fafc', 'metal');
    const accentMat = mat(opts.trimColor || '#dc2626', 'metal');
    const fuselage = new THREE.Mesh(new THREE.CapsuleGeometry(0.42, 2.2, 8, 20), fuseMat);
    fuselage.rotation.x = Math.PI / 2;
    fuselage.position.y = 0.72;
    fuselage.castShadow = true;
    body.add(fuselage);

    const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.10, 2.1), accentMat);
    stripe.position.set(0, 0.72, 0);
    body.add(stripe);

    const wings = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.08, 0.72), fuseMat);
    wings.position.set(0, 0.68, 0.05);
    wings.castShadow = true;
    body.add(wings);

    const tailFin = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.68, 0.56), accentMat);
    tailFin.position.set(0, 1.15, -1.18);
    body.add(tailFin);

    const horizTail = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.06, 0.36), fuseMat);
    horizTail.position.set(0, 0.85, -1.18);
    body.add(horizTail);

    for (const sx of [-0.78, 0.78]) {
      const hub = new THREE.Group();
      hub.position.set(sx, 0.66, 0.45);
      const bladeA = new THREE.Mesh(new THREE.BoxGeometry(0.54, 0.06, 0.03), darkMat);
      const bladeB = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.54, 0.03), darkMat);
      hub.add(bladeA, bladeB);
      body.add(hub);
      props.push(hub);
    }

    for (const [gx, gz] of [[0, 0.95], [-0.45, -0.3], [0.45, -0.3]]) {
      const strut = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.35, 8), chromeMat);
      strut.position.set(gx, 0.25, gz);
      const tire = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.08, 16), tireMat);
      tire.rotation.z = Math.PI / 2;
      tire.position.set(gx, 0.11, gz);
      body.add(strut, tire);
      wheels.push(tire);
    }

    return {
      root,
      body,
      wheels,
      props,
      wheelRadius: 0.11,
      width: 3.4,
      length: 3.0,
      seatPos: new THREE.Vector3(0, 0.55, 0.3),
      porterSlots: [],
      carryHeight: 0.96,
      mountDriver() {},
      spinWheels(rad) {
        for (const w of wheels) w.rotation.x += rad;
        for (const p of props) p.rotation.z += rad * 3.5;
      },
    };
  }

  const isDismantled = Boolean(opts.dismantled);
  const wheelR = type === 'bus' ? 0.36 : 0.32;

  if (!isDismantled) {
    const sh = makeShadowDisc(0.95, 1.72);
    root.add(sh);
  }

  if (type === 'bus') {
    const hull = new THREE.Mesh(new THREE.BoxGeometry(1.42, 1.15, 3.3), bodyMat);
    hull.position.set(0, 0.88, 0);
    hull.castShadow = true;
    body.add(hull);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(1.36, 0.12, 3.2), mat('#f8fafc', 'clay'));
    roof.position.set(0, 1.48, 0);
    body.add(roof);
    const win = new THREE.Mesh(new THREE.BoxGeometry(1.44, 0.38, 2.95), glassMat);
    win.position.set(0, 1.10, 0);
    body.add(win);
  } else if (type === 'modern_car') {
    const base = new THREE.Mesh(new THREE.BoxGeometry(1.38, 0.44, 2.75), bodyMat);
    base.position.set(0, 0.54, 0);
    base.castShadow = true;
    body.add(base);
    const cabin = new THREE.Mesh(new THREE.BoxGeometry(1.22, 0.44, 1.38), glassMat);
    cabin.position.set(0, 0.94, -0.15);
    body.add(cabin);
    const cap = new THREE.Mesh(new THREE.BoxGeometry(1.18, 0.07, 1.25), bodyMat);
    cap.position.set(0, 1.17, -0.15);
    body.add(cap);
  } else {
    // When dismantled onto bamboo frame, poles rest at y=0, crossbeams at y=0.09, chassis strictly ABOVE at y=0.22!
    const baseY = isDismantled ? 0.22 : 0.36;
    const chassis = new THREE.Mesh(new THREE.BoxGeometry(1.30, 0.16, 2.84), darkMat);
    chassis.position.set(0, baseY, 0);
    chassis.castShadow = true;
    body.add(chassis);

    const tub = new THREE.Mesh(new THREE.BoxGeometry(1.24, 0.46, 1.54), bodyMat);
    tub.position.set(0, baseY + 0.29, -0.52);
    tub.castShadow = true;
    body.add(tub);

    const hood = new THREE.Mesh(new THREE.BoxGeometry(0.90, 0.44, 1.14), bodyMat);
    hood.position.set(0, baseY + 0.30, 0.78);
    hood.castShadow = true;
    body.add(hood);

    const hoodTop = new THREE.Mesh(new THREE.CylinderGeometry(0.45, 0.45, 1.13, 16, 1, false, 0, Math.PI), bodyMat);
    hoodTop.rotation.set(0, Math.PI / 2, Math.PI / 2);
    hoodTop.scale.set(0.32, 1, 1);
    hoodTop.position.set(0, baseY + 0.52, 0.78);
    body.add(hoodTop);

    if (!isDismantled) {
      for (const sx of [-0.69, 0.69]) {
        const board = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.06, 1.24), darkMat);
        board.position.set(sx, baseY + 0.04, 0);
        body.add(board);

        for (const fz of [-0.92, 0.94]) {
          const fender = new THREE.Mesh(
            new THREE.CylinderGeometry(0.38, 0.38, 0.26, 16, 1, false, 0, Math.PI),
            darkMat
          );
          fender.rotation.z = Math.PI / 2;
          fender.position.set(sx, baseY - 0.03, fz);
          fender.castShadow = true;
          body.add(fender);
        }
      }
    }

    const grille = new THREE.Mesh(new THREE.BoxGeometry(0.74, 0.46, 0.09), trimMat);
    grille.position.set(0, baseY + 0.31, 1.36);
    body.add(grille);

    const bumperF = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1.32, 12), chromeMat);
    bumperF.rotation.z = Math.PI / 2;
    bumperF.position.set(0, baseY + 0.05, 1.44);
    body.add(bumperF);

    for (const sx of [-0.45, 0.45]) {
      const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.105, 0.088, 0.14, 14), trimMat);
      lamp.rotation.x = Math.PI / 2;
      lamp.position.set(sx, baseY + 0.34, 1.31);
      const lens = new THREE.Mesh(new THREE.CircleGeometry(0.09, 14), lampMat);
      lens.position.set(sx, baseY + 0.34, 1.39);
      const tail = new THREE.Mesh(new THREE.SphereGeometry(0.058, 10, 10), tailMat);
      tail.position.set(sx, baseY + 0.29, -1.30);
      body.add(lamp, lens, tail);
    }

    const frame = new THREE.Mesh(new THREE.BoxGeometry(1.14, 0.34, 0.05), chromeMat);
    frame.position.set(0, baseY + 0.69, 0.18);
    frame.rotation.x = -0.18;
    const glass = new THREE.Mesh(new THREE.BoxGeometry(1.04, 0.26, 0.06), glassMat);
    glass.position.copy(frame.position);
    glass.rotation.copy(frame.rotation);
    body.add(frame, glass);

    const seatMat = mat('#92400e', 'clay');
    const seat = new THREE.Mesh(new THREE.BoxGeometry(1.00, 0.22, 0.54), seatMat);
    seat.position.set(0, baseY + 0.34, -0.58);
    const seatBack = new THREE.Mesh(new THREE.BoxGeometry(1.00, 0.42, 0.16), seatMat);
    seatBack.position.set(0, baseY + 0.56, -0.82);
    body.add(seat, seatBack);

    const steer = new THREE.Mesh(new THREE.TorusGeometry(0.145, 0.024, 8, 18), darkMat);
    steer.position.set(-0.22, baseY + 0.62, -0.06);
    steer.rotation.x = -0.45;
    body.add(steer);

    if (!opts.convertible && !isDismantled) {
      const roof = new THREE.Mesh(new THREE.BoxGeometry(1.14, 0.08, 1.16), mat('#111827', 'clay'));
      roof.position.set(0, baseY + 0.90, -0.42);
      roof.castShadow = true;
      body.add(roof);
      for (const sx of [-0.50, 0.50]) {
        const postB = new THREE.Mesh(new THREE.CylinderGeometry(0.034, 0.034, 0.42, 8), darkMat);
        postB.position.set(sx, baseY + 0.72, -0.94);
        body.add(postB);
      }
    }

    if (isDismantled) {
      // Wide exterior bamboo carrying poles at x = +-1.04 (well outside car width 1.30 -> +-0.65).
      const polesGroup = new THREE.Group();
      const bambooMat = mat('#b45309', 'wood');
      const ropeMat = mat('#d97706', 'wood');

      for (const sx of [-1.04, 1.04]) {
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.060, 4.7, 10), bambooMat);
        pole.rotation.x = Math.PI / 2;
        pole.position.set(sx, 0.0, 0);
        pole.castShadow = true;
        polesGroup.add(pole);
      }
      for (const pz of [-0.95, 0.0, 0.95]) {
        const cross = new THREE.Mesh(new THREE.CylinderGeometry(0.048, 0.048, 2.22, 10), bambooMat);
        cross.rotation.z = Math.PI / 2;
        cross.position.set(0, 0.09, pz);
        cross.castShadow = true;
        polesGroup.add(cross);

        for (const sx of [-1.04, 1.04]) {
          const knot = new THREE.Mesh(new THREE.TorusGeometry(0.08, 0.022, 8, 14), ropeMat);
          knot.position.set(sx, 0.05, pz);
          polesGroup.add(knot);
        }
      }
      root.add(polesGroup);

      return {
        root,
        body,
        polesGroup,
        wheels,
        props,
        wheelRadius: wheelR,
        width: 2.18,
        length: 4.7,
        seatPos: new THREE.Vector3(-0.22, 0.50, -0.50),
        porterSlots: [
          { x: -1.36, z: 1.85, side: -1 },
          { x: 1.36, z: 1.85, side: 1 },
          { x: -1.36, z: 0.92, side: -1 },
          { x: 1.36, z: 0.92, side: 1 },
          { x: -1.36, z: -0.92, side: -1 },
          { x: 1.36, z: -0.92, side: 1 },
          { x: -1.36, z: -1.85, side: -1 },
          { x: 1.36, z: -1.85, side: 1 },
        ],
        carryHeight: 0.96,
        mountDriver() {},
        spinWheels() {},
      };
    }
  }

  const wheelW = 0.16;
  const axX = type === 'bus' ? 0.72 : 0.68;
  const axZ = type === 'bus' ? 1.05 : 0.94;
  for (const [wx, wz] of [
    [-axX, axZ],
    [axX, axZ],
    [-axX, -axZ],
    [axX, -axZ],
  ]) {
    const wg = new THREE.Group();
    wg.position.set(wx, wheelR, wz);
    const tire = new THREE.Mesh(new THREE.CylinderGeometry(wheelR, wheelR, wheelW, 22), tireMat);
    tire.rotation.z = Math.PI / 2;
    tire.castShadow = true;
    const rim = new THREE.Mesh(new THREE.CylinderGeometry(wheelR * 0.56, wheelR * 0.56, wheelW + 0.02, 16), trimMat);
    rim.rotation.z = Math.PI / 2;
    const hub = new THREE.Mesh(new THREE.BoxGeometry(wheelW + 0.03, wheelR * 0.85, 0.06), chromeMat);
    wg.add(tire, rim, hub);
    body.add(wg);
    wheels.push(wg);
  }

  function mountDriver(actor) {
    if (!actor || !actor.root) return;
    if (actor.shadowDisc) actor.shadowDisc.visible = false;
    actor.leftLeg.visible = false;
    actor.rightLeg.visible = false;
    actor.root.scale.setScalar(0.78);
    actor.root.position.set(-0.22, type === 'bus' ? 0.92 : 0.42, -0.50);
    actor.root.rotation.set(0, 0, 0);
    actor.root.userData.ignoreHostVehicle = true;
    body.add(actor.root);
  }

  return {
    root,
    body,
    wheels,
    props,
    wheelRadius: wheelR,
    width: 1.46,
    length: 2.95,
    seatPos: new THREE.Vector3(-0.22, 0.42, -0.50),
    porterSlots: [],
    carryHeight: 0.96,
    mountDriver,
    spinWheels(rad) {
      for (const w of wheels) w.rotation.x += rad;
    },
  };
}

function makeProp(type, opts = {}) {
  const g = new THREE.Group();

  if (type === 'doko_basket') {
    const caneMat = mat('#b45309', 'wood');
    const darkCane = mat('#78350f', 'wood');
    const cone = new THREE.Mesh(new THREE.CylinderGeometry(0.30, 0.12, 0.52, 14, 1, false), caneMat);
    cone.position.y = 0.26;
    cone.castShadow = true;
    const rim = new THREE.Mesh(new THREE.TorusGeometry(0.30, 0.025, 8, 20), darkCane);
    rim.rotation.x = Math.PI / 2;
    rim.position.y = 0.52;
    g.add(cone, rim);
    if (opts.contents === 'petrol_cans' || opts.contents === 'cargo') {
      const can = makeProp('petrol_can', { color: '#dc2626', noShadow: true });
      can.position.set(-0.07, 0.34, 0.02);
      can.rotation.z = 0.16;
      can.scale.setScalar(0.80);
      const can2 = makeProp('petrol_can', { color: '#ea580c', noShadow: true });
      can2.position.set(0.08, 0.36, -0.04);
      can2.rotation.z = -0.14;
      can2.scale.setScalar(0.78);
      g.add(can, can2);
    }
    if (!opts.noShadow) g.add(makeShadowDisc(0.28, 0.28));
  } else if (type === 'petrol_can') {
    const redMat = mat(opts.color || '#dc2626', 'metal');
    const capMat = mat('#facc15', 'gold');
    const can = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.34, 0.15), redMat);
    can.position.y = 0.17;
    can.castShadow = true;
    const spout = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.03, 0.07, 10), capMat);
    spout.position.set(0.06, 0.37, 0);
    const handle = new THREE.Mesh(new THREE.TorusGeometry(0.045, 0.015, 6, 12, Math.PI), redMat);
    handle.position.set(-0.03, 0.35, 0);
    g.add(can, spout, handle);
    if (!opts.noShadow) g.add(makeShadowDisc(0.20, 0.16));
  } else if (type === 'spare_wheel') {
    const tireMat = mat('#111827', 'clay');
    const trimMat = mat(opts.trimColor || '#fbbf24', 'gold');
    const tire = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.16, 20), tireMat);
    tire.rotation.z = Math.PI / 2;
    tire.position.y = 0.32;
    tire.castShadow = true;
    const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.18, 0.18, 16), trimMat);
    rim.rotation.z = Math.PI / 2;
    rim.position.y = 0.32;
    g.add(tire, rim, makeShadowDisc(0.22, 0.34));
  } else if (type === 'trestle') {
    const woodMat = mat('#78350f', 'wood');
    const top = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.12, 0.24), woodMat);
    top.position.y = 0.42;
    top.castShadow = true;
    for (const sx of [-0.55, 0.55]) {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.42, 0.22), woodMat);
      leg.position.set(sx, 0.21, 0);
      leg.castShadow = true;
      g.add(leg);
    }
    g.add(top);
  } else if (type === 'roadblock') {
    const legMat = mat('#78350f', 'wood');
    const whiteMat = mat('#f8fafc', 'clay');
    const redMat = mat('#dc2626', 'clay');
    for (const sx of [-0.75, 0.75]) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.95, 0.11), legMat);
      post.position.set(sx, 0.475, 0);
      post.castShadow = true;
      g.add(post);
    }
    const bar = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.24, 0.09), whiteMat);
    bar.position.set(0, 0.74, 0);
    bar.castShadow = true;
    g.add(bar);
    for (let sx = -0.68; sx <= 0.70; sx += 0.44) {
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.20, 0.245, 0.096), redMat);
      stripe.position.set(sx, 0.74, 0);
      g.add(stripe);
    }
    g.add(makeShadowDisc(0.95, 0.28));
  } else if (type === 'pine_tree') {
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.16, 0.8, 10), mat('#5c3a21', 'wood'));
    trunk.position.y = 0.4;
    trunk.castShadow = true;
    g.add(trunk);
    const leafMat = mat(opts.color || '#14532d', 'clay');
    for (const [y, r, h] of [
      [1.05, 0.75, 1.0],
      [1.62, 0.58, 0.9],
      [2.12, 0.40, 0.8],
    ]) {
      const cone = new THREE.Mesh(new THREE.ConeGeometry(r, h, 10), leafMat);
      cone.position.y = y;
      cone.castShadow = true;
      g.add(cone);
    }
  } else if (type === 'pagoda_temple') {
    const brickMat = mat('#7f1d1d', 'cobble');
    const woodMat = mat('#451a03', 'wood');
    const goldMat = mat('#fbbf24', 'gold');
    const plinth = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.35, 2.6), mat('#94a3b8', 'stone'));
    plinth.position.y = 0.175;
    plinth.castShadow = true;
    plinth.receiveShadow = true;
    g.add(plinth);
    const levels = [
      { y: 0.95, w: 1.85, h: 1.2, rw: 2.8 },
      { y: 2.05, w: 1.32, h: 0.95, rw: 2.1 },
      { y: 2.95, w: 0.85, h: 0.75, rw: 1.45 },
    ];
    for (const lv of levels) {
      const box = new THREE.Mesh(new THREE.BoxGeometry(lv.w, lv.h, lv.w), brickMat);
      box.position.y = lv.y;
      box.castShadow = true;
      const roof = new THREE.Mesh(new THREE.ConeGeometry(lv.rw * 0.68, 0.55, 4), woodMat);
      roof.rotation.y = Math.PI / 4;
      roof.position.y = lv.y + lv.h * 0.5 + 0.18;
      roof.castShadow = true;
      g.add(box, roof);
    }
    const gajur = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.52, 12), goldMat);
    gajur.position.y = 3.82;
    g.add(gajur);
  } else if (type === 'rana_palace') {
    const wallMat = mat('#f8fafc', 'stone');
    const trimMat = mat('#e2e8f0', 'clay');
    const winMat = mat('#fde68a', 'emissive');
    const base = new THREE.Mesh(new THREE.BoxGeometry(6.8, 0.4, 2.2), mat('#cbd5e1', 'stone'));
    base.position.y = 0.2;
    const facade = new THREE.Mesh(new THREE.BoxGeometry(6.4, 2.6, 1.8), wallMat);
    facade.position.y = 1.7;
    facade.castShadow = true;
    facade.receiveShadow = true;
    g.add(base, facade);

    for (let x = -2.4; x <= 2.41; x += 0.96) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.16, 2.5, 12), trimMat);
      col.position.set(x, 1.65, 1.0);
      col.castShadow = true;
      g.add(col);
      const win = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.65, 0.08), winMat);
      win.position.set(x, 1.85, 0.91);
      g.add(win);
    }
    const roof = new THREE.Mesh(new THREE.ConeGeometry(2.2, 0.85, 4), trimMat);
    roof.rotation.y = Math.PI / 4;
    roof.scale.set(1.6, 1.0, 0.65);
    roof.position.set(0, 3.42, 0.1);
    g.add(roof);
  } else if (type === 'street_lamp') {
    const ironMat = mat('#1e293b', 'metal');
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.09, 2.5, 10), ironMat);
    post.position.y = 1.25;
    post.castShadow = true;
    const globe = new THREE.Mesh(new THREE.SphereGeometry(0.18, 14, 12), mat('#fef08a', 'emissive'));
    globe.position.y = 2.62;
    const pt = new THREE.PointLight('#ffd166', 2.2, 7.5, 1.6);
    pt.position.y = 2.55;
    g.add(post, globe, pt);
  } else if (type === 'pedestal') {
    const marble = mat('#e2e8f0', 'stone');
    const goldMat = mat('#fbbf24', 'gold');
    const plinth = new THREE.Mesh(new THREE.CylinderGeometry(1.75, 1.9, 0.34, 32), marble);
    plinth.position.y = 0.17;
    plinth.receiveShadow = true;
    const ring = new THREE.Mesh(new THREE.TorusGeometry(1.78, 0.04, 10, 36), goldMat);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = 0.34;
    g.add(plinth, ring);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const st = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.045, 0.62, 10), goldMat);
      st.position.set(Math.cos(a) * 2.15, 0.31, Math.sin(a) * 2.15);
      g.add(st);
    }
  } else if (type === 'boulder') {
    const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(opts.radius || 0.48, 1), mat(opts.color || '#64748b', 'stone'));
    rock.scale.set(1.2, 0.78, 1.0);
    rock.position.y = (opts.radius || 0.48) * 0.45;
    rock.castShadow = true;
    g.add(rock);
  } else if (type === 'cloud') {
    const cMat = mat('#f8fafc', 'clay');
    for (const [cx, cy, r] of [[0, 0.25, 0.38], [-0.36, 0.18, 0.28], [0.36, 0.18, 0.28]]) {
      const p = new THREE.Mesh(new THREE.SphereGeometry(r, 12, 10), cMat);
      p.position.set(cx, cy, 0);
      g.add(p);
    }
  } else if (type === 'sign') {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 1.15, 8), mat('#78350f', 'wood'));
    post.position.set(0, 0.575, -0.065);
    const cv = document.createElement('canvas');
    cv.width = 256;
    cv.height = 128;
    const ctx = cv.getContext('2d');
    ctx.fillStyle = '#0f172a';
    ctx.fillRect(0, 0, 256, 128);
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 8;
    ctx.strokeRect(6, 6, 244, 116);
    ctx.fillStyle = '#f8fafc';
    ctx.font = 'bold 34px "Noto Sans Devanagari", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(opts.text || 'NEPAL').slice(0, 18), 128, 64);
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace;
    const board = new THREE.Mesh(
      new THREE.BoxGeometry(1.1, 0.56, 0.08),
      [
        mat('#78350f', 'wood'),
        mat('#78350f', 'wood'),
        mat('#78350f', 'wood'),
        mat('#78350f', 'wood'),
        new THREE.MeshBasicMaterial({ map: tex }),
        mat('#78350f', 'wood'),
      ]
    );
    board.position.y = 1.25;
    g.add(post, board, makeShadowDisc(0.32, 0.22));
  }

  return g;
}

function _makeMountainRange(width, depth, maxHeight, zPos, snowThreshold, rockHex, snowHex, seed = 1.0) {
  const geo = new THREE.PlaneGeometry(width, depth, 48, 12);
  geo.rotateX(-Math.PI / 2);
  const pos = geo.attributes.position;
  const colors = new Float32Array(pos.count * 3);
  const rockCol = new THREE.Color(rockHex);
  const snowCol = new THREE.Color(snowHex);
  const tmpCol = new THREE.Color();

  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const z = pos.getZ(i);
    // Taper to 0 along front/back Z edges so ridge blends seamlessly into valley floor.
    const zNorm = 1.0 - Math.min(1.0, Math.abs(z) / (depth * 0.5));
    const ridge =
      0.52 * Math.abs(Math.sin(x * 0.14 + seed)) +
      0.32 * Math.abs(Math.cos(x * 0.29 - seed * 1.7)) +
      0.16 * Math.sin(x * 0.65 + seed * 3.1) * 0.5 + 0.08;
    const y = Math.max(0, maxHeight * ridge * Math.pow(zNorm, 0.72));
    pos.setY(i, y);

    const hRatio = maxHeight > 0 ? y / maxHeight : 0;
    const snowBlend = clamp((hRatio - snowThreshold) / 0.16, 0, 1);
    tmpCol.copy(rockCol).lerp(snowCol, snowBlend);
    colors[i * 3] = tmpCol.r;
    colors[i * 3 + 1] = tmpCol.g;
    colors[i * 3 + 2] = tmpCol.b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(
    geo,
    new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.88, metalness: 0.02, flatShading: true })
  );
  mesh.position.set(0, -0.1, zPos);
  return mesh;
}

function _makePrayerFlags(x1, z1, x2, z2, topY = 3.85) {
  const group = new THREE.Group();
  const poleMat = mat('#5c3a21', 'wood');
  for (const [px, pz] of [[x1, z1], [x2, z2]]) {
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.07, topY + 0.15, 8), poleMat);
    pole.position.set(px, (topY + 0.15) * 0.5, pz);
    group.add(pole);
  }
  const flagColors = ['#2563eb', '#f8fafc', '#dc2626', '#16a34a', '#eab308'];
  const flags = [];
  const count = 14;
  for (let i = 0; i < count; i++) {
    const f = (i + 0.5) / count;
    const fx = lerp(x1, x2, f);
    const fz = lerp(z1, z2, f);
    const sag = Math.sin(f * Math.PI) * 0.42;
    const flagMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(0.32, 0.24),
      new THREE.MeshStandardMaterial({ color: flagColors[i % flagColors.length], side: THREE.DoubleSide, roughness: 0.75 })
    );
    flagMesh.position.set(fx, topY - sag - 0.12, fz);
    group.add(flagMesh);
    flags.push({ mesh: flagMesh, phase: i * 0.65 });
  }
  const span = Math.hypot(x2 - x1, z2 - z1);
  const rope = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, span, 6), mat('#e2e8f0', 'clay'));
  rope.position.set((x1 + x2) * 0.5, topY - 0.22, (z1 + z2) * 0.5);
  rope.rotation.z = Math.PI / 2;
  rope.rotation.y = Math.atan2(-(z2 - z1), x2 - x1);
  group.add(rope);
  return { group, flags };
}

function makeWorld(kind = 'mountain_pass', scene, palette = {}) {
  const worldGroup = new THREE.Group();
  scene.add(worldGroup);

  const worldThemes = {
    mountain_pass: { skyTop: '#1e3a8a', skyBot: '#93c5fd', fog: '#bae6fd', ground: '#3f6212', trail: '#a16207', sun: '#fff4d6', sunInt: 2.35 },
    hill_village: { skyTop: '#0369a1', skyBot: '#bae6fd', fog: '#cbd5e1', ground: '#4d7c0f', trail: '#92400e', sun: '#fffbeb', sunInt: 2.3 },
    durbar_street: { skyTop: '#1e1b4b', skyBot: '#d97706', fog: '#451a03', ground: '#78350f', trail: '#57534e', sun: '#fde68a', sunInt: 2.25 },
    palace_museum: { skyTop: '#0f172a', skyBot: '#1e293b', fog: '#0f172a', ground: '#cbd5e1', trail: '#94a3b8', sun: '#ffffff', sunInt: 2.4 },
    night_runway: { skyTop: '#020617', skyBot: '#0f172a', fog: '#020617', ground: '#1e293b', trail: '#334155', sun: '#93c5fd', sunInt: 2.0 },
    stadium: { skyTop: '#0f172a', skyBot: '#1e3a8a', fog: '#0f172a', ground: '#15803d', trail: '#16a34a', sun: '#ffffff', sunInt: 2.4 },
    dramatic_void: { skyTop: '#090d16', skyBot: '#1e1b4b', fog: '#090d16', ground: '#111827', trail: '#1f2937', sun: '#fff1dc', sunInt: 2.35 },
  };
  const cfg = worldThemes[kind] || worldThemes.mountain_pass;
  scene.background = new THREE.Color(palette.fog_color && kind === 'dramatic_void' ? palette.fog_color : cfg.skyBot);
  scene.fog = new THREE.FogExp2(cfg.fog, kind === 'dramatic_void' ? 0.030 : 0.015);

  const skyCv = document.createElement('canvas');
  skyCv.width = 4;
  skyCv.height = 128;
  const sCtx = skyCv.getContext('2d');
  const grad = sCtx.createLinearGradient(0, 0, 0, 128);
  grad.addColorStop(0, cfg.skyTop);
  grad.addColorStop(1, cfg.skyBot);
  sCtx.fillStyle = grad;
  sCtx.fillRect(0, 0, 4, 128);
  const skyTex = new THREE.CanvasTexture(skyCv);
  skyTex.colorSpace = THREE.SRGBColorSpace;
  const skyDome = new THREE.Mesh(
    new THREE.SphereGeometry(55, 20, 14),
    new THREE.MeshBasicMaterial({ map: skyTex, side: THREE.BackSide, fog: false })
  );
  worldGroup.add(skyDome);

  const hemi = new THREE.HemisphereLight('#fff7ed', '#1e293b', 1.10);
  worldGroup.add(hemi);

  const sun = new THREE.DirectionalLight(cfg.sun, cfg.sunInt);
  sun.position.set(5.5, 9.5, 6.0);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.camera.left = -9;
  sun.shadow.camera.right = 9;
  sun.shadow.camera.top = 9;
  sun.shadow.camera.bottom = -9;
  sun.shadow.camera.near = 0.5;
  sun.shadow.camera.far = 30;
  sun.shadow.bias = -0.001;
  worldGroup.add(sun);

  const rim = new THREE.DirectionalLight(palette.accent_primary || '#fbbf24', 0.95);
  rim.position.set(-4.5, 4.0, -6.5);
  worldGroup.add(rim);

  const groundKind = kind === 'durbar_street' ? 'brick' : kind === 'palace_museum' ? 'marble' : 'grass';
  const groundMat = mat(cfg.ground, groundKind);
  const ground = new THREE.Mesh(new THREE.CircleGeometry(36, 48), groundMat);
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  worldGroup.add(ground);

  const animatedClouds = [];
  const animatedFlags = [];
  const motes = [];

  if (kind === 'mountain_pass' || kind === 'hill_village') {
    const trail = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.01, 28), mat(cfg.trail, 'dirt'));
    trail.position.set(0, 0.005, 0);
    trail.receiveShadow = true;
    worldGroup.add(trail);

    // Stone trail curbs outside action zone.
    const curbMat = mat('#64748b', 'stone');
    for (const sx of [-1.82, 1.82]) {
      for (let bz = -10; bz <= 10; bz += 2.2) {
        const curb = new THREE.Mesh(new THREE.DodecahedronGeometry(0.18, 0), curbMat);
        curb.scale.set(1.1, 0.55, 1.4);
        curb.position.set(sx + Math.sin(bz * 1.7) * 0.06, 0.06, bz);
        worldGroup.add(curb);
      }
    }

    // Two layered sculpted vertex-colored Himalayan ranges (replaces flat triangles/cones!).
    worldGroup.add(_makeMountainRange(86, 18, 12.5, -24, 0.48, '#334155', '#f8fafc', 1.4));
    worldGroup.add(_makeMountainRange(68, 13, 6.8, -15.5, 0.72, '#365314', '#94a3b8', 2.9));

    // Distant solar disc + prayer flag line cleanly framing sky overhead.
    const sunHalo = new THREE.Mesh(
      new THREE.CircleGeometry(2.6, 24),
      new THREE.MeshBasicMaterial({ color: '#fef08a', transparent: true, opacity: 0.45, fog: false })
    );
    sunHalo.position.set(6.5, 13.5, -34);
    worldGroup.add(sunHalo);

    const pf = _makePrayerFlags(-3.6, -4.8, 3.6, -4.8, 3.85);
    worldGroup.add(pf.group);
    animatedFlags.push(...pf.flags);

    for (const [tx, tz, sc] of [
      [-3.8, -4.5, 0.95], [3.8, -5.2, 1.05], [-4.5, -8.8, 1.25], [4.5, -9.5, 1.20], [-3.9, 1.5, 0.90], [3.9, 1.8, 0.95],
    ]) {
      const tree = makeProp('pine_tree');
      tree.position.set(tx, 0, tz);
      tree.scale.setScalar(sc);
      worldGroup.add(tree);
    }

    for (let c = 0; c < 5; c++) {
      const cloud = makeProp('cloud');
      cloud.position.set(-9 + c * 4.5, 6.8 + (c % 2) * 1.2, -14 - c * 1.4);
      cloud.scale.setScalar(1.35);
      worldGroup.add(cloud);
      animatedClouds.push({ obj: cloud, baseX: cloud.position.x, speed: 0.22 + c * 0.05 });
    }
  } else if (kind === 'durbar_street') {
    const road = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.01, 28), mat('#64748b', 'cobble'));
    road.position.y = 0.005;
    road.receiveShadow = true;
    worldGroup.add(road);

    const palace = makeProp('rana_palace');
    palace.position.set(0, 0, -11.0);
    worldGroup.add(palace);

    for (const [tx, tz, sc] of [[-4.6, -6.5, 0.85], [4.8, -7.2, 0.78]]) {
      const temple = makeProp('pagoda_temple');
      temple.position.set(tx, 0, tz);
      temple.scale.setScalar(sc);
      worldGroup.add(temple);
    }
    for (const [lx, lz] of [[-3.2, -3.5], [3.2, -3.5], [-3.2, 2.5], [3.2, 2.5]]) {
      const lamp = makeProp('street_lamp');
      lamp.position.set(lx, 0, lz);
      worldGroup.add(lamp);
    }
  } else if (kind === 'palace_museum') {
    const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 7.5, 0.4), mat('#1e293b', 'stone'));
    backWall.position.set(0, 3.75, -8.5);
    worldGroup.add(backWall);
    const carpet = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.015, 16), mat('#991b1b', 'clay'));
    carpet.position.set(0, 0.008, 0);
    worldGroup.add(carpet);
    const ped = makeProp('pedestal');
    worldGroup.add(ped);
    for (const sx of [-3.6, 3.6]) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 6.5, 16), mat('#e2e8f0', 'stone'));
      col.position.set(sx, 3.25, -5.2);
      worldGroup.add(col);
    }
    const spot = new THREE.SpotLight('#fffbeb', 4.5, 16, Math.PI / 5, 0.45);
    spot.position.set(0, 6.5, 1.5);
    const cone = new THREE.Mesh(
      new THREE.ConeGeometry(2.3, 6.5, 24, 1, true),
      new THREE.MeshBasicMaterial({ color: '#fef08a', transparent: true, opacity: 0.08, side: THREE.DoubleSide, depthWrite: false })
    );
    cone.position.set(0, 3.4, 0);
    worldGroup.add(spot, cone);
  } else if (kind === 'night_runway') {
    const runway = new THREE.Mesh(new THREE.BoxGeometry(4.4, 0.01, 30), mat('#334155', 'asphalt'));
    runway.position.y = 0.005;
    runway.receiveShadow = true;
    worldGroup.add(runway);
    for (let z = 3; z >= -14; z -= 2.8) {
      for (const sx of [-2.05, 2.05]) {
        const lt = new THREE.Mesh(new THREE.SphereGeometry(0.08, 8, 8), mat(z % 2 === 0 ? '#38bdf8' : '#fbbf24', 'emissive'));
        lt.position.set(sx, 0.08, z);
        worldGroup.add(lt);
      }
    }
  } else if (kind === 'stadium') {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(9.5, 0.65, 10, 40), mat('#b91c1c', 'clay'));
    ring.rotation.x = Math.PI / 2;
    ring.position.y = 1.6;
    worldGroup.add(ring);
  } else {
    const ring = new THREE.Mesh(new THREE.TorusGeometry(3.2, 0.06, 12, 48), mat(palette.accent_primary || '#fbbf24', 'emissive'));
    ring.position.set(0, 2.2, -5.8);
    const outerRing = new THREE.Mesh(new THREE.TorusGeometry(4.2, 0.035, 10, 48), mat(palette.accent_secondary || '#38bdf8', 'emissive'));
    outerRing.position.set(0, 2.2, -6.2);
    worldGroup.add(ring, outerRing);
  }

  // Subtle floating dust/snow motes across all scenes.
  const moteMat = new THREE.MeshBasicMaterial({
    color: kind === 'mountain_pass' ? '#f8fafc' : '#fde68a',
    transparent: true,
    opacity: 0.55,
  });
  for (let i = 0; i < 14; i++) {
    const m = new THREE.Mesh(new THREE.SphereGeometry(0.032, 6, 6), moteMat);
    const bx = ((i * 73) % 100) / 100 * 5.0 - 2.5;
    const by = ((i * 41) % 100) / 100 * 3.0 + 0.6;
    const bz = -3.5 + ((i * 29) % 100) / 100 * 5.0;
    m.position.set(bx, by, bz);
    worldGroup.add(m);
    motes.push({ obj: m, bx, by, bz, speed: 0.6 + (i % 4) * 0.2 });
  }

  return {
    group: worldGroup,
    update(t) {
      for (const item of animatedClouds) {
        item.obj.position.x = item.baseX + Math.sin(t * item.speed) * 0.85;
      }
      for (const fl of animatedFlags) {
        fl.mesh.rotation.x = Math.sin(t * 6.5 + fl.phase) * 0.28;
        fl.mesh.rotation.y = Math.cos(t * 4.2 + fl.phase) * 0.16;
      }
      for (const [i, mt] of motes.entries()) {
        mt.obj.position.set(
          mt.bx + Math.sin(t * mt.speed + i) * 0.18,
          mt.by + Math.cos(t * mt.speed * 0.8 + i) * 0.15,
          mt.bz
        );
      }
    },
  };
}

export const kit = {
  clamp,
  lerp,
  easeOut,
  easeInOut,
  easeOutBack,
  smoothstep,
  mat,
  makeShadowDisc,
  makeActor,
  mountDoko,
  makeVehicle,
  makeProp,
  makeWorld,
  buildStudioEnvMap,
};
