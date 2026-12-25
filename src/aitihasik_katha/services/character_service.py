import json
from functools import lru_cache

from langchain_google_genai import ChatGoogleGenerativeAI

from ..core.settings import settings
from ..core.visual_styles import get_style
from ..utils.retry import retry


MAX_CHARACTERS = 4

CHARACTER_SHEET_PROMPT = """You are the production designer for a short historical documentary video about Nepal.
Read the story below (it may be in Nepali) and define how everything should look, so that every
separately generated video clip shows the same people in the same clothes.

Return ONLY a JSON object with this shape:
{{
  "style": "one paragraph: historical period, region, architecture and the colour palette of this story's mood. Keep the house look below; add only what is specific to this story.",
  "supporting": "one paragraph: period-accurate clothing, armour and weapons of soldiers, courtiers and common people in this story.",
  "characters": [
    {{
      "id": "snake_case_id",
      "name": "name as it should be referred to",
      "description": "fixed physical appearance: sex, age, build, face, skin tone, hair and beard, clothing with exact colours, headwear, jewellery, weapons",
      "wikipedia_title": "exact English Wikipedia article title if this is a real, documented historical person who has an article; otherwise null"
    }}
  ]
}}

Rules:
- Write everything in English.
- Include at most {max_characters} main characters: the people who appear in more than one moment of the story.
- Be historically accurate to Nepal and South Asia for the period. No European armour or clothing.
- Descriptions must be concrete and visual; never describe personality.
- {character_guidance}

Story:
{story}
"""

HOUSE_LOOK = (
    "Dark cinematic documentary reenactment, shot on 35mm anamorphic lens: low-key motivated lighting "
    "(candle, oil lamp, window light, dawn or dusk), deep shadows, a restrained desaturated teal-and-amber "
    "grade, fine film grain, shallow depth of field, natural imperfections. Moody and authentic, like a "
    "high-end history documentary. Never bright, glossy, oversaturated stock photography."
)

SCENE_PLAN_PROMPT = """You are directing a short historical documentary video. Below are the main characters
and a numbered list of narration scenes (the narration may be in Nepali). For each scene, choose which
main characters are visible on screen and describe one shot for it.

Characters:
{characters}

Scenes:
{scenes}

Return ONLY a JSON array with exactly {count} objects, in scene order:
[{{"characters": ["character_id", ...], "shot": "English, one or two sentences: who does what, where, and the camera movement", "clip": "video" or "image", "real_search": "..." or null}}]

Rules:
- Use only the character ids listed above; use an empty list when no main character is visible.
- Each shot must show what its sentence literally says. Never use a decorative or symbolic image that the
  sentence does not mention (a bowl of water, a random elder, a prayer wheel). If the sentence names a
  place, object, ritual or person, that is what is on screen.
- Do not show idols, shrines or worship unless the sentence is itself about worship; show the people, place or
  object the sentence names.
- Vary the shot size and angle from one scene to the next: extreme close-up on a detail, medium, wide,
  low angle, over the shoulder. Avoid crowds of identically dressed extras and avoid everything being
  front-lit and sunny; dark, atmospheric light suits history.
- Physical grounding and shot stability: Video models frequently fail on unanchored full-body locomotion
  across wide angles (causing characters to float in mid-air, moonwalk, or legs to melt). To guarantee visual realism:
  * For moving characters, prefer medium shots (waist-up, chest-up), three-quarter framing, or over-the-shoulder perspectives where feet are not detached or floating in empty space.
  * When showing full-body or walking characters, explicitly anchor them to the physical environment: feet firmly planted on paved stone paths, dirt, or wooden floors with visible contact, or seated firmly on cushions, chairs, or horseback.
  * Emphasize smooth, cinematic camera movements (slow dolly push, steady tracking shot, gentle arc, or cinematic pan) to generate scene momentum, while character actions should be natural, purposeful, and grounded (turning to look, speaking, breathing, gesturing, reaching, or measured steps with physical weight) rather than wild, chaotic running or ambiguous floating locomotion.
- "real_search": a short, specific English search phrase (2 to 5 words) for Wikimedia Commons that would
  find a REAL photograph or archive image of what the sentence is about, but ONLY for things that can
  really be photographed and look the same today or in old photographs: a named place, building, statue,
  monument, museum object, inscription, festival or custom that still exists, a mountain, a portrait of a
  real person. Examples: "Patan Durbar Square", "Linge Ping Dashain", "Kumari Ghar", "Kathmandu 1920
  photograph". Use null for an action or event that cannot be photographed (a battle, a death, a ritual
  gone wrong, a conversation), and for anything you are not sure exists as a photo. Use real_search for
  roughly a third of the scenes at most; the rest are reenacted.
- This is a short-form social video: scene 1 is the hook and must be the most visually arresting shot,
  grabbing attention within the first second. Keep every shot visually distinct from the one before it,
  so each cut feels like a fresh image, while staying consistent with the story's setting.
- "clip": "video" when real motion matters to the moment (battle, chase, crowd, a ritual in action, a
  dramatic reveal); "image" when a still with a slow camera move tells it just as well (portraits,
  landscapes, documents, inscriptions, calm or reflective lines). Always "image" for a shot that shows
  killing, sacrifice, injury, a dead body, punishment or a person in danger: video models refuse those, so
  show the moment through a still and its aftermath or a detail. Scene 1 is always "video". Aim for
  roughly a third to a half of the scenes as "video".
- No text, captions or signs in any shot.
"""


@lru_cache(maxsize=1)
def _get_llm() -> ChatGoogleGenerativeAI:
    settings.require("CHAT_MODEL", "GEMINI_API_KEY")
    return ChatGoogleGenerativeAI(
        model=settings.CHAT_MODEL,
        api_key=settings.GEMINI_API_KEY,
        response_mime_type="application/json",
    )


def _response_text(content) -> str:
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return str(content)


def parse_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return json.loads(text)


def _ask_json(prompt: str):
    return parse_json(_response_text(_get_llm().invoke(prompt).content))


@retry(exceptions=(Exception,), max_attempts=3, delay_seconds=5)
def build_character_sheet(
    story: str, visual_style: str | None = None, additional_prompt: str | None = None
) -> dict:
    style_obj = get_style(visual_style or settings.VISUAL_STYLE)
    prompt = CHARACTER_SHEET_PROMPT.format(
        story=story,
        max_characters=MAX_CHARACTERS,
        character_guidance=style_obj.character_style_guidance,
    )
    if additional_prompt and additional_prompt.strip():
        prompt += (
            "\nAdditional user creative direction (adapt visual vibe, energy, and framing accordingly): "
            + additional_prompt.strip()
        )
    sheet = _ask_json(prompt)
    if not isinstance(sheet, dict) or not isinstance(sheet.get("characters"), list):
        raise ValueError(f"Character sheet has unexpected shape: {sheet!r}")
    sheet.setdefault("style", "")
    sheet.setdefault("supporting", "")
    sheet.setdefault("visual_style", style_obj.name)
    sheet["characters"] = [c for c in sheet["characters"] if c.get("id") and c.get("description")][
        :MAX_CHARACTERS
    ]
    for character in sheet["characters"]:
        character.setdefault("name", character["id"])
        character["wikipedia_title"] = (character.get("wikipedia_title") or "").strip() or None
    return sheet


@retry(exceptions=(Exception,), max_attempts=3, delay_seconds=5)
def plan_scenes(
    scenes: list[str], sheet: dict, additional_prompt: str | None = None
) -> list[dict]:
    characters = "\n".join(
        f"- {c['id']}: {c['name']} - {c['description']}" for c in sheet["characters"]
    ) or "(none)"
    numbered = "\n".join(f"{idx + 1}. {scene}" for idx, scene in enumerate(scenes))
    prompt = SCENE_PLAN_PROMPT.format(characters=characters, scenes=numbered, count=len(scenes))
    if additional_prompt and additional_prompt.strip():
        prompt += (
            "\nAdditional user creative direction (adapt visual vibe, energy, and framing accordingly): "
            + additional_prompt.strip()
        )
    plan = _ask_json(prompt)
    if not isinstance(plan, list) or len(plan) != len(scenes):
        raise ValueError(f"Scene plan has {len(plan) if isinstance(plan, list) else 'no'} entries, expected {len(scenes)}")

    known_ids = {c["id"] for c in sheet["characters"]}
    return [
        {
            "characters": [cid for cid in entry.get("characters", []) if cid in known_ids],
            "shot": entry.get("shot") or scene,
            "clip": "video" if idx == 0 or entry.get("clip") == "video" else "image",
            "real_search": (str(entry.get("real_search") or "").strip() or None),
        }
        for idx, (entry, scene) in enumerate(zip(plan, scenes))
    ]


def _visible_characters(sheet: dict, scene_plan: dict) -> list[dict]:
    by_id = {c["id"]: c for c in sheet["characters"]}
    return [by_id[cid] for cid in scene_plan["characters"] if cid in by_id]


def build_frame_prompt(sheet: dict, scene_plan: dict, visual_style: str | None = None) -> str:
    """Prompt for a scene's opening frame, drawn from the characters' reference images.

    Character descriptions are repeated verbatim in every scene so the image model
    gets identical wording alongside the same reference images."""
    visible = _visible_characters(sheet, scene_plan)
    style_obj = get_style(visual_style or sheet.get("visual_style") or settings.VISUAL_STYLE)
    lines = [
        style_obj.frame_prefix,
        style_obj.house_look,
        f"Setting: {sheet['style']}",
    ]
    if visible:
        char_inst = (
            "Characters (reference images are attached in this same order; each character must look "
            "exactly like their reference image: same face, hair, beard and clothing. A reference may "
            "be a painting or statue; always render the person as a real, living human):"
            if style_obj.name in ("realistic", "vintage_documentary")
            else (
                f"Characters (reference images are attached in this same order; each character must look "
                f"like their reference image adapted into the {style_obj.label} style: same distinctive features, attire and colors):"
            )
        )
        lines.append(char_inst)
        lines.extend(f"- {c['name']}: {c['description']}" for c in visible)
    other_people = "Everyone wears period-accurate clothing; no modern clothing."
    if sheet.get("supporting"):
        other_people = f"Other people in the scene: {sheet['supporting']} {other_people}"
    lines.append(other_people)
    lines.append(
        "Spatial grounding: Every subject and object is solidly grounded on the floor or terrain with realistic physical weight and natural contact shadows; no floating subjects or detached perspective."
    )
    lines.append(f"Shot: {scene_plan['shot']}")
    return "\n".join(lines)


def build_scene_prompt(sheet: dict, scene_plan: dict, seconds: int, visual_style: str | None = None) -> str:
    """Prompt for animating a scene's opening frame into a clip."""
    visible = _visible_characters(sheet, scene_plan)
    style_obj = get_style(visual_style or sheet.get("visual_style") or settings.VISUAL_STYLE)
    lines = [
        f"Animate this opening frame into a {seconds}-second vertical 9:16 {style_obj.video_motion_prompt}. "
        "Ground contact, physical gravity, and spatial stability are strictly enforced: characters stay solidly "
        "anchored to the floor or ground with realistic physical weight and natural friction; strictly no floating in mid-air, "
        "no foot sliding, no moonwalking. "
        "Anatomical and structural consistency: faces, limbs, and hands remain structurally stable and undistorted without "
        "warping, morphing, melting, or multiplying. "
        "Keep camera movement deliberate and smooth (cinematic push-in, slow dolly, or subtle pan). "
        "Keep every person, clothing, and environment looking exactly as in the opening frame. "
        "No text, no captions, no dialogue, no music.",
        f"Style: {sheet['style']}",
    ]
    if visible:
        # Describe people by appearance only: video models refuse prompts that name real people.
        lines.append("People in the shot: " + "; ".join(c["description"] for c in visible))
    lines.append(f"Action and camera: {scene_plan['shot']}")
    return "\n".join(lines)
