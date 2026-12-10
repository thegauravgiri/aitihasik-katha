import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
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
MAX_CARDS_IN_STORYBOARD = 4
MAX_REPAIR_ATTEMPTS = 2
MAX_VISION_FIXES = 4

STORYBOARD_PLAN_PROMPT = """You are the Lead 3D Animation Director for a viral vertical (9:16) Pixar-clay / diorama animated storytelling series about Nepal & world history.
We have an offline Three.js 3D engine where EVERY narration sentence has its own animated 3D diorama scene (vehicles driving, characters acting/carrying/running, mountain passes, palaces, airplanes, stadiums, dramatic twists — NEVER a talking-head podcast studio!).

Topic: {topic}
Visual Style Hint: {visual_style}
Additional Creative Direction: {additional_prompt}

Full Narration Script:
{story}

Scene Beats (one 3D animated diorama per beat):
{beats_json}

Available 3D Worlds (pick one per beat):
- "mountain_pass" (dirt mountain trail, Himalayan snowy peaks, pine trees, drifting clouds)
- "hill_village" (bright Himalayan hillside trail, greenery, village atmosphere)
- "durbar_street" (Nepali cobblestone street, pagoda temple, white Rana palace in distance, street lamps)
- "palace_museum" (marble palace hall, stone columns, golden pedestal & velvet stanchions, dramatic museum spotlight)
- "night_runway" (dark tarmac strip with glowing runway edge lights)
- "stadium" (green pitch with red stadium ring)
- "dramatic_void" (moody theatrical stage with glowing ring)

Return ONLY a JSON object with this exact schema:
{{
  "style_bible": {{
    "hero_character": {{
      "name": "short role name",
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
      "world": "one of the 7 worlds above",
      "visual_summary": "1-2 vivid sentences describing the concrete 3D action to stage in this shot (never a narrator talking at a desk!)",
      "key_assets": ["vintage_car", "actor_driver", "rana_palace"],
      "action_beat": "what physically moves from start (p=0) to end (p=1), e.g., car speeds down cobblestone street, hits roadblock & jolts, 4 porters carry dismantled car up trail, petrol jerrycans swing in doko basket",
      "camera_plan": "how camera moves smoothly in 9:16 frame, e.g., tracking front-quarter view -> low-angle push-in",
      "hero_cover": false,
      "card_title": "bold 1-4 word date/stat badge or null",
      "card_subtitle": "short supporting label or null"
    }}
  ]
}}

Rules:
- Design 1 distinct, literal, action-packed 3D diorama per beat matching what the narration sentence says!
- Vary worlds/angles/scale so adjacent scenes don't look identical.
- Put `card_title` on at most 3 to 4 key milestone beats; leave `card_title: null` on the rest so the 3D action shines.
- Set `"hero_cover": true` on the single most iconic visual scene (usually beat 1 or 4).
"""

SCENE_CODE_PROMPT = """Write a self-contained Three.js ES module (no external imports, no network URLs) that builds and animates ONE vertical 9:16 3D diorama scene.

Scene Index: {index} of duration {duration:.2f}s
Narration Line: {text}
World: {world}
Visual Summary: {visual_summary}
Suggested Key Assets: {key_assets}
Action Beat (p goes from 0.0 to 1.0): {action_beat}
Camera Plan: {camera_plan}
Shared Style Bible: {style_bible_json}
{repair_block}

EXACT `kit` API AVAILABLE (ONLY call these documented helpers + standard `THREE.*` geometry/math):
- `const world = kit.makeWorld('{world}', scene, palette);` -> sets up bright sky, sun/hemi lighting, ground at `y=0`, backdrop, returns `{{ group, update(t) }}`. ALWAYS call this first!
- `kit.clamp(v, lo, hi)`, `kit.lerp(a, b, t)`, `kit.easeOut(t)`, `kit.easeInOut(t)`, `kit.easeOutBack(t)`, `kit.smoothstep(e0, e1, x)`
- `kit.mat(colorHex, kind)` where `kind` is `'clay' | 'metal' | 'chrome' | 'gold' | 'wood' | 'stone' | 'cobble' | 'grass' | 'dirt' | 'snow' | 'asphalt' | 'glass' | 'emissive'`
- `kit.makeActor({{ skin_color, shirt_color, pants_color, hair_style, hat, beard, glasses, scale }})`
  - Returns `{{ root, animate(t, {{ walk: 0..1, carry: bool, drive: bool, panic: bool, celebrate: bool, expression: 'neutral'|'shocked'|'smug'|'laughing'|'angry'|'confused', gesture: 'talk'|'point'|'shrug'|'lean_in'|'table_slam' }}) }}`.
  - Grounded cleanly at `root.position.y = 0`.
- `kit.makeVehicle(type, opts)` where `type` is `'vintage_car' | 'modern_car' | 'airplane' | 'bus'`
  - Options for cars: `{{ color, trimColor, convertible: true/false, dismantled: true/false, headlightsOn: true/false }}` (`dismantled: true` removes wheels and adds bamboo carrying poles underneath!).
  - Returns `{{ root, body, wheels, props, seatPos, spinWheels(rad) }}`. Grounded at `root.position.y = 0`.
- `kit.makeProp(type, opts)` where `type` is:
  - `'doko_basket'` (`opts: {{ contents: 'petrol_cans' | 'cargo' }}`)
  - `'petrol_can'`, `'roadblock'`, `'pine_tree'`, `'pagoda_temple'`, `'rana_palace'`, `'street_lamp'`, `'pedestal'`, `'boulder'`, `'cloud'`, `'sign'` (`opts: {{ text: 'SHORT TEXT' }}`).
  - All grounded cleanly at `y = 0`.

9:16 VERTICAL FRAMING & MOTION RULES (CRITICAL!):
1. The renderer uses a portrait `PerspectiveCamera(38, 9/16, 0.1, 140)`. Because horizontal FOV is NARROW (~22°), keep main subjects inside `x ∈ [-1.6, 1.6]`, `y ∈ [0, 3.2]`, `z ∈ [-3.0, 3.0]`.
2. ALWAYS set `camera.position.set(...)` AND `camera.lookAt(...)` inside `update(p, t, camera)` using `5.0 <= distance <= 10.5` so the full action fits nicely inside the narrow portrait frame with no clipped heads or blank sky!
3. Every object on the ground MUST sit at `y >= 0` (never sink through `y=0` floor, never float high in empty space unless climbing a visible ramp or flying an airplane).
4. Make motion unmistakable across `p = 0.0 -> 1.0`: vehicles move forward/tilt cleanly (`vehicle.spinWheels(...)`), porters walk with `walk: 1, carry: true` along a slope, characters react (`panic`, `celebrate`, `drive`), and camera smoothly tracks or pushes in (`kit.lerp`).
5. NEVER use external URLs (`http://`, `https://`), NEVER write `import ...`, NEVER reference undefined variables, NEVER mutate `scene` background to pure black unless intended with strong key light.

Output ONLY raw JavaScript matching this exact skeleton (NO markdown fences, NO explanation):
export function buildScene(THREE, kit, scene, duration) {{
  const palette = ...;
  const world = kit.makeWorld('...', scene, palette);
  // build actors, vehicles, props added to `scene`
  return {{
    update(p, t, camera) {{
      world.update(t);
      // animate objects smoothly as a function of p (0..1) and t (seconds)
      // set camera.position and camera.lookAt
    }}
  }};
}}
"""

VISION_CRITIQUE_PROMPT = """You are the Quality Assurance Director reviewing a labeled grid image (`#0`, `#1`, `#2`, ...) showing the midpoint frame of each 3D animated scene for a vertical video.

Topic: {topic}
Expected scenes by index:
{scenes_manifest}

Inspect EACH numbered tile carefully for visual defects ONLY:
- Broken/empty/all-black/flat scene where subject is missing
- Main character/vehicle cut off or outside the 9:16 frame
- Parts visibly detached/floating awkwardly or upside-down
- Completely wrong subject vs the scene's `visual_summary` (e.g., an airplane when it should be a palace or car)

Minor stylized simplicity is FINE — only flag genuine visual defects (max 4).
Return ONLY JSON:
{{
  "issues": [
    {{
      "index": 0,
      "issue": "short description of the visual problem seen in tile #0",
      "fix_instruction": "exact fix for the 3D JS code (camera coords, scale, positioning, or prop choice)"
    }}
  ]
}}
If every tile looks clean and legible, return {{"issues": []}}.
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
    """Validate generated Three.js ES module code is safe, self-contained, and exports buildScene."""
    cleaned = _strip_js_fences(code)
    if "export function buildScene" not in cleaned and "export const buildScene" not in cleaned:
        raise ValueError("Generated 3D scene JS is missing `export function buildScene(THREE, kit, scene, duration)`")
    lower = cleaned.lower()
    if "http://" in lower or "https://" in lower or re.search(r"^\s*import\s+", cleaned, re.MULTILINE):
        raise ValueError("Generated 3D scene JS contains forbidden external URL or `import` statement")
    if "update(" not in cleaned and "update (" not in cleaned and "update:" not in cleaned:
        raise ValueError("Generated 3D scene JS is missing `update(p, t, camera)` method")
    return cleaned


def plan_3d_storyboard(
    topic: str | None,
    story: str,
    turn_timings: list[dict],
    research_brief: str | None = None,
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> dict:
    """Plan the cohesive multi-scene 3D diorama storyboard for a narrative script."""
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
        spec = llm_scenes.get(t_idx, {})
        world = str(spec.get("world") or "mountain_pass").strip()
        if world not in VALID_WORLDS:
            world = VALID_WORLDS[idx % len(VALID_WORLDS)]

        card_title = spec.get("card_title")
        card_subtitle = spec.get("card_subtitle")
        if card_title and cards_kept < MAX_CARDS_IN_STORYBOARD:
            cards_kept += 1
            card_title = str(card_title).strip()
            card_subtitle = str(card_subtitle).strip() if card_subtitle else None
        else:
            card_title = None
            card_subtitle = None

        is_hero = bool(spec.get("hero_cover")) and not hero_marked
        if is_hero:
            hero_marked = True

        start = float(timing.get("start", 0.0))
        end = float(timing.get("end", start + float(timing.get("duration", 4.0))))
        dur = round(max(0.5, float(timing.get("duration", end - start))), 3)

        scenes_out.append(
            {
                "index": t_idx,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": dur,
                "text": str(timing.get("text") or ""),
                "world": world,
                "visual_summary": str(spec.get("visual_summary") or timing.get("text") or f"3D scene {t_idx}"),
                "key_assets": list(spec.get("key_assets") or ["actor", "vintage_car"]),
                "action_beat": str(spec.get("action_beat") or "Dynamic movement across the 3D environment"),
                "camera_plan": str(spec.get("camera_plan") or "Smooth cinematic tracking shot"),
                "hero_cover": is_hero,
                "card_title": card_title,
                "card_subtitle": card_subtitle,
                "module_file": f"scene_{t_idx:02d}.js",
                "module_url": f"/run_scenes/scene_{t_idx:02d}.js",
            }
        )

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


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=3)
def _generate_raw_scene_code(prompt: str) -> str:
    settings.require("CHAT_MODEL", "GEMINI_API_KEY")
    resp = get_genai_client().models.generate_content(
        model=settings.CHAT_MODEL,
        contents=prompt,
    )
    return resp.text or ""


def generate_scene_module_code(
    scene_spec: dict,
    style_bible: dict,
    repair_feedback: str | None = None,
) -> str:
    """Generate and validate a Three.js ES module for a single storyboard scene."""
    repair_block = (
        f"\nPREVIOUS ATTEMPT FAILED VERIFICATION:\n{repair_feedback}\nFix this exact issue while staying inside the 9:16 frame!\n"
        if repair_feedback
        else ""
    )
    prompt = SCENE_CODE_PROMPT.format(
        index=scene_spec["index"],
        duration=float(scene_spec.get("duration") or 4.0),
        text=scene_spec.get("text", ""),
        world=scene_spec.get("world", "mountain_pass"),
        visual_summary=scene_spec.get("visual_summary", ""),
        key_assets=", ".join(str(a) for a in (scene_spec.get("key_assets") or [])),
        action_beat=scene_spec.get("action_beat", ""),
        camera_plan=scene_spec.get("camera_plan", ""),
        style_bible_json=json.dumps(style_bible, ensure_ascii=False),
        repair_block=repair_block,
    )
    raw = _generate_raw_scene_code(prompt)
    return validate_scene_js(raw)


def _fallback_scene_code(scene_spec: dict, style_bible: dict) -> str:
    """Deterministic guaranteed-working 3D diorama module if LLM scene generation fails retries."""
    world = scene_spec.get("world") or "mountain_pass"
    if world not in VALID_WORLDS:
        world = "mountain_pass"
    summary_l = (scene_spec.get("visual_summary") or "").lower()
    palette_js = json.dumps(style_bible.get("palette") or {})
    hero_js = json.dumps(style_bible.get("hero_character") or {})
    veh_color = json.dumps(style_bible.get("hero_vehicle_color") or "#7f1d1d")

    use_dismantled = any(w in summary_l for w in ("carry", "porter", "shoulder", "dismantl", "trail", "bamboo", "भरिया", "काँध"))
    use_doko = any(w in summary_l for w in ("petrol", "doko", "basket", "fuel", "डोको", "पेट्रोल"))
    use_car = any(w in summary_l for w in ("car", "drive", "vehicle", "mercedes", "road", "गाडी", "मर्सिडिज")) or use_dismantled
    use_plane = any(w in summary_l for w in ("plane", "aircraft", "hijack", "runway", "जहाज"))

    if use_plane:
        prop_block = f"""
  const plane = kit.makeVehicle('airplane', {{ color: '#f8fafc', trimColor: {veh_color} }});
  scene.add(plane.root);
  return {{
    update(p, t, camera) {{
      world.update(t);
      plane.root.position.set(0, kit.lerp(0.0, 0.9, p), kit.lerp(2.5, -2.5, p));
      plane.root.rotation.x = kit.lerp(0.0, -0.14, p);
      plane.spinWheels(0.35);
      camera.position.set(kit.lerp(3.2, 2.2, p), kit.lerp(1.9, 2.4, p), kit.lerp(5.8, 4.8, p));
      camera.lookAt(plane.root.position.x, plane.root.position.y + 0.6, plane.root.position.z);
    }}
  }};"""
    elif use_dismantled:
        prop_block = f"""
  const rigGroup = new THREE.Group();
  const car = kit.makeVehicle('vintage_car', {{ color: {veh_color}, convertible: true, dismantled: true }});
  car.root.position.y = 0.72;
  rigGroup.add(car.root);
  const porters = [];
  for (const [px, pz] of [[-0.65, 1.35], [0.65, 1.35], [-0.65, -1.35], [0.65, -1.35]]) {{
    const pActor = kit.makeActor({{ skin_color: '#cf8e5c', shirt_color: '#78350f', pants_color: '#1e293b', hat: 'dhaka_topi', scale: 0.92 }});
    pActor.root.position.set(px, 0, pz);
    rigGroup.add(pActor.root);
    porters.push(pActor);
  }}
  scene.add(rigGroup);
  return {{
    update(p, t, camera) {{
      world.update(t);
      const bob = Math.abs(Math.sin(t * 5.8)) * 0.05;
      rigGroup.position.set(0, bob, kit.lerp(2.2, -1.8, p));
      for (const pa of porters) pa.animate(t, {{ walk: 1.0, carry: true, expression: 'shocked' }});
      camera.position.set(kit.lerp(-2.6, 2.2, p), 2.35, kit.lerp(5.6, 3.8, p));
      camera.lookAt(0, 1.0, rigGroup.position.z);
    }}
  }};"""
    elif use_doko:
        prop_block = f"""
  const actor = kit.makeActor({{ ...{hero_js}, hat: 'dhaka_topi' }});
  const doko = kit.makeProp('doko_basket', {{ contents: 'petrol_cans' }});
  doko.position.set(0, 0.55, -0.42);
  doko.scale.setScalar(0.92);
  actor.root.add(doko);
  scene.add(actor.root);
  return {{
    update(p, t, camera) {{
      world.update(t);
      actor.root.position.set(0, 0, kit.lerp(2.0, -1.4, p));
      actor.animate(t, {{ walk: 0.9, expression: 'neutral' }});
      camera.position.set(kit.lerp(2.3, -1.8, p), 1.85, actor.root.position.z + 4.8);
      camera.lookAt(0, 1.05, actor.root.position.z);
    }}
  }};"""
    elif use_car:
        prop_block = f"""
  const car = kit.makeVehicle('vintage_car', {{ color: {veh_color}, convertible: true }});
  const driver = kit.makeActor({hero_js});
  driver.root.position.copy(car.seatPos);
  driver.root.scale.setScalar(0.76);
  car.body.add(driver.root);
  scene.add(car.root);
  return {{
    update(p, t, camera) {{
      world.update(t);
      car.root.position.set(0, 0, kit.lerp(2.5, -1.8, p));
      car.spinWheels(0.22);
      driver.animate(t, {{ drive: true, expression: 'smug' }});
      camera.position.set(kit.lerp(2.4, 1.7, p), 1.9, car.root.position.z + 4.8);
      camera.lookAt(0, 0.85, car.root.position.z);
    }}
  }};"""
    else:
        prop_block = f"""
  const actor = kit.makeActor({hero_js});
  scene.add(actor.root);
  const palace = kit.makeProp('rana_palace');
  palace.position.set(0, 0, -6.5);
  scene.add(palace);
  return {{
    update(p, t, camera) {{
      world.update(t);
      actor.root.position.set(0, 0, kit.lerp(1.4, 0.4, p));
      actor.animate(t, {{ walk: 0.6, gesture: 'point', expression: 'smug' }});
      camera.position.set(kit.lerp(-1.5, 1.4, p), 1.9, kit.lerp(5.8, 4.6, p));
      camera.lookAt(0, 1.1, 0);
    }}
  }};"""

    return f"""export function buildScene(THREE, kit, scene, duration) {{
  const palette = {palette_js};
  const world = kit.makeWorld({json.dumps(world)}, scene, palette);
{prop_block}
}}
"""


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
    """Run one multimodal Gemini Vision QA check on the storyboard contact sheet to spot bad scenes."""
    png_path = Path(preview_png)
    if not png_path.exists():
        return []
    manifest = "\n".join(
        f"#{s['index']} ({s['world']}): {s['visual_summary']}" for s in scenes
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
            if idx in valid_ids and item.get("fix_instruction"):
                cleaned.append({
                    "index": idx,
                    "issue": str(item.get("issue") or "Visual defect"),
                    "fix_instruction": str(item["fix_instruction"]),
                })
        return cleaned[:MAX_VISION_FIXES]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Storyboard Vision QA critique skipped (%s)", exc)
        return []


def build_and_verify_3d_storyboard(
    run_path: str,
    topic: str | None,
    story: str,
    turn_timings: list[dict],
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> tuple[dict, Path]:
    """Plan, generate per-scene ES modules, live-probe in Chrome, self-heal, and run Vision QA."""
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    output_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir = Path(run_path) / "scenes_3d"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    plan_path = output_dir / "storyboard_3d.json"
    if plan_path.exists():
        loaded = json.loads(plan_path.read_text(encoding="utf-8"))
        if len(loaded.get("scenes") or []) == len(turn_timings):
            storyboard_cfg = loaded
        else:
            storyboard_cfg = plan_3d_storyboard(
                topic, story, turn_timings, visual_style=visual_style, additional_prompt=additional_prompt
            )
            plan_path.write_text(json.dumps(storyboard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        storyboard_cfg = plan_3d_storyboard(
            topic, story, turn_timings, visual_style=visual_style, additional_prompt=additional_prompt
        )
        plan_path.write_text(json.dumps(storyboard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    scenes = storyboard_cfg["scenes"]
    style_bible = storyboard_cfg["style_bible"]
    palette = storyboard_cfg.get("palette") or {}

    # 1. Parallel initial generation of any missing scene JS modules.
    missing = [s for s in scenes if not (scenes_dir / s["module_file"]).exists()]
    if missing:
        def _gen_one(spec: dict) -> tuple[int, str]:
            idx = int(spec["index"])
            try:
                return idx, generate_scene_module_code(spec, style_bible)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Scene %d initial JS generation failed (%s); writing stub for repair pass", idx, exc)
                return idx, f"// Invalid stub ({exc})"

        workers = max(1, min(len(missing), settings.MAX_PARALLEL_SCENES))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for idx, code in executor.map(_gen_one, missing):
                (scenes_dir / f"scene_{idx:02d}.js").write_text(code, encoding="utf-8")

    # 2. Live headless Metal Chrome probe + self-healing retry loop on broken/blank/frozen scenes.
    probe_results = probe_3d_storyboard_scenes(scenes, scenes_dir, palette=palette)
    for attempt in range(MAX_REPAIR_ATTEMPTS):
        broken = [s for s in scenes if not (probe_results.get(int(s["index"])) or {}).get("ok")]
        if not broken:
            break
        logger.warning("3D storyboard probe flagged %d scene(s) for repair (attempt %d/%d)", len(broken), attempt + 1, MAX_REPAIR_ATTEMPTS)
        for spec in broken:
            idx = int(spec["index"])
            err = (probe_results.get(idx) or {}).get("error") or "probe failed"
            mod_path = scenes_dir / spec["module_file"]
            try:
                repaired = generate_scene_module_code(spec, style_bible, repair_feedback=err)
                mod_path.write_text(repaired, encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Scene %d repair %d failed (%s)", idx, attempt + 1, exc)
        re_probed = probe_3d_storyboard_scenes(broken, scenes_dir, palette=palette)
        probe_results.update(re_probed)

    # Guarantee every scene passes headless Chrome via deterministic fallback if needed.
    still_broken = [s for s in scenes if not (probe_results.get(int(s["index"])) or {}).get("ok")]
    if still_broken:
        for spec in still_broken:
            idx = int(spec["index"])
            logger.warning("Using deterministic fallback diorama for scene %d", idx)
            (scenes_dir / spec["module_file"]).write_text(_fallback_scene_code(spec, style_bible), encoding="utf-8")
        probe_results.update(probe_3d_storyboard_scenes(still_broken, scenes_dir, palette=palette))

    # 3. Vision QA critique on the labeled contact sheet (regenerates only genuinely defective visuals).
    preview_path = output_dir / "storyboard_preview.png"
    build_storyboard_contact_sheet(probe_results, scenes, preview_path)
    issues = critique_storyboard_contact_sheet(preview_path, scenes, topic=topic)
    if issues:
        logger.info("Storyboard Vision QA flagged %d scene(s) for visual polish", len(issues))
        by_idx = {int(s["index"]): s for s in scenes}
        for issue in issues:
            idx = int(issue["index"])
            spec = by_idx.get(idx)
            if not spec:
                continue
            mod_path = scenes_dir / spec["module_file"]
            backup_code = mod_path.read_text(encoding="utf-8") if mod_path.exists() else ""
            try:
                polished = generate_scene_module_code(
                    spec, style_bible, repair_feedback=f"Visual defect: {issue['issue']}. Fix: {issue['fix_instruction']}"
                )
                mod_path.write_text(polished, encoding="utf-8")
                check = probe_3d_storyboard_scenes([spec], scenes_dir, palette=palette)
                if (check.get(idx) or {}).get("ok"):
                    probe_results[idx] = check[idx]
                elif backup_code:
                    mod_path.write_text(backup_code, encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Vision polish failed for scene %d (%s); keeping verified version", idx, exc)
                if backup_code:
                    mod_path.write_text(backup_code, encoding="utf-8")
        build_storyboard_contact_sheet(probe_results, scenes, preview_path)

    logger.info("3D storyboard verified (%d scene modules in %s)", len(scenes), scenes_dir)
    return storyboard_cfg, scenes_dir
