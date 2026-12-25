import base64
import json
from pathlib import Path

from google import genai
import requests

from ..core.logging import get_logger
from ..core.settings import settings
from .reference_service import HTTP_HEADERS


logger = get_logger(__name__)

# Canonical mood categories for historical documentary videos about Nepal
MOOD_TENSION = "tension_intrigue"
MOOD_EPIC = "epic_warfare"
MOOD_MYSTIC = "mystic_ancient"
MOOD_HERITAGE = "heritage_reflective"
MOOD_TRIUMPHANT = "triumphant_revolt"

# Keyword banks for fast, deterministic context-to-mood classification (Nepali + English)
_MOOD_KEYWORDS = {
    MOOD_EPIC: [
        "युद्ध", "लडाइँ", "सेना", "गोर्खाली", "कब्जा", "वीर", "नालापानी", "कीर्तिपुर",
        "बन्दुक", "तलवार", "आक्रमण", "हतियार", "सिपाही", "लडाइ", "कमाण्डर",
        "war", "battle", "army", "soldier", "siege", "warrior", "invasion", "military",
        "sword", "combat", "conquest", "frontline", "fortress"
    ],
    MOOD_MYSTIC: [
        "मन्दिर", "मूर्ति", "तान्त्रिक", "पूजा", "देवी", "कुमारी", "काष्ठमण्डप", "श्राप",
        "गुठी", "जात्रा", "सुनको चरा", "चमत्कार", "रहस्यमय मन्दिर", "मन्त्र", "घटस्थापना", "जमरा", "कलश", "दुर्गा",
        "महानवमी", "विजयादशमी", "तलेजु",
        "temple", "statue", "tantric", "curse", "ritual", "deity", "sacred", "priest",
        "myth", "mystic", "shrine", "goddess", "kumari", "incantation", "ghatasthapana", "jamara", "navaratri", "mahanawami", "dashami"
    ],
    MOOD_HERITAGE: [
        "फुटबल", "खेल", "कला", "चाड", "दसैँ", "पिङ", "संस्कृति", "गीत", "इतिहास",
        "पायोनियर", "नेपालको खेल", "दरबार शैली", "भवन", "सडक", "झण्डा", "ध्वजा", "प्रतीक",
        "बोनस", "पजनी", "पेश्की", "तलब", "भत्ता", "टीका", "अक्षता", "विजयादशमी",
        "football", "sport", "pioneer", "culture", "festival", "tradition", "heritage",
        "legacy", "origin", "kite", "dashain", "architect", "memoir", "everyday", "flag", "symbol", "pennant", "bonus", "salary", "tika"
    ],
    MOOD_TRIUMPHANT: [
        "प्रजातन्त्र", "क्रान्ति", "घोषणा", "संविधान", "अधिकार", "राणा शासन ढल्यो", "विद्रोह",
        "मुक्ति सेना", "स्वतन्त्रता", "दिल्ली सम्झौता", "शाही घोषणा", "विजय",
        "revolution", "democracy", "proclamation", "freedom", "liberation", "reclaimed",
        "triumph", "constitution", "treaty", "independence", "victory"
    ],
    MOOD_TENSION: [
        "षड्यन्त्र", "हत्या", "दरबार", "बन्दी", "पिकनिक", "भागे", "भण्डारखाल", "कोत",
        "राणा", "धोका", "गुपचुप", "कैदी", "खतरा", "आशङ्का", "विमान", "अपहरण", "हाइज्याक",
        "conspiracy", "escape", "murder", "assassination", "secret", "plot", "intrigue",
        "betrayal", "poison", "fled", "danger", "revolt", "coup", "ambush", "suspense",
        "picnic", "prisoner", "hijack", "plane", "heist"
    ],
}

# Curated, freely-licensed (CC0 / CC-BY / Public Domain) documentary music sources
TRACK_REGISTRY = {
    MOOD_TENSION: {
        "filename": "cinematic_ambient_tension.wav",
        "title": "Cinematic Ambient Tension",
        "url": "https://upload.wikimedia.org/wikipedia/commons/8/81/The_Escalation_%28ISRC_USUAN1400041%29.mp3",
        "fallback_filename": "tension_the_escalation.mp3",
    },
    MOOD_EPIC: {
        "filename": "epic_exotic_battle.mp3",
        "title": "Exotic Battle (Epic Historical War)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/1/18/Exotic_Battle_%28ISRC_USUAN1100451%29.mp3",
    },
    MOOD_MYSTIC: {
        "filename": "mystic_nu_flute.ogg",
        "title": "Nu Flute (Mystical Ancient Lore)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/1/14/Kevin_MacLeod_-_Nu_Flute.ogg",
    },
    MOOD_HERITAGE: {
        "filename": "heritage_art_of_silence.ogg",
        "title": "Art Of Silence (Heritage & Nostalgia)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/5/52/Uniq_-_Art_Of_Silence_V2.ogg",
    },
    MOOD_TRIUMPHANT: {
        "filename": "triumphant_day_of_chaos.mp3",
        "title": "Day of Chaos (Triumphant Uprising & Revolution)",
        "url": "https://upload.wikimedia.org/wikipedia/commons/3/3a/Day_of_Chaos_%28ISRC_USUAN1300040%29.mp3",
    },
}

_BRAINROT_CUES = (
    "brainrot", "brain rot", "meme", "unhinged", "chaotic",
    "gen z", "genz", "phonk", "trap", "viral beat", "bass", "hyper",
)

_MOOD_MUSIC_PROMPTS = {
    MOOD_TENSION: (
        "Modern dark crime-docuseries background underscore: deep pulsing sub-bass, tense muted cello ostinato, "
        "subtle metallic clockwork ticking, minimal moody synth pad, rising suspense without overwhelming drums."
    ),
    MOOD_EPIC: (
        "Modern cinematic war score background underscore: deep resonant taiko drums and madal-inspired low percussion, "
        "dark brass swells, tense bowed string ostinato, heroic and visceral atmosphere."
    ),
    MOOD_MYSTIC: (
        "Dark atmospheric Himalayan mystery underscore: haunting low bowed sarangi drone, deep warm ambient synth pad, "
        "distant temple bell harmonics, slow hypnotic frame-drum pulse, eerie and ancient."
    ),
    MOOD_TRIUMPHANT: (
        "Modern uplifting historical revolution cinema underscore: warm pulsing synth arpeggio building with deep cinematic drums "
        "and triumphant low strings, emotional and inspiring momentum."
    ),
    MOOD_HERITAGE: (
        "Modern intimate storytelling documentary underscore: warm felt piano chords, subtle bowed sarangi texture, "
        "soft organic percussion pulse, rich nostalgic cinema atmosphere."
    ),
}

_MIME_EXT = {
    "audio/mp3": ".mp3",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/flac": ".flac",
    "audio/aac": ".aac",
    "audio/m4a": ".m4a",
}


def detect_mood(topic: str | None = None, story: str | None = None, plan: dict | None = None) -> str:
    """Classify the emotional context and historical theme of the story into a musical mood."""
    combined_text = " ".join(filter(None, [
        topic or "",
        story or "",
        str(plan.get("angle", "")) if isinstance(plan, dict) else "",
        str(plan.get("reason", "")) if isinstance(plan, dict) else "",
        " ".join(plan.get("beats", [])) if isinstance(plan, dict) and isinstance(plan.get("beats"), list) else "",
    ])).lower()

    if not combined_text.strip():
        return MOOD_TENSION

    scores = {mood: 0 for mood in _MOOD_KEYWORDS}
    for mood, keywords in _MOOD_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in combined_text:
                scores[mood] += 1

    best_mood = max(scores, key=lambda m: scores[m])
    if scores[best_mood] > 0:
        return best_mood

    return MOOD_TENSION


def build_music_prompt(
    topic: str | None = None,
    story: str | None = None,
    plan: dict | None = None,
    mood: str | None = None,
    additional_prompt: str | None = None,
    visual_style: str | None = None,
    custom_music_prompt: str | None = None,
) -> str:
    """Build a crisp instrumental Lyria prompt tailored to the story, style, and user direction."""
    chosen_mood = mood or detect_mood(topic, story, plan)
    lower_dir = (additional_prompt or "").lower()

    if custom_music_prompt and custom_music_prompt.strip():
        core = f"Background score style: {custom_music_prompt.strip()}."
    elif any(cue in lower_dir for cue in _BRAINROT_CUES):
        core = (
            "Modern high-energy viral short-form instrumental beat: punchy dark Brazilian phonk and trap 808 sub-bass, "
            "tight crisp hi-hats, rhythmic glitch synth stabs, fast captivating groove suitable for chaotic storytelling."
        )
    else:
        core = _MOOD_MUSIC_PROMPTS.get(chosen_mood, _MOOD_MUSIC_PROMPTS[MOOD_TENSION])

    context_bits = []
    if topic:
        context_bits.append(f"Theme: {topic[:160]}")
    if visual_style:
        context_bits.append(f"Visual mood: {visual_style}")
    if additional_prompt and additional_prompt.strip() and not custom_music_prompt:
        context_bits.append(f"Creative vibe: {additional_prompt.strip()[:140]}")

    context_line = " | ".join(context_bits)
    parts = [
        core,
        "100% purely instrumental background underscore for a 60-second vertical video voiceover.",
        "STRICT RULES: strictly no vocals, no lyrics, no singing, no humming, no spoken words, no harsh solo lead instruments.",
        "Keep midrange warm and restrained so spoken voiceover sits clearly on top; avoid cheesy MIDI loops or abrasive drops.",
    ]
    if context_line:
        parts.append(context_line)
    return " ".join(parts)


def _extract_audio_bytes(interaction) -> tuple[bytes | None, str | None]:
    """Extract raw audio bytes and mime_type from a Gemini Interactions API response."""
    audio = getattr(interaction, "output_audio", None)
    if not audio:
        for step in getattr(interaction, "steps", None) or []:
            content = getattr(step, "content", None)
            if content and getattr(content, "data", None):
                audio = content
                break
    if not audio or not getattr(audio, "data", None):
        return None, None
    raw_data = audio.data
    audio_bytes = base64.b64decode(raw_data) if isinstance(raw_data, str) else bytes(raw_data)
    return audio_bytes, getattr(audio, "mime_type", None)


def generate_ai_music(prompt: str, output_path: str | Path) -> str | None:
    """Generate a bespoke instrumental background track using Google Lyria via Interactions API."""
    if not settings.GEMINI_API_KEY or not settings.MUSIC_MODEL:
        return None

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    candidates = list(dict.fromkeys([
        settings.MUSIC_MODEL,
        "lyria-3-pro-preview",
        "lyria-3-clip-preview",
    ]))

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    for model_name in candidates:
        if not model_name:
            continue
        try:
            logger.info("Generating bespoke instrumental music with %s", model_name)
            interaction = client.interactions.create(model=model_name, input=prompt)
            audio_bytes, mime_type = _extract_audio_bytes(interaction)
            if audio_bytes and len(audio_bytes) > 5000:
                ext = _MIME_EXT.get((mime_type or "").lower())
                final_target = target.with_suffix(ext) if ext else target
                final_target.write_bytes(audio_bytes)
                logger.info(
                    "Generated AI background music (%s, %d bytes) -> %s",
                    mime_type or "audio", len(audio_bytes), final_target.name,
                )
                return str(final_target)
            logger.warning("Music model %s returned empty or tiny audio output", model_name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("AI music generation failed with %s: %s", model_name, exc)

    return None


def _catalog_path(music_dir: Path) -> Path:
    return music_dir / "catalog.json"


def _load_catalog(music_dir: Path) -> dict:
    cat_file = _catalog_path(music_dir)
    if cat_file.exists():
        try:
            return json.loads(cat_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read music catalog %s: %s", cat_file, exc)
    return {"tracks": []}


def _save_catalog(music_dir: Path, catalog: dict) -> None:
    cat_file = _catalog_path(music_dir)
    try:
        cat_file.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not write music catalog %s: %s", cat_file, exc)


def _find_local_track_for_mood(music_dir: Path, mood: str) -> str | None:
    """Check if an existing local file in music_dir matches the requested mood."""
    catalog = _load_catalog(music_dir)
    for item in catalog.get("tracks", []):
        if item.get("mood") == mood:
            target = music_dir / item.get("filename", "")
            if target.is_file() and target.stat().st_size > 1000:
                return str(target)

    # Check for direct filename matches (e.g. tension, epic, mystic, heritage, triumphant)
    mood_slug = mood.split("_")[0]
    for ext in (".mp3", ".wav", ".ogg", ".m4a"):
        for path in music_dir.glob(f"*{mood_slug}*{ext}"):
            if path.is_file() and path.stat().st_size > 1000:
                return str(path)

    # Also check the canonical filename from TRACK_REGISTRY
    entry = TRACK_REGISTRY.get(mood)
    if entry:
        preferred = music_dir / entry["filename"]
        if preferred.is_file() and preferred.stat().st_size > 1000:
            return str(preferred)

    return None


def _download_track(url: str, dest_path: Path) -> bool:
    """Download a royalty-free audio file with stream writing."""
    try:
        logger.info("Downloading background music for context from %s -> %s", url, dest_path.name)
        response = requests.get(url, headers=HTTP_HEADERS, timeout=30, stream=True)
        response.raise_for_status()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with open(dest_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        if dest_path.stat().st_size > 1000:
            return True
        dest_path.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to download background music from %s: %s", url, exc)
        dest_path.unlink(missing_ok=True)
    return False


def _find_existing_output_audio(output_path: str | Path) -> str | None:
    target = Path(output_path)
    for candidate in [target, *[target.with_suffix(ext) for ext in (".mp3", ".wav", ".ogg", ".m4a")]]:
        if candidate.is_file() and candidate.stat().st_size > 5000:
            return str(candidate)
    return None


def get_background_music(
    topic: str | None = None,
    story: str | None = None,
    plan: dict | None = None,
    music_dir: str | Path | None = None,
    output_path: str | Path | None = None,
    additional_prompt: str | None = None,
    visual_style: str | None = None,
    music_override: str | None = None,
) -> str | None:
    """Resolve, generate (Lyria), or download appropriate background music for the story context.

    1. Applies user `--music` override ('none', local file path, or custom style prompt).
    2. When `output_path` or a custom music prompt is provided and `USE_AI_MUSIC` is enabled,
       generates a bespoke instrumental track via Google Lyria (or reuses an existing `output_path`).
    3. Otherwise falls back cleanly to local cached tracks or the curated `TRACK_REGISTRY`.
    """
    folder = Path(music_dir or settings.BACKGROUND_MUSIC_DIR)
    folder.mkdir(parents=True, exist_ok=True)

    custom_music_prompt: str | None = None
    if music_override and music_override.strip():
        override = music_override.strip()
        if override.lower() in ("none", "off", "disable", "no"):
            logger.info("Background music disabled via music override (%r)", override)
            return None
        override_path = Path(override)
        if override_path.is_file():
            logger.info("Using user-specified background music file: %s", override_path)
            return str(override_path)
        custom_music_prompt = override

    mood = detect_mood(topic, story, plan)
    logger.info("Detected background music mood: %s", mood)

    if output_path and not custom_music_prompt:
        if existing := _find_existing_output_audio(output_path):
            logger.info("Reusing existing AI background music: %s", existing)
            return existing

    if (output_path or custom_music_prompt) and settings.USE_AI_MUSIC and settings.GEMINI_API_KEY:
        prompt = build_music_prompt(
            topic=topic,
            story=story,
            plan=plan,
            mood=mood,
            additional_prompt=additional_prompt,
            visual_style=visual_style,
            custom_music_prompt=custom_music_prompt,
        )
        ai_dest = output_path or (folder / "custom_bgm.mp3")
        if generated := generate_ai_music(prompt, ai_dest):
            return generated

    local_track = _find_local_track_for_mood(folder, mood)
    if local_track:
        logger.info("Using cached background music for mood '%s': %s", mood, Path(local_track).name)
        return local_track

    # Not found locally: download the curated track for this mood
    registry_entry = TRACK_REGISTRY.get(mood)
    if registry_entry and registry_entry.get("url"):
        target_name = registry_entry["filename"]
        target_path = folder / target_name
        if _download_track(registry_entry["url"], target_path):
            catalog = _load_catalog(folder)
            catalog["tracks"].append({
                "filename": target_name,
                "mood": mood,
                "title": registry_entry.get("title", target_name),
                "url": registry_entry["url"],
            })
            _save_catalog(folder, catalog)
            logger.info("Successfully downloaded and cached background music for '%s': %s", mood, target_name)
            return str(target_path)

    # Fallback to any existing audio file in folder if download wasn't possible
    all_local = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a"))
    if all_local:
        chosen = str(all_local[0])
        logger.info("Falling back to available local background music: %s", Path(chosen).name)
        return chosen

    return None
