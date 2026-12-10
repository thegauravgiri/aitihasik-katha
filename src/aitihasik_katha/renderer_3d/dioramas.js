export const DIORAMA_ARCHETYPES = [
  'vehicle_drive',
  'porter_carry_convoy',
  'vehicle_cliff_tilt',
  'roadblock_halt',
  'workshop_dismantle',
  'doko_trek_convoy',
  'museum_showcase',
  'palace_inspection',
  'airplane_flight',
  'crowd_reaction',
  'hero_journey',
  'dramatic_reveal',
];

function tagCollider(obj, group, id, ignoreGroup = null) {
  if (!obj) return;
  obj.userData.collider = { group, id, ignoreGroup };
}

function makeMoodActor(kit, spec, styleBible, idx = 0, overrides = {}) {
  const hero = (styleBible && styleBible.hero_character) || {};
  const shirtPalette = [
    hero.shirt_color || '#991b1b',
    '#d97706',
    '#0284c7',
    '#059669',
    '#475569',
    '#7c2d12',
  ];
  const actorCfg = {
    id: `actor_${idx}`,
    skin_color: overrides.skin_color || hero.skin_color || '#cf8e5c',
    shirt_color: overrides.shirt_color || shirtPalette[idx % shirtPalette.length],
    pants_color: overrides.pants_color || hero.pants_color || '#1e293b',
    hat: overrides.hat !== undefined ? overrides.hat : (idx === 0 ? (hero.hat || 'bhadgaunle_topi') : (idx % 2 === 0 ? 'bhadgaunle_topi' : 'dhaka_topi')),
    beard: overrides.beard !== undefined ? overrides.beard : (idx === 0 ? Boolean(hero.beard) : idx % 3 === 1),
    glasses: Boolean(overrides.glasses),
    scale: overrides.scale ?? 0.94,
  };
  return kit.makeActor(actorCfg);
}

function moodToAnim(mood = 'neutral', extra = {}) {
  const m = String(mood || 'neutral').toLowerCase();
  if (m === 'panic' || m === 'fear' || m === 'shocked') return { panic: true, expression: 'shocked', ...extra };
  if (m === 'celebrate' || m === 'joy' || m === 'proud') return { celebrate: true, expression: 'laughing', ...extra };
  if (m === 'angry' || m === 'tense') return { expression: 'angry', gesture: 'point', ...extra };
  if (m === 'confused' || m === 'curious') return { expression: 'confused', gesture: 'shrug', ...extra };
  if (m === 'smug' || m === 'royal') return { expression: 'smug', gesture: 'lean_in', ...extra };
  return { expression: 'neutral', gesture: 'talk', ...extra };
}

function applyCameraPreset(THREE, kit, camera, preset, p, target = [0, 1.0, 0], dist = 6.8) {
  const angleMode = String(preset || 'three_quarter').toLowerCase();
  const tx = target[0];
  const ty = target[1];
  const tz = target[2];

  if (angleMode === 'orbit' || angleMode === 'orbit_reveal') {
    const ang = kit.lerp(-0.55, 0.55, kit.easeInOut(p));
    camera.position.set(tx + Math.sin(ang) * dist, ty + 1.35, tz + Math.cos(ang) * dist);
  } else if (angleMode === 'low_push' || angleMode === 'low_angle') {
    const d = kit.lerp(dist * 1.12, dist * 0.9, kit.easeInOut(p));
    camera.position.set(tx + kit.lerp(1.4, 0.9, p), ty + 0.55, tz + d);
  } else if (angleMode === 'high_wide' || angleMode === 'overhead') {
    const d = kit.lerp(dist * 1.15, dist * 0.95, kit.easeInOut(p));
    camera.position.set(tx + kit.lerp(-1.6, 1.4, p), ty + 2.85, tz + d);
  } else if (angleMode === 'front_track' || angleMode === 'front') {
    const d = kit.lerp(dist * 1.06, dist * 0.92, kit.easeInOut(p));
    camera.position.set(tx + kit.lerp(-0.6, 0.6, p), ty + 1.05, tz + d);
  } else {
    // Classic smooth 3/4 cinematic tracking shot.
    const d = kit.lerp(dist * 1.08, dist * 0.92, kit.easeInOut(p));
    camera.position.set(tx + kit.lerp(2.3, 1.7, p), ty + 1.25, tz + d);
  }
  camera.lookAt(tx, ty, tz);
}

export function buildDioramaScene(THREE, kit, scene, spec = {}, styleBible = {}, duration = 4.0) {
  const archetype = DIORAMA_ARCHETYPES.includes(spec.archetype) ? spec.archetype : 'hero_journey';
  const worldName = spec.world || 'mountain_pass';
  const palette = (styleBible && styleBible.palette) || spec.palette || {};
  const world = kit.makeWorld(worldName, scene, palette);

  const carColor = (styleBible && styleBible.hero_vehicle_color) || '#7f1d1d';
  const accentColor = palette.accent_primary || '#fbbf24';
  const vehicleType = spec.vehicle_type || 'vintage_car';
  const mood = spec.mood || 'neutral';
  const camAngle = spec.camera_angle || 'three_quarter';
  const dir = spec.direction === 'downhill' ? -1 : 1;

  // 1. VEHICLE DRIVE (Hero driving down palace street or mountain trail)
  if (archetype === 'vehicle_drive') {
    const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
    const driver = makeMoodActor(kit, spec, styleBible, 0, { hat: 'royal_crown', beard: true });
    car.mountDriver(driver);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'hero_car');

    const crowd = [];
    const numBystanders = Math.min(2, Math.max(0, Number(spec.actor_count ?? 2) - 1));
    for (let i = 0; i < numBystanders; i++) {
      const side = i % 2 === 0 ? -1 : 1;
      const b = makeMoodActor(kit, spec, styleBible, i + 1);
      b.root.position.set(side * 2.35, 0, i === 0 ? 0.8 : -1.2);
      b.root.rotation.y = side > 0 ? -Math.PI * 0.45 : Math.PI * 0.45;
      scene.add(b.root);
      tagCollider(b.root, 'actor', `bystander_${i}`);
      crowd.push(b);
    }

    let lastZ = -2.4;
    return {
      update(p, t, camera) {
        world.update(t);
        const zPos = kit.lerp(-2.4, 2.4, kit.easeInOut(p));
        const dz = Math.abs(zPos - lastZ);
        lastZ = zPos;
        car.root.position.set(0, Math.abs(Math.sin(t * 14)) * 0.008, zPos);
        car.spinWheels(dz / (car.wheelRadius || 0.32));
        driver.animate(t, { drive: true, ...moodToAnim(mood) });
        for (const [i, b] of crowd.entries()) {
          b.animate(t + i * 0.6, moodToAnim('celebrate'));
        }
        applyCameraPreset(THREE, kit, camera, camAngle, p, [0, 0.95, zPos], 6.4);
      },
    };
  }

  // 2. PORTER CARRY CONVOY (Wide exterior bamboo rig; zero clipping between poles, porters, and car)
  if (archetype === 'porter_carry_convoy') {
    const convoy = new THREE.Group();
    scene.add(convoy);

    const car = kit.makeVehicle('vintage_car', {
      color: carColor,
      trimColor: accentColor,
      convertible: true,
      dismantled: true,
    });
    car.root.position.y = car.carryHeight; // 0.96 shoulder level -> car chassis sits at 1.18+
    car.root.rotation.y = dir < 0 ? Math.PI : 0; // Face exact travel direction (+Z uphill / -Z downhill)
    convoy.add(car.root);
    // Tag car.body specifically so exterior bamboo poles don't false-collide with porter shoulders!
    tagCollider(car.body, 'vehicle', 'carried_car');

    const carryShadow = kit.makeShadowDisc(1.55, 2.35);
    convoy.add(carryShadow);

    const porters = [];
    const yaw = dir < 0 ? Math.PI : 0;
    for (const [idx, slot] of car.porterSlots.entries()) {
      const porter = makeMoodActor(kit, spec, styleBible, idx, { scale: 0.90 });
      porter.root.position.set(slot.x, 0, slot.z);
      porter.root.rotation.y = yaw;
      convoy.add(porter.root);
      tagCollider(porter.root, 'actor', `porter_${idx}`);
      porters.push({ actor: porter, slot });
    }

    return {
      update(p, t, camera) {
        world.update(t);
        const startZ = dir < 0 ? 2.2 : -2.2;
        const endZ = dir < 0 ? -2.2 : 2.2;
        const zPos = kit.lerp(startZ, endZ, kit.easeInOut(p));
        const walkDist = Math.abs(zPos - startZ);
        const bob = Math.abs(Math.sin(walkDist * 3.8)) * 0.035;
        convoy.position.set(0, 0, zPos);
        car.root.position.y = car.carryHeight + bob;
        for (const [idx, item] of porters.entries()) {
          const effectiveSide = yaw === 0 ? item.slot.side : -item.slot.side;
          item.actor.animate(t + idx * 0.12, {
            walk: 0.92,
            walkPhase: walkDist * 3.8 + (idx % 2) * 0.25,
            carrySide: effectiveSide,
            expression: mood === 'panic' ? 'shocked' : 'neutral',
          });
        }
        applyCameraPreset(THREE, kit, camera, camAngle === 'front' ? 'three_quarter' : camAngle, p, [0, 1.05, zPos], 8.2);
      },
    };
  }

  // 3. VEHICLE CLIFF TILT (Rocky mountain slope, dramatic tilt & panicked onlookers safely clear)
  if (archetype === 'vehicle_cliff_tilt') {
    const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
    car.root.position.set(0, 0, 0);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'tilted_car');

    for (const [bx, bz, rad] of [[-1.6, -1.8, 0.55], [1.65, 1.2, 0.5]]) {
      const rock = kit.makeProp('boulder', { radius: rad });
      rock.position.set(bx, 0, bz);
      scene.add(rock);
    }

    const actors = [];
    for (const [idx, [ax, az, ay]] of [
      [-1.75, 1.5, 0.55],
      [1.75, 1.2, -0.55],
    ].entries()) {
      const a = makeMoodActor(kit, spec, styleBible, idx);
      a.root.position.set(ax, 0, az);
      a.root.rotation.y = ay;
      scene.add(a.root);
      tagCollider(a.root, 'actor', `watcher_${idx}`);
      actors.push(a);
    }

    return {
      update(p, t, camera) {
        world.update(t);
        const tilt = Math.sin(p * Math.PI * 1.6) * 0.16;
        car.root.rotation.z = tilt;
        car.root.position.y = Math.abs(Math.sin(tilt)) * 0.18;
        car.spinWheels(0.08);
        for (const [i, a] of actors.entries()) {
          a.animate(t + i * 0.3, moodToAnim('panic'));
        }
        applyCameraPreset(THREE, kit, camera, 'low_push', p, [0, 0.95, 0.3], 6.8);
      },
    };
  }

  // 4. ROADBLOCK HALT (Striped barricade + 2 guards behind, vehicle/travelers halt safely in front)
  if (archetype === 'roadblock_halt') {
    const gate = kit.makeProp('roadblock');
    gate.position.set(0, 0, -1.0);
    scene.add(gate);
    tagCollider(gate, 'prop', 'roadblock');

    const sign = kit.makeProp('sign', { text: spec.sign_text || 'NO ENTRY' });
    sign.position.set(1.38, 0, -1.15);
    scene.add(sign);
    tagCollider(sign, 'prop', 'signpost');

    const guards = [];
    for (const [i, gx] of [-0.95, 0.95].entries()) {
      const g = makeMoodActor(kit, spec, styleBible, i + 1, { hat: 'bhadgaunle_topi', shirt_color: '#991b1b' });
      g.root.position.set(gx, 0, -2.25);
      scene.add(g.root);
      tagCollider(g.root, 'actor', `guard_${i}`);
      guards.push(g);
    }

    const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
    car.root.rotation.y = Math.PI; // Nose & headlights face -Z straight into the roadblock
    const driver = makeMoodActor(kit, spec, styleBible, 0);
    car.mountDriver(driver);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'halted_car');

    let lastZ = 4.2;
    return {
      update(p, t, camera) {
        world.update(t);
        const haltT = kit.easeOut(kit.clamp(p * 1.45, 0, 1));
        const zPos = kit.lerp(4.2, 1.7, haltT);
        const dz = Math.abs(zPos - lastZ);
        lastZ = zPos;
        car.root.position.set(0, 0, zPos);
        car.spinWheels(dz / (car.wheelRadius || 0.32));
        driver.animate(t, { drive: true, expression: p > 0.6 ? 'confused' : 'neutral' });
        for (const [i, g] of guards.entries()) {
          g.animate(t + i * 0.4, { expression: 'angry', gesture: 'point' });
        }
        applyCameraPreset(THREE, kit, camera, camAngle, p, [0.1, 1.0, 0.0], 8.6);
      },
    };
  }

  // 5. WORKSHOP DISMANTLE (Car resting on wooden trestles, removed wheels & mechanics around perimeter)
  if (archetype === 'workshop_dismantle') {
    for (const tz of [-0.85, 0.85]) {
      const tr = kit.makeProp('trestle');
      tr.position.set(0, 0, tz);
      scene.add(tr);
    }

    const car = kit.makeVehicle('vintage_car', {
      color: carColor,
      trimColor: accentColor,
      convertible: true,
      dismantled: true,
    });
    car.root.position.set(0, 0.42, 0);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'workshop_car');

    for (const sx of [-1.72, 1.72]) {
      const wheel = kit.makeProp('spare_wheel', { trimColor: accentColor });
      wheel.position.set(sx, 0, 0.75);
      wheel.rotation.y = sx < 0 ? 0.35 : -0.35;
      scene.add(wheel);
      tagCollider(wheel, 'prop', `spare_${sx}`);
    }

    const spots = [
      [-1.55, -0.7, 0.9],
      [1.55, -0.7, -0.9],
      [0.0, 2.35, Math.PI],
    ];
    const mechanics = [];
    for (const [idx, [mx, mz, myaw]] of spots.entries()) {
      const m = makeMoodActor(kit, spec, styleBible, idx, { hat: 'dhaka_topi', shirt_color: '#b45309' });
      m.root.position.set(mx, 0, mz);
      m.root.rotation.y = myaw;
      scene.add(m.root);
      tagCollider(m.root, 'actor', `mechanic_${idx}`);
      mechanics.push(m);
    }

    return {
      update(p, t, camera) {
        world.update(t);
        for (const [i, m] of mechanics.entries()) {
          m.animate(t + i * 0.5, { expression: 'neutral', gesture: i % 2 === 0 ? 'lean_in' : 'point' });
        }
        applyCameraPreset(THREE, kit, camera, 'orbit', p, [0, 0.95, 0.2], 7.4);
      },
    };
  }

  // 6. DOKO TREK CONVOY (Porters wearing mounted doko baskets with petrol cans, spaced >= 1.6 units)
  if (archetype === 'doko_trek_convoy') {
    const porters = [];
    const positions = [
      [0.0, 2.0],
      [-0.55, 0.1],
      [0.55, -1.8],
    ];
    for (const [idx, [px, pz]] of positions.entries()) {
      const actor = makeMoodActor(kit, spec, styleBible, idx, { hat: 'dhaka_topi' });
      kit.mountDoko(actor, 'petrol_cans');
      actor.root.position.set(px, 0, pz);
      actor.root.rotation.y = Math.PI * 0.96; // Marching up trail away/diagonal toward horizon or camera
      scene.add(actor.root);
      tagCollider(actor.root, 'actor', `doko_porter_${idx}`);
      porters.push({ actor, baseX: px, baseZ: pz });
    }

    return {
      update(p, t, camera) {
        world.update(t);
        const shift = kit.lerp(-1.6, 1.4, kit.easeInOut(p));
        const walkDist = Math.abs(shift + 1.6);
        for (const [i, item] of porters.entries()) {
          item.actor.root.position.set(item.baseX, 0, item.baseZ + shift);
          // Face forward (+Z) with slight diagonal yaw so feet walk forward while side-3/4 dokos & red petrol cans show!
          item.actor.root.rotation.y = 0.22;
          item.actor.animate(t + i * 0.25, { walk: 0.9, walkPhase: walkDist * 4.0 + i * 0.4, gesture: 'talk' });
        }
        camera.position.set(kit.lerp(4.4, 3.8, p), 1.95, shift + 4.4);
        camera.lookAt(0, 1.05, shift);
      },
    };
  }

  // 7. MUSEUM SHOWCASE (Hero vehicle centered flush on marble pedestal with stanchions & orbit)
  if (archetype === 'museum_showcase') {
    const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
    car.root.position.set(0, 0.34, 0);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'museum_car');

    const visitors = [];
    for (const [idx, [vx, vz]] of [[-2.6, 1.2], [2.6, -1.0]].entries()) {
      const v = makeMoodActor(kit, spec, styleBible, idx + 1);
      v.root.position.set(vx, 0, vz);
      v.root.rotation.y = vx < 0 ? 1.1 : -1.1;
      scene.add(v.root);
      tagCollider(v.root, 'actor', `visitor_${idx}`);
      visitors.push(v);
    }

    return {
      update(p, t, camera) {
        world.update(t);
        for (const [i, v] of visitors.entries()) {
          v.animate(t + i * 0.5, { expression: 'smug', gesture: 'point' });
        }
        applyCameraPreset(THREE, kit, camera, 'orbit', p, [0, 1.05, 0], 6.6);
      },
    };
  }

  // 8. PALACE INSPECTION (Parked car with optional hood smoke + inspectors standing clear in front)
  if (archetype === 'palace_inspection') {
    const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
    car.root.position.set(0, 0, -0.8);
    scene.add(car.root);
    tagCollider(car.body, 'vehicle', 'parked_car');

    const puffs = [];
    if (spec.smoke) {
      const sMat = kit.mat('#cbd5e1', 'clay');
      for (let i = 0; i < 6; i++) {
        const s = new THREE.Mesh(new THREE.SphereGeometry(0.11 + (i % 3) * 0.03, 10, 10), sMat);
        scene.add(s);
        puffs.push({ mesh: s, offset: i / 6 });
      }
    }

    const inspectors = [];
    for (const [idx, [ix, iz, iyaw]] of [
      [-1.3, 1.75, 2.65],
      [1.3, 1.75, -2.65],
      [0.0, 2.45, Math.PI],
    ].entries()) {
      const a = makeMoodActor(kit, spec, styleBible, idx, { hat: idx === 0 ? 'royal_crown' : 'bhadgaunle_topi' });
      a.root.position.set(ix, 0, iz);
      a.root.rotation.y = iyaw;
      scene.add(a.root);
      tagCollider(a.root, 'actor', `inspector_${idx}`);
      inspectors.push(a);
    }

    return {
      update(p, t, camera) {
        world.update(t);
        for (const pObj of puffs) {
          const cycle = (t * 0.8 + pObj.offset) % 1.0;
          pObj.mesh.position.set(Math.sin(t * 2 + pObj.offset * 6) * 0.18, 0.95 + cycle * 1.15, 0.05);
          pObj.mesh.scale.setScalar(0.55 + cycle * 0.85);
        }
        for (const [i, a] of inspectors.entries()) {
          a.animate(t + i * 0.4, moodToAnim(i === 0 ? 'angry' : mood));
        }
        applyCameraPreset(THREE, kit, camera, camAngle, p, [0, 1.0, 0.4], 7.4);
      },
    };
  }

  // 9. AIRPLANE FLIGHT (Twin-prop airplane banking smoothly with spinning propellers)
  if (archetype === 'airplane_flight') {
    const plane = kit.makeVehicle('airplane', { color: '#f8fafc', trimColor: carColor });
    scene.add(plane.root);
    tagCollider(plane.body, 'vehicle', 'airplane');

    return {
      update(p, t, camera) {
        world.update(t);
        const zPos = kit.lerp(-3.2, 3.2, kit.easeInOut(p));
        const yPos = kit.lerp(0.0, 1.45, kit.easeInOut(p));
        plane.root.position.set(Math.sin(p * Math.PI) * 0.35, yPos, zPos);
        plane.root.rotation.set(-0.10, Math.sin(p * Math.PI) * 0.15, -Math.sin(p * Math.PI) * 0.14);
        plane.spinWheels(0.45);
        applyCameraPreset(THREE, kit, camera, 'three_quarter', p, [0, yPos + 0.65, zPos], 6.4);
      },
    };
  }

  // 10. CROWD REACTION (Well-spaced group formation fitting comfortably inside 9:16 portrait frame)
  if (archetype === 'crowd_reaction') {
    const spots = [
      [-1.08, 1.25, 0.22],
      [-0.45, -0.35, 0.10],
      [0.45, -0.35, -0.10],
      [1.08, 1.25, -0.22],
    ];
    const crowd = [];
    for (const [idx, [cx, cz, cyaw]] of spots.entries()) {
      const a = makeMoodActor(kit, spec, styleBible, idx);
      a.root.position.set(cx, 0, cz);
      a.root.rotation.y = cyaw;
      scene.add(a.root);
      tagCollider(a.root, 'actor', `crowd_${idx}`);
      crowd.push(a);
    }

    return {
      update(p, t, camera) {
        world.update(t);
        for (const [i, a] of crowd.entries()) {
          a.animate(t + i * 0.25, moodToAnim(mood));
        }
        applyCameraPreset(THREE, kit, camera, 'front_track', p, [0, 1.0, 0.45], 8.2);
      },
    };
  }

  // 12. DRAMATIC REVEAL (Clean pedestal + car or 3D signboard spotlight showcase)
  if (archetype === 'dramatic_reveal') {
    const ped = kit.makeProp('pedestal');
    scene.add(ped);

    let focusY = 0.95;
    if (spec.sign_text) {
      const sign = kit.makeProp('sign', { text: spec.sign_text });
      sign.position.set(0, 0.34, 0);
      sign.scale.setScalar(1.35);
      scene.add(sign);
      tagCollider(sign, 'prop', 'reveal_sign');
      focusY = 1.65;
    } else {
      const car = kit.makeVehicle(vehicleType, { color: carColor, trimColor: accentColor, convertible: true });
      car.root.position.set(0, 0.34, 0);
      scene.add(car.root);
      tagCollider(car.body, 'vehicle', 'reveal_car');
    }

    return {
      update(p, t, camera) {
        world.update(t);
        applyCameraPreset(THREE, kit, camera, 'orbit', p, [0, focusY, 0], kit.lerp(6.8, 5.2, kit.easeOut(p)));
      },
    };
  }

  // 11. HERO JOURNEY (Default fallback: 1-2 characters walking smoothly along the trail)
  const heroActors = [];
  const heroSpots = Number(spec.actor_count ?? 1) > 1 ? [[-0.65, 0.4], [0.65, -0.6]] : [[0, 0]];
  for (const [idx, [hx, hz]] of heroSpots.entries()) {
    const a = makeMoodActor(kit, spec, styleBible, idx);
    a.root.position.set(hx, 0, hz);
    scene.add(a.root);
    tagCollider(a.root, 'actor', `traveler_${idx}`);
    heroActors.push({ actor: a, baseX: hx, baseZ: hz });
  }

  return {
    update(p, t, camera) {
      world.update(t);
      const travel = kit.lerp(-1.4, 1.6, kit.easeInOut(p));
      for (const [i, item] of heroActors.entries()) {
        item.actor.root.position.set(item.baseX, 0, item.baseZ + travel);
        item.actor.animate(t + i * 0.35, { walk: 0.75, walkPhase: Math.abs(travel + 1.4) * 4.0, ...moodToAnim(mood) });
      }
      applyCameraPreset(THREE, kit, camera, camAngle, p, [0, 1.0, travel], 6.0);
    },
  };
}
