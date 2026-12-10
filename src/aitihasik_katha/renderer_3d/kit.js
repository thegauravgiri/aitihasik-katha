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
  ctx.fillStyle = '#d8d8d8';
  ctx.fillRect(0, 0, 128, 128);

  if (kind === 'wood') {
    for (let y = 0; y < 128; y += 8) {
      ctx.fillStyle = y % 16 === 0 ? 'rgba(0,0,0,0.16)' : 'rgba(255,255,255,0.06)';
      ctx.fillRect(0, y, 128, 3);
    }
  } else if (kind === 'cobble' || kind === 'stone') {
    for (let y = 0; y < 128; y += 16) {
      const off = (y / 16) % 2 === 0 ? 0 : 12;
      for (let x = -16; x < 128; x += 24) {
        ctx.fillStyle = ((x + y) % 3 === 0) ? '#c2c2c2' : '#ececec';
        ctx.fillRect(x + off + 1, y + 1, 21, 13);
      }
    }
  } else {
    for (let i = 0; i < 220; i++) {
      const x = (i * 53) % 128;
      const y = (i * 97) % 128;
      ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.09)' : 'rgba(0,0,0,0.09)';
      ctx.fillRect(x, y, 3, 3);
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(kind === 'cobble' ? 6 : 2, kind === 'cobble' ? 6 : 2);
  tex.userData.kitShared = true;
  _sharedTextures.set(kind, tex);
  return tex;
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
  // Elevate torso rig so boots sit cleanly at y=0.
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

  if (typeof opts.scale === 'number') {
    root.scale.setScalar(opts.scale);
  }

  function animate(t, anim = {}) {
    const walkAmp = clamp(anim.walk || 0, 0, 1);
    const carry = Boolean(anim.carry);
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

    // Procedural leg walk cycle + hip bounce.
    if (drive) {
      leftLeg.rotation.x = -Math.PI * 0.42;
      rightLeg.rotation.x = -Math.PI * 0.42;
      rig.root.position.y = 0.28;
      leftLeg.position.y = 0.30;
      rightLeg.position.y = 0.30;
    } else {
      const stride = Math.sin(t * (anim.walkSpeed || 7.2)) * 0.58 * walkAmp;
      const bounce = Math.abs(Math.sin(t * (anim.walkSpeed || 7.2))) * 0.045 * walkAmp;
      leftLeg.rotation.x = stride;
      rightLeg.rotation.x = -stride;
      rig.root.position.y = 0.44 + bounce;
      leftLeg.position.y = 0.46 + bounce;
      rightLeg.position.y = 0.46 + bounce;
    }

    // Override arms cleanly for specialized actions after rig.update.
    if (carry && rig.leftArm && rig.rightArm) {
      rig.leftArm.shoulder.rotation.set(-1.35, 0, -0.18);
      rig.leftArm.elbow.rotation.set(-1.25, 0, 0);
      rig.rightArm.shoulder.rotation.set(-1.35, 0, 0.18);
      rig.rightArm.elbow.rotation.set(-1.25, 0, 0);
    } else if (drive && rig.leftArm && rig.rightArm) {
      const steer = Math.sin(t * 3.0) * 0.14;
      rig.leftArm.shoulder.rotation.set(-1.12, 0.12, -0.15);
      rig.leftArm.elbow.rotation.set(-0.62 + steer, 0, 0);
      rig.rightArm.shoulder.rotation.set(-1.12, -0.12, 0.15);
      rig.rightArm.elbow.rotation.set(-0.62 - steer, 0, 0);
    } else if (panic && rig.leftArm && rig.rightArm) {
      const flail = Math.sin(t * 14.0) * 0.35;
      rig.leftArm.shoulder.rotation.set(-2.55 + flail, 0, -0.42);
      rig.leftArm.elbow.rotation.set(-0.35, 0, 0);
      rig.rightArm.shoulder.rotation.set(-2.55 - flail, 0, 0.42);
      rig.rightArm.elbow.rotation.set(-0.35, 0, 0);
    } else if (celebrate && rig.leftArm && rig.rightArm) {
      const pump = Math.sin(t * 9.0) * 0.32;
      rig.leftArm.shoulder.rotation.set(-2.35 + pump, 0, -0.30);
      rig.rightArm.shoulder.rotation.set(-2.35 - pump, 0, 0.30);
    }
  }

  return { root, rig, leftLeg, rightLeg, animate };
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
      seatPos: new THREE.Vector3(0, 0.7, 0.4),
      spinWheels(rad) {
        for (const w of wheels) w.rotation.x += rad;
        for (const p of props) p.rotation.z += rad * 3.5;
      },
    };
  }

  const isDismantled = Boolean(opts.dismantled);
  const wheelOffsetY = isDismantled ? 0.18 : 0.32;
  body.position.y = isDismantled ? 0.0 : 0.0;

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
    base.position.set(0, wheelOffsetY + 0.22, 0);
    base.castShadow = true;
    body.add(base);
    const cabin = new THREE.Mesh(new THREE.BoxGeometry(1.22, 0.44, 1.38), glassMat);
    cabin.position.set(0, wheelOffsetY + 0.62, -0.15);
    body.add(cabin);
    const cap = new THREE.Mesh(new THREE.BoxGeometry(1.18, 0.07, 1.25), bodyMat);
    cap.position.set(0, wheelOffsetY + 0.85, -0.15);
    body.add(cap);
  } else {
    // Sculpted vintage 1920s–40s Rana luxury motorcar (default).
    const baseY = isDismantled ? 0.24 : 0.36;
    const chassis = new THREE.Mesh(new THREE.BoxGeometry(1.32, 0.16, 2.86), darkMat);
    chassis.position.set(0, baseY, 0);
    chassis.castShadow = true;
    body.add(chassis);

    // Sculpted tub + tall vintage hood.
    const tub = new THREE.Mesh(new THREE.BoxGeometry(1.26, 0.48, 1.56), bodyMat);
    tub.position.set(0, baseY + 0.30, -0.52);
    tub.castShadow = true;
    body.add(tub);

    const hood = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.46, 1.15), bodyMat);
    hood.position.set(0, baseY + 0.31, 0.78);
    hood.castShadow = true;
    body.add(hood);

    const hoodTop = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.46, 1.14, 16, 1, false, 0, Math.PI), bodyMat);
    hoodTop.rotation.set(0, Math.PI / 2, Math.PI / 2);
    hoodTop.scale.set(0.32, 1, 1);
    hoodTop.position.set(0, baseY + 0.54, 0.78);
    body.add(hoodTop);

    // Running boards & sweeping fenders.
    if (!isDismantled) {
      for (const sx of [-0.70, 0.70]) {
        const board = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.06, 1.25), darkMat);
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

    // Brass radiator grille + glowing twin headlamps.
    const grille = new THREE.Mesh(new THREE.BoxGeometry(0.76, 0.48, 0.09), trimMat);
    grille.position.set(0, baseY + 0.33, 1.38);
    body.add(grille);

    const bumperF = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1.36, 12), chromeMat);
    bumperF.rotation.z = Math.PI / 2;
    bumperF.position.set(0, baseY + 0.05, 1.46);
    body.add(bumperF);

    for (const sx of [-0.46, 0.46]) {
      const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.09, 0.14, 14), trimMat);
      lamp.rotation.x = Math.PI / 2;
      lamp.position.set(sx, baseY + 0.35, 1.32);
      const lens = new THREE.Mesh(new THREE.CircleGeometry(0.095, 14), lampMat);
      lens.position.set(sx, baseY + 0.35, 1.40);
      const tail = new THREE.Mesh(new THREE.SphereGeometry(0.06, 10, 10), tailMat);
      tail.position.set(sx, baseY + 0.30, -1.32);
      body.add(lamp, lens, tail);
    }

    // Windshield + seat + steering wheel (convertible open-top look by default).
    const frame = new THREE.Mesh(new THREE.BoxGeometry(1.16, 0.36, 0.05), chromeMat);
    frame.position.set(0, baseY + 0.72, 0.18);
    frame.rotation.x = -0.18;
    const glass = new THREE.Mesh(new THREE.BoxGeometry(1.06, 0.28, 0.06), glassMat);
    glass.position.copy(frame.position);
    glass.rotation.copy(frame.rotation);
    body.add(frame, glass);

    const seatMat = mat('#92400e', 'clay');
    const seat = new THREE.Mesh(new THREE.BoxGeometry(1.02, 0.24, 0.56), seatMat);
    seat.position.set(0, baseY + 0.36, -0.58);
    const seatBack = new THREE.Mesh(new THREE.BoxGeometry(1.02, 0.42, 0.16), seatMat);
    seatBack.position.set(0, baseY + 0.58, -0.82);
    body.add(seat, seatBack);

    const steer = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.025, 8, 18), darkMat);
    steer.position.set(-0.24, baseY + 0.62, -0.04);
    steer.rotation.x = -0.45;
    body.add(steer);

    if (!opts.convertible && !isDismantled) {
      const roof = new THREE.Mesh(new THREE.BoxGeometry(1.16, 0.08, 1.18), mat('#111827', 'clay'));
      roof.position.set(0, baseY + 0.94, -0.42);
      roof.castShadow = true;
      body.add(roof);
      for (const sx of [-0.52, 0.52]) {
        const postB = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.42, 8), darkMat);
        postB.position.set(sx, baseY + 0.74, -0.96);
        body.add(postB);
      }
    }

    if (isDismantled) {
      // Crossed thick green-tan bamboo carrying poles & rope lashings for the 64-porter trek!
      const bambooMat = mat('#a16207', 'wood');
      const ropeMat = mat('#d97706', 'wood');
      for (const sx of [-0.58, 0.58]) {
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.072, 4.5, 10), bambooMat);
        pole.rotation.x = Math.PI / 2;
        pole.position.set(sx, baseY - 0.08, 0);
        pole.castShadow = true;
        body.add(pole);
      }
      for (const pz of [-0.95, 0.0, 0.95]) {
        const cross = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 2.35, 10), bambooMat);
        cross.rotation.z = Math.PI / 2;
        cross.position.set(0, baseY - 0.14, pz);
        cross.castShadow = true;
        body.add(cross);

        for (const sx of [-0.58, 0.58]) {
          const knot = new THREE.Mesh(new THREE.TorusGeometry(0.09, 0.024, 8, 14), ropeMat);
          knot.position.set(sx, baseY - 0.10, pz);
          body.add(knot);
        }
      }
      return {
        root,
        body,
        wheels,
        props,
        seatPos: new THREE.Vector3(-0.22, baseY + 0.35, -0.52),
        spinWheels() {},
      };
    }
  }

  // Grounded 4 spoked rubber wheels at y=0.
  const wheelR = type === 'bus' ? 0.36 : 0.32;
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

  return {
    root,
    body,
    wheels,
    props,
    seatPos: new THREE.Vector3(-0.22, 0.62, -0.52),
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
    const cone = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.12, 0.54, 14, 1, false), caneMat);
    cone.position.y = 0.27;
    cone.castShadow = true;
    const rim = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.026, 8, 20), darkCane);
    rim.rotation.x = Math.PI / 2;
    rim.position.y = 0.54;
    g.add(cone, rim);
    if (opts.contents === 'petrol_cans' || opts.contents === 'cargo') {
      const can = makeProp('petrol_can', { color: '#dc2626' });
      can.position.set(-0.07, 0.34, 0.02);
      can.rotation.z = 0.18;
      can.scale.setScalar(0.85);
      const can2 = makeProp('petrol_can', { color: '#ea580c' });
      can2.position.set(0.09, 0.36, -0.04);
      can2.rotation.z = -0.15;
      can2.scale.setScalar(0.82);
      g.add(can, can2);
    }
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
      st.position.set(Math.cos(a) * 2.1, 0.31, Math.sin(a) * 2.1);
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
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 1.3, 8), mat('#78350f', 'wood'));
    post.position.y = 0.65;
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
    g.add(post, board);
  }

  return g;
}

function makeWorld(kind = 'mountain_pass', scene, palette = {}) {
  const worldGroup = new THREE.Group();
  scene.add(worldGroup);

  const worldThemes = {
    mountain_pass: { skyTop: '#1d4ed8', skyBot: '#93c5fd', fog: '#7dd3fc', ground: '#3f6212', trail: '#a16207', sun: '#fff4d6', sunInt: 2.3 },
    hill_village: { skyTop: '#0284c7', skyBot: '#bae6fd', fog: '#bae6fd', ground: '#4d7c0f', trail: '#92400e', sun: '#fffbeb', sunInt: 2.3 },
    durbar_street: { skyTop: '#1e1b4b', skyBot: '#f59e0b', fog: '#451a03', ground: '#57534e', trail: '#78716c', sun: '#fde68a', sunInt: 2.2 },
    palace_museum: { skyTop: '#0f172a', skyBot: '#1e293b', fog: '#0f172a', ground: '#cbd5e1', trail: '#94a3b8', sun: '#ffffff', sunInt: 2.4 },
    night_runway: { skyTop: '#020617', skyBot: '#0f172a', fog: '#020617', ground: '#1e293b', trail: '#334155', sun: '#93c5fd', sunInt: 2.0 },
    stadium: { skyTop: '#0f172a', skyBot: '#1e3a8a', fog: '#0f172a', ground: '#15803d', trail: '#16a34a', sun: '#ffffff', sunInt: 2.4 },
    dramatic_void: { skyTop: '#090d16', skyBot: '#1e1b4b', fog: '#090d16', ground: '#111827', trail: '#1f2937', sun: '#fff1dc', sunInt: 2.3 },
  };
  const cfg = worldThemes[kind] || worldThemes.mountain_pass;
  scene.background = new THREE.Color(palette.fog_color && kind === 'dramatic_void' ? palette.fog_color : cfg.skyBot);
  scene.fog = new THREE.FogExp2(cfg.fog, kind === 'dramatic_void' ? 0.032 : 0.018);

  // Sky gradient dome.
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

  // Strong multi-point lights so nothing renders dark/murky.
  const hemi = new THREE.HemisphereLight('#fff7ed', '#1e293b', 1.05);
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

  // Ground plane at y = 0.
  const groundMat = mat(cfg.ground, kind === 'durbar_street' ? 'cobble' : kind === 'palace_museum' ? 'stone' : 'grass');
  const ground = new THREE.Mesh(new THREE.CircleGeometry(36, 48), groundMat);
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  worldGroup.add(ground);

  const animatedItems = [];

  if (kind === 'mountain_pass' || kind === 'hill_village') {
    // Winding mountain trail strip + Himalayan peaks + pines + drifting clouds.
    const trail = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.04, 28), mat(cfg.trail, 'dirt'));
    trail.position.set(0, 0.02, 0);
    trail.receiveShadow = true;
    worldGroup.add(trail);

    const rockMat = mat('#475569', 'stone');
    const snowMat = mat('#f8fafc', 'snow');
    for (let i = -3; i <= 3; i++) {
      const h = 7.5 + (Math.abs(i) % 3) * 2.6;
      const peak = new THREE.Mesh(new THREE.ConeGeometry(4.4, h, 5), rockMat);
      peak.position.set(i * 4.5, h * 0.42, -18 - (Math.abs(i) % 2) * 3.5);
      const cap = new THREE.Mesh(new THREE.ConeGeometry(1.9, h * 0.36, 5), snowMat);
      cap.position.set(i * 4.5, h * 0.74, peak.position.z);
      worldGroup.add(peak, cap);
    }

    for (const [tx, tz, sc] of [[-3.1, -3.5, 0.9], [3.2, -4.2, 1.05], [-3.8, -8.0, 1.2], [3.9, -9.2, 1.15]]) {
      const tree = makeProp('pine_tree');
      tree.position.set(tx, 0, tz);
      tree.scale.setScalar(sc);
      worldGroup.add(tree);
    }

    for (let c = 0; c < 4; c++) {
      const cloud = makeProp('cloud');
      cloud.position.set(-8 + c * 5.2, 6.2 + (c % 2) * 1.1, -13 - c * 1.5);
      cloud.scale.setScalar(1.3);
      worldGroup.add(cloud);
      animatedItems.push({ obj: cloud, baseX: cloud.position.x, speed: 0.25 + c * 0.05 });
    }
  } else if (kind === 'durbar_street') {
    const road = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.04, 24), mat('#64748b', 'cobble'));
    road.position.y = 0.02;
    road.receiveShadow = true;
    worldGroup.add(road);

    const palace = makeProp('rana_palace');
    palace.position.set(0, 0, -10.5);
    worldGroup.add(palace);

    const templeL = makeProp('pagoda_temple');
    templeL.position.set(-4.2, 0, -5.8);
    templeL.scale.setScalar(0.85);
    const lampR = makeProp('street_lamp');
    lampR.position.set(2.2, 0, -2.5);
    const lampL = makeProp('street_lamp');
    lampL.position.set(-2.2, 0, -2.5);
    worldGroup.add(templeL, lampR, lampL);
  } else if (kind === 'palace_museum') {
    const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 7.5, 0.4), mat('#1e293b', 'stone'));
    backWall.position.set(0, 3.75, -7.5);
    worldGroup.add(backWall);
    const ped = makeProp('pedestal');
    worldGroup.add(ped);
    for (const sx of [-3.4, 3.4]) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 6.5, 16), mat('#e2e8f0', 'stone'));
      col.position.set(sx, 3.25, -4.5);
      worldGroup.add(col);
    }
    const spot = new THREE.SpotLight('#fffbeb', 4.5, 16, Math.PI / 5, 0.45);
    spot.position.set(0, 6.5, 1.5);
    worldGroup.add(spot);
  } else if (kind === 'night_runway') {
    const runway = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.04, 30), mat('#334155', 'asphalt'));
    runway.position.y = 0.02;
    runway.receiveShadow = true;
    worldGroup.add(runway);
    for (let z = 3; z >= -14; z -= 2.8) {
      for (const sx of [-1.95, 1.95]) {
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
    const ring = new THREE.Mesh(new THREE.TorusGeometry(2.6, 0.06, 12, 48), mat(palette.accent_primary || '#fbbf24', 'emissive'));
    ring.position.set(0, 2.1, -4.5);
    worldGroup.add(ring);
  }

  return {
    group: worldGroup,
    update(t) {
      for (const item of animatedItems) {
        item.obj.position.x = item.baseX + Math.sin(t * item.speed) * 0.8;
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
  makeActor,
  makeVehicle,
  makeProp,
  makeWorld,
  buildStudioEnvMap,
};
