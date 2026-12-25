import base64
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.llm_json import ask_json
from ..utils.retry import retry
from .real_media_service import find_real_media


logger = get_logger(__name__)

VALID_ENVIRONMENTS = (
    "chiya_pasal",
    "podcast_studio",
    "durbar_courtyard",
    "night_runway",
    "dramatic_stage",
)
VALID_HAIR_STYLES = ("short", "spiky", "bun", "long", "curly")
VALID_HATS = ("dhaka_topi", "bhadgaunle_topi", "royal_crown", "headphones", "none")
VALID_CAMERAS = (
    "closeup_left",
    "closeup_right",
    "closeup_center",
    "medium_center",
    "angle_left",
    "angle_right",
    "ots_left",
    "ots_right",
    "two_shot",
    "crash_zoom",
    "orbit_reveal",
)
SOLO_CAMERAS = (
    "medium_center",
    "closeup_center",
    "angle_left",
    "angle_right",
    "crash_zoom",
    "orbit_reveal",
)
VALID_EXPRESSIONS = ("neutral", "shocked", "smug", "angry", "laughing", "confused", "whispering")
VALID_GESTURES = ("talk", "lean_in", "shrug", "point", "nod", "facepalm", "table_slam")
MAX_3D_REAL_SHARE = 0.4


DIRECTOR_3D_PROMPT = """You are the 3D Cinematography & Art Director for a viral 9:16 stylized 3D animated vertical video studio (Pixar-clay / vinyl-chibi aesthetic in Three.js).
Choose the 3D set, stylized character designs, outfits, Nepali cultural accessories, and per-turn camera/acting beats.

Visual Style Hint: {visual_style}
Setting Hint: {setting_hint}
Additional User Direction: {user_direction}

Characters to design:
{speakers_json}

Turns / Scenes:
{turns_json}

Return ONLY a JSON object with this exact shape:
{{
  "environment": "one of: chiya_pasal, podcast_studio, durbar_courtyard, night_runway, dramatic_stage",
  "palette": {{
    "accent_primary": "#ff9e2c",
    "accent_secondary": "#38bdf8",
    "fog_color": "#0b101b"
  }},
  "characters": [
    {{
      "id": "same id as speaker",
      "name": "character display name",
      "side": "left or right (use center if only 1 solo character)",
      "skin_color": "#d49b72",
      "hair_color": "#1c1917",
      "hair_style": "one of: short, spiky, bun, long, curly",
      "shirt_color": "#e07a24",
      "accent_color": "#f4d35e",
      "hat": "one of: dhaka_topi, bhadgaunle_topi, royal_crown, headphones, none",
      "glasses": false,
      "beard": false
    }}
  ],
  "turns": [
    {{
      "index": 0,
      "camera": "one of: closeup_left, closeup_right, closeup_center, medium_center, angle_left, angle_right, ots_left, ots_right, two_shot, crash_zoom, orbit_reveal",
      "expression": "one of: neutral, shocked, smug, angry, laughing, confused, whispering",
      "gesture": "one of: talk, lean_in, shrug, point, nod, facepalm, table_slam",
      "card_title": "short 1-4 word bold stat/date popup, or null",
      "card_subtitle": "short supporting phrase, or null",
      "real_search": "3-5 word English Wikimedia Commons photo query for a real landmark/person/artifact, or null"
    }}
  ]
}}

Directing rules:
- Use authentic Nepali skin tones (#c68652 to #e0ac84) and lively contrasting outfit colors so Speaker Left and Speaker Right pop cleanly against the moody set.
- If the topic or user direction suggests modern Nepali friends at a tea shop, set `environment` to "chiya_pasal" and give at least one character a "dhaka_topi" or modern hoodie + "headphones".
- For historical palace/royalty scenes, use "durbar_courtyard" and "royal_crown" or "bhadgaunle_topi".
- Dynamically vary `camera`: start Turn 0 on "two_shot" or "crash_zoom", cut between `closeup_left`/`ots_right` when Left speaks and `closeup_right`/`ots_left` when Right speaks, and hit `crash_zoom` on shocking twists.
- When there is only 1 solo character (`side: "center"`), ALWAYS use centered solo angles (`medium_center`, `closeup_center`, `angle_left`, `angle_right`, `crash_zoom`, `orbit_reveal`) and never `closeup_left`/`closeup_right`/`ots_left`/`ots_right`.
- Avoid consecutive identical camera angles if two different speakers trade turns (or across consecutive solo turns).
- Keep `card_title` on at most 3–5 impactful turns (and preserve existing card_title values if strong).
"""


def _encode_photo_data_uri(image_path: str, max_width: int = 640) -> str | None:
    """Load an image file, resize cleanly, and encode as base64 JPEG data URI for offline Three.js loading."""
    path = Path(image_path)
    if not path.exists():
        return None
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            if rgb.width > max_width:
                new_h = max(1, int(round(rgb.height * (max_width / rgb.width))))
                rgb = rgb.resize((max_width, new_h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=86)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not encode real media %s for 3D card: %s", image_path, exc)
        return None


def resolve_3d_real_media(turns: list, run_path: str) -> dict[int, dict]:
    """Fetch free Wikimedia Commons photos for turns carrying a `real_search` query."""
    output_path = Path(run_path) / settings.OUTPUT_PATH / "real_media_3d.json"
    if output_path.exists():
        logger.info("Reusing existing %s", output_path)
        return {int(k): v for k, v in json.loads(output_path.read_text(encoding="utf-8")).items()}
    if not settings.USE_REAL_MEDIA:
        return {}

    wanted = [
        idx
        for idx, turn in enumerate(turns)
        if (turn.real_search if hasattr(turn, "real_search") else turn.get("real_search"))
    ]
    if not wanted:
        return {}
    wanted = wanted[: max(1, round(len(turns) * MAX_3D_REAL_SHARE))]

    def _lookup(idx: int):
        turn = turns[idx]
        query = turn.real_search if hasattr(turn, "real_search") else turn.get("real_search")
        text = turn.text if hasattr(turn, "text") else turn.get("text", "")
        try:
            media = find_real_media(query, text)
            return idx, media
        except Exception as exc:  # noqa: BLE001
            logger.warning("3D real media lookup failed for turn %d (%s): %s", idx, query, exc)
            return idx, None

    found: dict[int, dict] = {}
    seen_titles: set[str] = set()
    max_workers = max(1, min(len(wanted), settings.MAX_PARALLEL_SCENES))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for idx, media in sorted(executor.map(_lookup, wanted)):
            if media and media.kind == "image" and media.title not in seen_titles:
                seen_titles.add(media.title)
                found[idx] = {"path": media.path, "credit": media.credit, "title": media.title}

    output_path.write_text(json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
    return found


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=4)
def _ask_director_json(prompt: str) -> dict:
    data = ask_json(prompt)
    if not isinstance(data, dict):
        raise ValueError(f"3D director returned invalid JSON: {data!r}")
    return data


def _pick_environment_default(setting_hint: str, additional_prompt: str | None) -> str:
    combined = f"{setting_hint or ''} {additional_prompt or ''}".lower()
    if any(k in combined for k in ("chiya", "tea", "cafe", "ktm", "kathmandu")):
        return "chiya_pasal"
    if any(k in combined for k in ("plane", "hijack", "airport", "runway", "biratnagar")):
        return "night_runway"
    if any(k in combined for k in ("king", "queen", "palace", "durbar", "malla", "rana", "temple")):
        return "durbar_courtyard"
    if any(k in combined for k in ("podcast", "mic", "studio", "brainrot", "debate")):
        return "podcast_studio"
    return setting_hint if setting_hint in VALID_ENVIRONMENTS else "chiya_pasal"


def _default_character_configs(speakers: list[dict]) -> list[dict]:
    presets = [
        {
            "side": "left",
            "skin_color": "#d59b70",
            "hair_color": "#1b1817",
            "hair_style": "short",
            "shirt_color": "#e07a24",
            "accent_color": "#f4d35e",
            "hat": "dhaka_topi",
            "glasses": False,
            "beard": False,
        },
        {
            "side": "right",
            "skin_color": "#c98b60",
            "hair_color": "#161414",
            "hair_style": "spiky",
            "shirt_color": "#2563eb",
            "accent_color": "#38bdf8",
            "hat": "none",
            "glasses": True,
            "beard": False,
        },
        {
            "side": "right",
            "skin_color": "#dcab84",
            "hair_color": "#221a18",
            "hair_style": "bun",
            "shirt_color": "#be185d",
            "accent_color": "#f472b6",
            "hat": "none",
            "glasses": False,
            "beard": False,
        },
    ]
    result = []
    solo = len(speakers) == 1
    for idx, spk in enumerate(speakers):
        preset = dict(presets[idx % len(presets)])
        if solo:
            preset["side"] = "center"
        if str(spk.get("gender", "")).lower().startswith("f") and idx > 0:
            preset["hair_style"] = "bun"
            preset["glasses"] = False
        result.append(
            {
                "id": spk["id"],
                "name": spk.get("name", f"Speaker {idx + 1}"),
                "caption_color": spk.get("caption_color", "#FFFFFF"),
                **preset,
            }
        )
    return result


def build_3d_scene_blueprint(
    story_or_dialogue,
    turn_timings: list[dict],
    real_media: dict[int, dict] | None = None,
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
    run_path: str | None = None,
) -> dict:
    """Create the full `scene_3d.json` specification consumed by Three.js (`studio.html`)."""
    real_media = real_media or {}

    if hasattr(story_or_dialogue, "speakers") and hasattr(story_or_dialogue, "turns"):
        setting_hint = story_or_dialogue.setting_hint
        speakers_list = [
            {
                "id": s.id,
                "name": s.name,
                "role": s.role,
                "gender": s.gender,
                "caption_color": s.caption_color,
                "visual_description": s.visual_description,
            }
            for s in story_or_dialogue.speakers
        ]
        script_turns = list(story_or_dialogue.turns)
    else:
        setting_hint = "dramatic_stage"
        speakers_list = [
            {
                "id": "narrator",
                "name": "Katha Host",
                "role": "Storyteller",
                "gender": "male",
                "caption_color": "#FFFFFF",
                "visual_description": "Charismatic Nepali creator with dark jacket and Nepali topi",
            }
        ]
        script_turns = []

    turns_summary = []
    for idx, timing in enumerate(turn_timings):
        st = script_turns[idx] if idx < len(script_turns) else None
        turns_summary.append(
            {
                "index": idx,
                "speaker_id": timing["speaker_id"],
                "text": timing.get("text") or (st.text if st else ""),
                "expression": getattr(st, "expression", "neutral"),
                "gesture": getattr(st, "gesture", "talk"),
                "camera": getattr(st, "camera", "closeup_speaker"),
                "card_title": getattr(st, "card_title", None),
                "card_subtitle": getattr(st, "card_subtitle", None),
                "has_photo": idx in real_media,
            }
        )

    director_data: dict = {}
    try:
        director_data = _ask_director_json(
            DIRECTOR_3D_PROMPT.format(
                visual_style=visual_style or "realistic",
                setting_hint=setting_hint,
                user_direction=(additional_prompt or "").strip() or "(none)",
                speakers_json=json.dumps(speakers_list, ensure_ascii=False, indent=2),
                turns_json=json.dumps(turns_summary, ensure_ascii=False, indent=2),
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("3D scene director LLM call failed (%s); falling back to smart defaults", exc)

    env = str(director_data.get("environment") or "").strip()
    if env not in VALID_ENVIRONMENTS:
        env = _pick_environment_default(setting_hint, additional_prompt)

    raw_palette = director_data.get("palette") if isinstance(director_data.get("palette"), dict) else {}
    palette = {
        "accent_primary": str(raw_palette.get("accent_primary") or "#ff9e2c"),
        "accent_secondary": str(raw_palette.get("accent_secondary") or "#38bdf8"),
        "fog_color": str(raw_palette.get("fog_color") or "#0a0f1d"),
    }

    fallback_chars = _default_character_configs(speakers_list)
    fallback_by_id = {c["id"]: c for c in fallback_chars}
    llm_chars = {
        c.get("id"): c
        for c in (director_data.get("characters") or [])
        if isinstance(c, dict) and c.get("id")
    }
    characters: list[dict] = []
    for base in fallback_chars:
        over = llm_chars.get(base["id"], {})
        hair = str(over.get("hair_style") or base["hair_style"])
        hat = str(over.get("hat") or base["hat"])
        side = str(over.get("side") or base["side"])
        if side not in ("left", "right", "center"):
            side = base["side"]
        characters.append(
            {
                "id": base["id"],
                "name": str(over.get("name") or base["name"]),
                "side": side,
                "skin_color": str(over.get("skin_color") or base["skin_color"]),
                "hair_color": str(over.get("hair_color") or base["hair_color"]),
                "hair_style": hair if hair in VALID_HAIR_STYLES else base["hair_style"],
                "shirt_color": str(over.get("shirt_color") or base["shirt_color"]),
                "accent_color": str(over.get("accent_color") or base["accent_color"]),
                "hat": hat if hat in VALID_HATS else base["hat"],
                "glasses": bool(over.get("glasses", base["glasses"])),
                "beard": bool(over.get("beard", base["beard"])),
                "caption_color": base["caption_color"],
            }
        )

    if len(characters) == 1:
        characters[0]["side"] = "center"

    char_side_by_id = {c["id"]: c["side"] for c in characters}
    llm_turns = {
        int(t["index"]): t
        for t in (director_data.get("turns") or [])
        if isinstance(t, dict) and "index" in t
    }

    if not real_media and run_path:
        if any(str(t.get("real_search") or "").strip() for t in llm_turns.values()):
            search_turns = [
                {
                    "text": t["text"],
                    "real_search": (str(llm_turns.get(t["index"], {}).get("real_search") or "").strip() or None),
                }
                for t in turns_summary
            ]
            real_media = resolve_3d_real_media(search_turns, run_path)

    solo_mode = len(characters) == 1
    prev_cam: str | None = None
    directed_turns: list[dict] = []
    for idx, timing in enumerate(turn_timings):
        sid = timing["speaker_id"]
        side = char_side_by_id.get(sid, "center")
        meta = turns_summary[idx]
        llm_t = llm_turns.get(idx, {})

        # Resolve speaker-specific closeup/OTS camera names.
        raw_cam = str(llm_t.get("camera") or meta.get("camera") or "closeup_speaker")
        if solo_mode:
            if raw_cam not in SOLO_CAMERAS:
                raw_cam = SOLO_CAMERAS[idx % len(SOLO_CAMERAS)]
            if idx > 0 and raw_cam == prev_cam:
                next_pos = (SOLO_CAMERAS.index(raw_cam) + 1) % len(SOLO_CAMERAS)
                raw_cam = SOLO_CAMERAS[next_pos]
        else:
            if raw_cam == "closeup_speaker":
                raw_cam = f"closeup_{side}" if side in ("left", "right") else "closeup_left"
            elif raw_cam == "ots_speaker":
                raw_cam = f"ots_{side}" if side in ("left", "right") else "two_shot"
            if raw_cam not in VALID_CAMERAS:
                raw_cam = f"closeup_{side}" if side in ("left", "right") else "two_shot"
        prev_cam = raw_cam

        expr = str(llm_t.get("expression") or meta.get("expression") or "neutral")
        if expr not in VALID_EXPRESSIONS:
            expr = "neutral"
        gest = str(llm_t.get("gesture") or meta.get("gesture") or "talk")
        if gest not in VALID_GESTURES:
            gest = "talk"

        card_title = llm_t.get("card_title") or meta.get("card_title")
        card_subtitle = llm_t.get("card_subtitle") or meta.get("card_subtitle")

        photo_uri = None
        if idx in real_media and real_media[idx].get("path"):
            photo_uri = _encode_photo_data_uri(real_media[idx]["path"])
            if photo_uri and not card_title:
                card_title = real_media[idx].get("title", "ARCHIVE")[:28]

        directed_turns.append(
            {
                "index": idx,
                "start": float(timing.get("start", 0.0)),
                "end": float(timing.get("end", 0.0)),
                "speaker_id": sid,
                "text": str(meta.get("text") or ""),
                "camera": raw_cam,
                "expression": expr,
                "gesture": gest,
                "card_title": str(card_title).strip() if card_title else None,
                "card_subtitle": str(card_subtitle).strip() if card_subtitle else None,
                "photo_data_uri": photo_uri,
            }
        )

    return {
        "environment": env,
        "palette": palette,
        "characters": characters,
        "turns": directed_turns,
    }
