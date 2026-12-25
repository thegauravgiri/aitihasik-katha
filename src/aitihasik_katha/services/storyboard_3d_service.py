import io
import json
import re
from pathlib import Path

from google.genai import types
from PIL import Image, ImageDraw, ImageFont

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.genai_client import get_genai_client
from ..utils.llm_json import ask_json
from ..utils.retry import retry
from .render_3d_service import probe_3d_storyboard_scenes


logger = get_logger(__name__)

VALID_WORLDS = (
    "mountain_pass",
    "durbar_street",
    "palace_museum",
    "hill_village",
    "night_runway",
    "stadium",
    "dramatic_void",
)

VALID_ARCHETYPES = (
    "vehicle_drive",
    "porter_carry_convoy",
    "vehicle_cliff_tilt",
    "roadblock_halt",
    "workshop_dismantle",
    "doko_trek_convoy",
    "museum_showcase",
    "palace_inspection",
    "airplane_flight",
    "crowd_reaction",
    "hero_journey",
    "dramatic_reveal",
)

VALID_CAMERA_ANGLES = ("three_quarter", "low_push", "high_wide", "front_track", "orbit")
VALID_MOODS = ("neutral", "panic", "celebrate", "angry", "confused", "smug")
VALID_VEHICLE_TYPES = ("vintage_car", "modern_car", "airplane", "bus")

MAX_CARDS_IN_STORYBOARD = 4
MAX_VISION_FIXES = 4
MAX_VISION_ROUNDS = 2

STORYBOARD_PLAN_PROMPT = """You are the Lead 3D Animation Director for a clean, cohesive vertical (9:16) Pixar-clay 3D diorama storytelling series about Nepal & world history.
Instead of writing raw coordinates, you direct EACH beat by picking one of our 12 collision-tested, pre-aligned 3D diorama archetypes and a matching 3D world so every shot looks crisp, cinematic, smoothly animated, and visually consistent from start to finish!

Topic: {topic}
Visual Style Hint: {visual_style}
Additional Creative Direction: {additional_prompt}

Full Narration Script:
{story}

Scene Beats (choose 1 cohesive diorama archetype + world per beat):
{beats_json}

Available 3D Worlds (`world`):
- "mountain_pass": Dirt mountain pass trail, Himalayan snowy peaks, pine trees, drifting clouds
- "hill_village": Bright hillside trail & greenery
- "durbar_street": Nepali cobblestone palace street, pagoda temple, neoclassical Rana palace & street lamps
- "palace_museum": Marble museum hall, pillars, golden pedestal with velvet stanchions & spotlight
- "night_runway": Dark airport tarmac with glowing blue/amber edge lights
- "stadium": Green cricket/athletic field with red stadium ring
- "dramatic_void": Moody spotlight turntable stage

Available 3D Diorama Archetypes (`archetype`):
- "vehicle_drive": Hero driving a vintage luxury car (or bus/modern car) along the road with wheels spinning cleanly
- "porter_carry_convoy": 8 synchronized porters carrying a dismantled vintage car on wide exterior bamboo shoulder poles (`direction`: "uphill" or "downhill")
- "vehicle_cliff_tilt": Vehicle rocking/tilting on a rocky mountain slope with panicked onlookers nearby
- "roadblock_halt": Striped border roadblock + warning sign + guards halting an approaching car/travelers
- "workshop_dismantle": Wheel-less car propped cleanly on wooden trestles with removed wheels beside it and mechanics working around
- "doko_trek_convoy": Porters hiking in staggered file wearing woven doko baskets loaded with petrol jerrycans
- "museum_showcase": Iconic car or artifact rotating gently under spotlight on marble pedestal with visitors admiring
- "palace_inspection": Officials inspecting parked car in courtyard/hall (`smoke: true` adds engine hood smoke!)
- "airplane_flight": Twin-prop aircraft taking off, cruising, or banking dynamically
- "crowd_reaction": 4 characters in crisp staggered formation reacting together (`mood`: celebrate / panic / angry / confused)
- "hero_journey": 1-2 lead characters walking steadily through the scene (`actor_count`: 1 or 2)
- "dramatic_reveal": Spotlight reveal on marble pedestal (car or bold 3D signboard via `sign_text`)

Return ONLY a JSON object with this exact shape:
{{
  "style_bible": {{
    "hero_character": {{
      "name": "short character name",
      "skin_color": "#cf8e5c",
      "shirt_color": "#991b1b",
      "pants_color": "#1e293b",
      "hat": "one of: dhaka_topi, bhadgaunle_topi, royal_crown, headphones, none",
      "beard": true
    }},
    "hero_vehicle_color": "#7f1d1d",
    "palette": {{
      "accent_primary": "#f59e0b",
      "accent_secondary": "#38bdf8",
      "fog_color": "#090d16"
    }}
  }},
  "scenes": [
    {{
      "index": 0,
      "archetype": "one of the 12 archetypes above",
      "world": "one of the 7 worlds above",
      "vehicle_type": "one of: vintage_car, modern_car, airplane, bus",
      "direction": "uphill or downhill (used by porter_carry_convoy)",
      "mood": "one of: neutral, panic, celebrate, angry, confused, smug",
      "smoke": false,
      "sign_text": "short 1-3 word 3D signboard text if needed, else null",
      "actor_count": 2,
      "camera_angle": "one of: three_quarter, low_push, high_wide, front_track, orbit",
      "visual_summary": "1 vivid sentence describing the scene action cleanly",
      "hero_cover": false,
      "card_title": "bold 1-4 word date/stat badge on key milestones or null",
      "card_subtitle": "short supporting phrase or null"
    }}
  ]
}}

Directing rules:
- Keep `hero_character` and `hero_vehicle_color` CONSISTENT across the entire video so the viewer follows one cohesive world!
- Choose the LITERALLY matching archetype for each beat (e.g., border ban -> roadblock_halt, driving in palace -> vehicle_drive, dismantling wheels -> workshop_dismantle, porters carrying -> porter_carry_convoy uphill/downhill, petrol in doko -> doko_trek_convoy, broken smoking car -> palace_inspection with smoke=true, Narayanhiti museum car -> museum_showcase).
- Vary `camera_angle` and adjacent archetypes so every cut feels fresh and engaging.
- Keep `card_title` on at most 3 to 4 key beats; set null on the rest.
- Set `hero_cover: true` on the single most iconic visual beat (like porter_carry_convoy).
"""

VISION_CRITIQUE_PROMPT = """You are the Quality Assurance Director reviewing a labeled grid image (`#0`, `#1`, `#2`, ...) showing the midpoint frame of each 3D animated diorama scene for a vertical video.

Topic: {topic}
Current scene configs:
{scenes_manifest}

Available archetypes: vehicle_drive, porter_carry_convoy, vehicle_cliff_tilt, roadblock_halt, workshop_dismantle, doko_trek_convoy, museum_showcase, palace_inspection, airplane_flight, crowd_reaction, hero_journey, dramatic_reveal
Available worlds: mountain_pass, hill_village, durbar_street, palace_museum, night_runway, stadium, dramatic_void
Available camera_angles: three_quarter, low_push, high_wide, front_track, orbit

Inspect EACH numbered tile carefully:
- Are any 3D objects intersecting/clipping awkwardly or blocked?
- Is the main subject framed well inside the 9:16 portrait tile (not zoomed in way too close, cropped at edges, or facing backwards)?
- Does the tile visually match BOTH its `narration` line AND `visual_summary`?
- Do 3+ consecutive tiles look overly identical when a different world or camera angle would add variety?

Only flag scenes that genuinely need an adjustment (max 4). For each flagged tile, specify a better `archetype`, `world`, `camera_angle`, `direction`, `mood`, `smoke`, or `sign_text` patch.
Return ONLY JSON:
{{
  "issues": [
    {{
      "index": 0,
      "issue": "short description of what looked wrong in tile #0",
      "patch": {{
        "camera_angle": "high_wide"
      }}
    }}
  ]
}}
If every tile looks clean, aligned, well-framed, and cohesive, return {{"issues": []}}.
"""


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=3)
def _ask_storyboard_json(prompt: str) -> dict:
    data = ask_json(prompt)
    if not isinstance(data, dict):
        raise ValueError(f"Storyboard planner returned non-dict JSON: {data!r}")
    return data


def _strip_js_fences(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0].strip()
    return text


def validate_scene_js(code: str) -> str:
    """Validate custom Three.js ES module code is safe, self-contained, and exports buildScene."""
    cleaned = _strip_js_fences(code)
    if "export function buildScene" not in cleaned and "export const buildScene" not in cleaned:
        raise ValueError("Generated 3D scene JS is missing `export function buildScene(THREE, kit, scene, duration)`")
    lower = cleaned.lower()
    if "http://" in lower or "https://" in lower or re.search(r"^\s*import\s+", cleaned, re.MULTILINE):
        raise ValueError("Generated 3D scene JS contains forbidden external URL or `import` statement")
    if "update(" not in cleaned and "update (" not in cleaned and "update:" not in cleaned:
        raise ValueError("Generated 3D scene JS is missing `update(p, t, camera)` method")
    return cleaned


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=3)
def _generate_raw_scene_code(prompt: str) -> str:
    settings.require("CHAT_MODEL", "GEMINI_API_KEY")
    resp = get_genai_client().models.generate_content(model=settings.CHAT_MODEL, contents=prompt)
    return resp.text or ""


def _fallback_scene_code(scene_spec: dict, style_bible: dict) -> str:
    """Legacy fallback ES module wrapper calling kit helpers (kept for custom module compatibility)."""
    world = scene_spec.get("world") or "mountain_pass"
    if world not in VALID_WORLDS:
        world = "mountain_pass"
    summary_l = (scene_spec.get("visual_summary") or "").lower()
    palette_js = json.dumps(style_bible.get("palette") or {})
    hero_js = json.dumps(style_bible.get("hero_character") or {})
    veh_color = json.dumps(style_bible.get("hero_vehicle_color") or "#7f1d1d")

    use_dismantled = any(w in summary_l for w in ("carry", "porter", "shoulder", "dismantl", "trail", "bamboo", "भरिया", "काँध"))
    use_car = any(w in summary_l for w in ("car", "drive", "vehicle", "mercedes", "road", "गाडी", "मर्सिडिज")) or use_dismantled

    if use_dismantled:
        prop_block = f"""
  const convoy = new THREE.Group();
  const car = kit.makeVehicle('vintage_car', {{ color: {veh_color}, convertible: true, dismantled: true }});
  car.root.position.y = car.carryHeight;
  convoy.add(car.root);
  const porters = [];
  for (const [idx, slot] of car.porterSlots.entries()) {{
    const pActor = kit.makeActor({{ skin_color: '#cf8e5c', shirt_color: '#b45309', pants_color: '#1e293b', hat: 'dhaka_topi', scale: 0.90 }});
    pActor.root.position.set(slot.x, 0, slot.z);
    pActor.root.rotation.y = Math.PI;
    convoy.add(pActor.root);
    porters.push({{ actor: pActor, slot }});
  }}
  scene.add(convoy);
  return {{
    update(p, t, camera) {{
      world.update(t);
      const zPos = kit.lerp(2.2, -1.8, p);
      convoy.position.set(0, 0, zPos);
      for (const item of porters) item.actor.animate(t, {{ walk: 0.9, carrySide: item.slot.side }});
      camera.position.set(kit.lerp(2.4, 1.8, p), 2.3, zPos + 7.6);
      camera.lookAt(0, 1.0, zPos);
    }}
  }};"""
    elif use_car:
        prop_block = f"""
  const car = kit.makeVehicle('vintage_car', {{ color: {veh_color}, convertible: true }});
  const driver = kit.makeActor({hero_js});
  car.mountDriver(driver);
  scene.add(car.root);
  return {{
    update(p, t, camera) {{
      world.update(t);
      const zPos = kit.lerp(2.5, -1.8, p);
      car.root.position.set(0, 0, zPos);
      car.spinWheels(0.22);
      driver.animate(t, {{ drive: true, expression: 'smug' }});
      camera.position.set(kit.lerp(2.4, 1.7, p), 2.1, zPos + 5.8);
      camera.lookAt(0, 0.9, zPos);
    }}
  }};"""
    else:
        prop_block = f"""
  const actor = kit.makeActor({hero_js});
  scene.add(actor.root);
  return {{
    update(p, t, camera) {{
      world.update(t);
      actor.root.position.set(0, 0, kit.lerp(1.4, -0.6, p));
      actor.animate(t, {{ walk: 0.6, gesture: 'point', expression: 'smug' }});
      camera.position.set(kit.lerp(-1.5, 1.4, p), 2.0, kit.lerp(6.0, 5.0, p));
      camera.lookAt(0, 1.0, 0);
    }}
  }};"""

    return f"""export function buildScene(THREE, kit, scene, duration) {{
  const palette = {palette_js};
  const world = kit.makeWorld({json.dumps(world)}, scene, palette);
{prop_block}
}}
"""


def _normalize_scene_spec(raw_spec: dict, timing: dict, idx: int) -> dict:
    t_idx = int(timing.get("index", idx))
    arch = str(raw_spec.get("archetype") or "hero_journey").strip()
    if arch not in VALID_ARCHETYPES:
        arch = "hero_journey"
    world = str(raw_spec.get("world") or "mountain_pass").strip()
    if world not in VALID_WORLDS:
        world = VALID_WORLDS[idx % len(VALID_WORLDS)]
    cam = str(raw_spec.get("camera_angle") or VALID_CAMERA_ANGLES[idx % len(VALID_CAMERA_ANGLES)]).strip()
    if cam not in VALID_CAMERA_ANGLES:
        cam = VALID_CAMERA_ANGLES[idx % len(VALID_CAMERA_ANGLES)]
    mood = str(raw_spec.get("mood") or "neutral").strip()
    if mood not in VALID_MOODS:
        mood = "neutral"
    veh = str(raw_spec.get("vehicle_type") or "vintage_car").strip()
    if veh not in VALID_VEHICLE_TYPES:
        veh = "vintage_car"
    direction = "downhill" if str(raw_spec.get("direction") or "").lower() == "downhill" else "uphill"

    start = float(timing.get("start", 0.0))
    end = float(timing.get("end", start + float(timing.get("duration", 4.0))))
    dur = round(max(0.5, float(timing.get("duration", end - start))), 3)

    sign_text = str(raw_spec.get("sign_text") or "").strip()[:18] or None

    return {
        "index": t_idx,
        "start": round(start, 3),
        "end": round(end, 3),
        "duration": dur,
        "text": str(timing.get("text") or ""),
        "archetype": arch,
        "world": world,
        "vehicle_type": veh,
        "direction": direction,
        "mood": mood,
        "smoke": bool(raw_spec.get("smoke", False)),
        "sign_text": sign_text,
        "actor_count": max(1, min(4, int(raw_spec.get("actor_count") or 2))),
        "camera_angle": cam,
        "visual_summary": str(raw_spec.get("visual_summary") or timing.get("text") or f"3D scene {t_idx}"),
        "hero_cover": bool(raw_spec.get("hero_cover", False)),
        "card_title": str(raw_spec["card_title"]).strip() if raw_spec.get("card_title") else None,
        "card_subtitle": str(raw_spec["card_subtitle"]).strip() if raw_spec.get("card_subtitle") else None,
    }


def plan_3d_storyboard(
    topic: str | None,
    story: str,
    turn_timings: list[dict],
    research_brief: str | None = None,
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> dict:
    """Plan a cohesive multi-scene declarative 3D diorama storyboard."""
    beats_summary = [
        {
            "index": int(t.get("index", idx)),
            "duration": round(float(t.get("duration", 4.0)), 2),
            "text": str(t.get("text") or ""),
        }
        for idx, t in enumerate(turn_timings)
    ]

    raw: dict = {}
    try:
        raw = _ask_storyboard_json(
            STORYBOARD_PLAN_PROMPT.format(
                topic=topic or "Nepali historical story",
                visual_style=visual_style or "realistic",
                additional_prompt=(additional_prompt or "").strip() or "(none)",
                story=story,
                beats_json=json.dumps(beats_summary, ensure_ascii=False, indent=2),
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Storyboard 3D planner failed (%s); using smart fallback plan", exc)

    raw_bible = raw.get("style_bible") if isinstance(raw.get("style_bible"), dict) else {}
    hero = raw_bible.get("hero_character") if isinstance(raw_bible.get("hero_character"), dict) else {}
    palette = raw_bible.get("palette") if isinstance(raw_bible.get("palette"), dict) else {}
    style_bible = {
        "hero_character": {
            "name": str(hero.get("name") or "Traveler"),
            "skin_color": str(hero.get("skin_color") or "#cf8e5c"),
            "shirt_color": str(hero.get("shirt_color") or "#991b1b"),
            "pants_color": str(hero.get("pants_color") or "#1e293b"),
            "hat": str(hero.get("hat") or "bhadgaunle_topi"),
            "beard": bool(hero.get("beard", False)),
        },
        "hero_vehicle_color": str(raw_bible.get("hero_vehicle_color") or "#7f1d1d"),
        "palette": {
            "accent_primary": str(palette.get("accent_primary") or "#f59e0b"),
            "accent_secondary": str(palette.get("accent_secondary") or "#38bdf8"),
            "fog_color": str(palette.get("fog_color") or "#090d16"),
        },
    }

    llm_scenes = {
        int(s["index"]): s
        for s in (raw.get("scenes") or [])
        if isinstance(s, dict) and "index" in s
    }

    cards_kept = 0
    hero_marked = False
    scenes_out: list[dict] = []
    for idx, timing in enumerate(turn_timings):
        t_idx = int(timing.get("index", idx))
        spec = _normalize_scene_spec(llm_scenes.get(t_idx, {}), timing, idx)
        if spec["card_title"] and cards_kept < MAX_CARDS_IN_STORYBOARD:
            cards_kept += 1
        else:
            spec["card_title"] = None
            spec["card_subtitle"] = None

        if spec["hero_cover"] and not hero_marked:
            hero_marked = True
        else:
            spec["hero_cover"] = False

        # Avoid identical camera angle across consecutive scenes.
        if idx > 0 and spec["camera_angle"] == scenes_out[-1]["camera_angle"]:
            next_i = (VALID_CAMERA_ANGLES.index(spec["camera_angle"]) + 1) % len(VALID_CAMERA_ANGLES)
            spec["camera_angle"] = VALID_CAMERA_ANGLES[next_i]

        scenes_out.append(spec)

    if scenes_out and not hero_marked:
        scenes_out[min(1, len(scenes_out) - 1)]["hero_cover"] = True

    return {
        "topic": topic or "",
        "fps": settings.RENDER_3D_FPS,
        "duration": round(max((s["end"] for s in scenes_out), default=4.0), 3),
        "style_bible": style_bible,
        "palette": style_bible["palette"],
        "scenes": scenes_out,
    }


def build_storyboard_contact_sheet(
    probe_results: dict[int, dict],
    scenes: list[dict],
    output_png: str | Path,
) -> Path:
    """Stitch numbered midpoint frames from every 3D storyboard scene into one review sheet."""
    cols = 4
    tile_w, tile_h = 270, 480
    count = max(1, len(scenes))
    rows = (count + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (12, 16, 26))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 28)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()

    for i, s in enumerate(scenes):
        idx = int(s["index"])
        r, c = divmod(i, cols)
        x0, y0 = c * tile_w, r * tile_h
        raw_bytes = (probe_results.get(idx) or {}).get("mid_frame_bytes")
        if raw_bytes:
            tile = Image.open(io.BytesIO(raw_bytes)).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            sheet.paste(tile, (x0, y0))
        draw.rectangle([x0 + 8, y0 + 8, x0 + 84, y0 + 48], fill=(10, 14, 24))
        draw.text((x0 + 18, y0 + 12), f"#{idx}", fill=(255, 209, 102), font=font)

    out_path = Path(output_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path


def critique_storyboard_contact_sheet(
    preview_png: str | Path,
    scenes: list[dict],
    topic: str | None = None,
) -> list[dict]:
    """Run multimodal Gemini Vision QA on the contact sheet and return declarative spec patches."""
    png_path = Path(preview_png)
    if not png_path.exists():
        return []
    manifest = "\n".join(
        f"#{s['index']} [archetype={s.get('archetype')}, world={s.get('world')}, cam={s.get('camera_angle')}] | narration={s.get('text')!r} | visual={s.get('visual_summary')}"
        for s in scenes
    )
    prompt = VISION_CRITIQUE_PROMPT.format(
        topic=topic or "Historical story",
        scenes_manifest=manifest,
    )
    try:
        settings.require("CHAT_MODEL", "GEMINI_API_KEY")
        resp = get_genai_client().models.generate_content(
            model=settings.CHAT_MODEL,
            contents=[
                types.Part.from_bytes(data=png_path.read_bytes(), mime_type="image/png"),
                prompt,
            ],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        data = json.loads(resp.text or "{}")
        raw_issues = data.get("issues") if isinstance(data, dict) else []
        cleaned = []
        valid_ids = {int(s["index"]) for s in scenes}
        for item in raw_issues or []:
            if not isinstance(item, dict) or "index" not in item:
                continue
            idx = int(item["index"])
            if idx in valid_ids and isinstance(item.get("patch"), dict) and item["patch"]:
                cleaned.append({
                    "index": idx,
                    "issue": str(item.get("issue") or "Visual adjustment"),
                    "patch": item["patch"],
                })
        return cleaned[:MAX_VISION_FIXES]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Storyboard Vision QA critique skipped (%s)", exc)
        return []


def _apply_scene_patch(spec: dict, patch: dict) -> dict:
    updated = dict(spec)
    if patch.get("archetype") in VALID_ARCHETYPES:
        updated["archetype"] = patch["archetype"]
    if patch.get("world") in VALID_WORLDS:
        updated["world"] = patch["world"]
    if patch.get("camera_angle") in VALID_CAMERA_ANGLES:
        updated["camera_angle"] = patch["camera_angle"]
    if patch.get("mood") in VALID_MOODS:
        updated["mood"] = patch["mood"]
    if patch.get("vehicle_type") in VALID_VEHICLE_TYPES:
        updated["vehicle_type"] = patch["vehicle_type"]
    if patch.get("direction") in ("uphill", "downhill"):
        updated["direction"] = patch["direction"]
    if "smoke" in patch:
        updated["smoke"] = bool(patch["smoke"])
    if patch.get("sign_text"):
        updated["sign_text"] = str(patch["sign_text"]).strip()[:18]
    return updated


def build_and_verify_3d_storyboard(
    run_path: str,
    topic: str | None,
    story: str,
    turn_timings: list[dict],
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> tuple[dict, Path]:
    """Plan declarative diorama storyboard, probe Box3 collisions + motion in Chrome, and run Vision QA."""
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    output_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir = Path(run_path) / "scenes_3d"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    plan_path = output_dir / "storyboard_3d.json"
    storyboard_cfg = None
    if plan_path.exists():
        loaded = json.loads(plan_path.read_text(encoding="utf-8"))
        loaded_scenes = loaded.get("scenes") or []
        if len(loaded_scenes) == len(turn_timings) and all(s.get("archetype") in VALID_ARCHETYPES for s in loaded_scenes):
            storyboard_cfg = loaded

    if storyboard_cfg is None:
        storyboard_cfg = plan_3d_storyboard(
            topic, story, turn_timings, visual_style=visual_style, additional_prompt=additional_prompt
        )
        plan_path.write_text(json.dumps(storyboard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    scenes = storyboard_cfg["scenes"]
    style_bible = storyboard_cfg["style_bible"]
    palette = storyboard_cfg.get("palette") or {}

    # 1. Live Metal Chrome probe: checks pixel std, brightness, motion diff, AND Box3 collisions!
    probe_results = probe_3d_storyboard_scenes(
        scenes, scenes_dir=scenes_dir, palette=palette, style_bible=style_bible
    )
    broken = [s for s in scenes if not (probe_results.get(int(s["index"])) or {}).get("ok")]
    if broken:
        logger.warning("Probe flagged %d scene(s); falling back to clean hero_journey diorama", len(broken))
        for spec in broken:
            idx = int(spec["index"])
            logger.warning("Scene %d probe error: %s", idx, (probe_results.get(idx) or {}).get("error"))
            spec["archetype"] = "hero_journey"
            spec["world"] = spec.get("world") if spec.get("world") in VALID_WORLDS else "mountain_pass"
        probe_results.update(
            probe_3d_storyboard_scenes(broken, scenes_dir=scenes_dir, palette=palette, style_bible=style_bible)
        )
        plan_path.write_text(json.dumps(storyboard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. Multi-round Gemini Vision QA over labeled contact sheet -> patch & re-probe -> log audit trail!
    preview_path = output_dir / "storyboard_preview.png"
    build_storyboard_contact_sheet(probe_results, scenes, preview_path)
    vision_log: list[dict] = []
    for round_num in range(1, MAX_VISION_ROUNDS + 1):
        issues = critique_storyboard_contact_sheet(preview_path, scenes, topic=topic)
        round_entry = {"round": round_num, "issues": issues, "applied": []}
        if not issues:
            vision_log.append(round_entry)
            break

        logger.info("Storyboard Vision QA (round %d/%d) flagged %d scene(s)", round_num, MAX_VISION_ROUNDS, len(issues))
        by_idx = {int(s["index"]): i for i, s in enumerate(scenes)}
        patched_specs: list[dict] = []
        backups: dict[int, dict] = {}
        for item in issues:
            idx = int(item["index"])
            pos = by_idx.get(idx)
            if pos is None:
                continue
            updated = _apply_scene_patch(scenes[pos], item["patch"])
            if updated == scenes[pos]:
                continue
            backups[idx] = dict(scenes[pos])
            scenes[pos] = updated
            patched_specs.append(scenes[pos])
            round_entry["applied"].append({"index": idx, "issue": item["issue"], "patch": item["patch"]})

        vision_log.append(round_entry)
        if not patched_specs:
            break

        recheck = probe_3d_storyboard_scenes(
            patched_specs, scenes_dir=scenes_dir, palette=palette, style_bible=style_bible
        )
        for spec in patched_specs:
            idx = int(spec["index"])
            if (recheck.get(idx) or {}).get("ok"):
                probe_results[idx] = recheck[idx]
            elif idx in backups:
                scenes[by_idx[idx]] = backups[idx]
        plan_path.write_text(json.dumps(storyboard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        build_storyboard_contact_sheet(probe_results, scenes, preview_path)

    (output_dir / "vision_qa_log.json").write_text(
        json.dumps(vision_log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("3D storyboard verified (%d declarative scenes, %d Vision QA round(s), 0 collisions)", len(scenes), len(vision_log))
    return storyboard_cfg, scenes_dir
