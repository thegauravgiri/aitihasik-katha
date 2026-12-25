import json
from dataclasses import asdict, dataclass, field

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.llm_json import ask_json
from ..utils.nepali import (
    bookish_words,
    expand_nepali_abbreviations,
    nepali_punctuation,
    stray_characters,
)
from ..utils.retry import retry
from .research_service import research
from .review_service import review_dialogue
from .story_service import (
    BANNED_OPENERS_EN,
    BANNED_OPENERS_NE,
    MAX_REVISIONS,
    _audience_context,
    _language_tone_instructions,
)


logger = get_logger(__name__)

SPEAKER_COLORS = ("#FFFFFF", "#FFD166", "#72EFDD")

VALID_EXPRESSIONS = ("neutral", "shocked", "smug", "angry", "laughing", "confused", "whispering")
VALID_GESTURES = ("talk", "lean_in", "shrug", "point", "nod", "facepalm", "table_slam")
VALID_CAMERAS = (
    "closeup_speaker",
    "ots_speaker",
    "two_shot",
    "crash_zoom",
    "orbit_reveal",
)
VALID_ARCHETYPES = ("energetic_male", "calm_male", "expressive_female", "warm_female")


@dataclass
class DialogueSpeaker:
    id: str
    name: str
    role: str
    gender: str = "male"
    voice_archetype: str = "energetic_male"
    caption_color: str = "#FFFFFF"
    visual_description: str = ""


@dataclass
class DialogueTurn:
    speaker_id: str
    text: str
    delivery: str = "Engaged conversational delivery with natural emphasis"
    interrupt: bool = False
    expression: str = "neutral"
    gesture: str = "talk"
    camera: str = "closeup_speaker"
    card_title: str | None = None
    card_subtitle: str | None = None
    real_search: str | None = None


@dataclass
class DialogueScript:
    topic: str
    story_format: str
    language: str
    setting_hint: str
    speakers: list[DialogueSpeaker] = field(default_factory=list)
    turns: list[DialogueTurn] = field(default_factory=list)
    research_brief: str = ""
    sources: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "topic": self.topic,
            "story_format": self.story_format,
            "language": self.language,
            "setting_hint": self.setting_hint,
            "speakers": [asdict(s) for s in self.speakers],
            "turns": [asdict(t) for t in self.turns],
            "research_brief": self.research_brief,
            "sources": list(self.sources),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DialogueScript":
        speakers = [
            DialogueSpeaker(**{k: v for k, v in s.items() if k in DialogueSpeaker.__dataclass_fields__})
            for s in (data.get("speakers") or [])
        ]
        turns = [
            DialogueTurn(**{k: v for k, v in t.items() if k in DialogueTurn.__dataclass_fields__})
            for t in (data.get("turns") or [])
        ]
        return cls(
            topic=str(data.get("topic") or ""),
            story_format=str(data.get("story_format") or "banter"),
            language=str(data.get("language") or "ne"),
            setting_hint=str(data.get("setting_hint") or "chiya_pasal"),
            speakers=speakers,
            turns=turns,
            research_brief=str(data.get("research_brief") or ""),
            sources=list(data.get("sources") or []),
        )

    def to_plain_text(self) -> str:
        return "\n".join(turn.text.strip() for turn in self.turns if turn.text.strip())


DIALOGUE_PROMPT = """You write viral, high-retention CONVERSATIONAL scripts for a 45–60 second vertical history video about Nepal (Instagram Reels, TikTok, YouTube Shorts).
Instead of one narrator lecturing, the story unfolds through snappy, human, high-energy SPOKEN DIALOGUE between {format_instructions}

TARGET LANGUAGE: {language}
AUDIENCE CONTEXT: {audience_context}

ADDITIONAL USER DIRECTION & RULES (HIGHEST PRIORITY — OVERRIDES DEFAULT STYLE/TONE WHERE APPLICABLE):
{user_direction}
If the user specified a setting, tone, vibe, meme/brainrot energy, or specific rules above, follow them completely while keeping historical facts faithful to the research brief.

CRITICAL MANDATE 1 - INSIDER SHARED REALITY (NEVER A TOURIST PERSPECTIVE):
- The audience is composed of local Nepalis in Nepal and the Nepali diaspora. They are ALREADY IN NEPAL.
- NEVER talk like an outsider/tourist ("नेपाल छिर्दा", "When you visit Nepal"). Speak like local Nepalis discussing their own wild history.

CRITICAL MANDATE 2 - REAL SPOKEN CONVERSATION, ZERO LECTURES:
- Each turn MUST sound like real spoken conversation — short bursts (4 to 13 words max per turn), natural push-and-pull, skepticism, interruptions ("interrupt": true), gasps, humor, or escalating conflict.
- NEVER let one speaker deliver a 2-sentence textbook paragraph. Total script across 12 to 18 turns should be roughly 105 to 165 words.
- Turn 1 MUST be a scroll-stopping hook (<2.5 seconds) that triggers curiosity or debate immediately (NO stock greetings like "नमस्ते साथी", "तपाईंलाई थाहा छ", "Did you know", "आज हामी").
- The FINAL turn MUST deliver an organic spoken CTA (a debate question to viewers, a challenge, or a share prompt — never stiff or robotic).

LANGUAGE & TONE:
{language_tone_instructions}

DATES & PRONUNCIATION (CRITICAL):
- Use Bikram Sambat dates written cleanly in full words ("विक्रम संवत् २०३०", or "२०३० साल"), NEVER abbreviated "वि.सं." (which TTS mispronounces).
- NEVER write Western month names in Devanagari ("फेब्रुअरी", "अप्रिल", etc.).

Return ONLY a JSON object with this exact shape:
{{
  "setting_hint": "one of: chiya_pasal, podcast_studio, durbar_courtyard, night_runway, dramatic_stage",
  "speakers": [
    {{
      "id": "speaker_a",
      "name": "short character name",
      "role": "e.g. Excited Insider or King Pratap Malla",
      "gender": "male or female",
      "voice_archetype": "energetic_male | calm_male | expressive_female | warm_female",
      "visual_description": "concise English visual details: clothing color, hair/hat (dhaka_topi, crown, hoodie, headphones), glasses/beard"
    }}
  ],
  "turns": [
    {{
      "speaker_id": "speaker_a",
      "text": "Spoken line in TARGET LANGUAGE (4 to 13 words, plain spoken text, no quotes or stage directions)",
      "delivery": "English TTS vocal acting cue, e.g. 'fast, conspiratorial excitement' or 'shocked incredulous gasp'",
      "interrupt": false,
      "expression": "one of: neutral, shocked, smug, angry, laughing, confused, whispering",
      "gesture": "one of: talk, lean_in, shrug, point, nod, facepalm, table_slam",
      "camera": "one of: closeup_speaker, ots_speaker, two_shot, crash_zoom, orbit_reveal",
      "card_title": "short 1-4 word bold 3D popup stat/label on key facts/dates, else null",
      "card_subtitle": "short supporting phrase for the 3D popup card, else null",
      "real_search": "short English Wikimedia Commons photo search phrase (2-5 words) when mentioning a real monument/place/person, else null"
    }}
  ]
}}

Rules on visuals & cards:
- Keep `card_title` populated on roughly 3 to 5 key turns (big dates like "२०८३ B.S. vs २०२६ A.D.", shock numbers, or key reveals) and null on the rest so cards feel impactful rather than cluttered.
- Keep `real_search` populated on at most 3 to 4 turns where a real historical photo or landmark makes the 3D card awesome; null otherwise.
- Vary `camera` dynamically across turns (start Turn 1 with `crash_zoom` or `two_shot`, alternate `closeup_speaker` and `ots_speaker`, hit `crash_zoom` on big twists).
- Include 2 speakers (or 3 only if `story_format` is `dialogue` and genuinely needed) with distinct personalities and vocal archetypes.

Topic: {topic}

Research brief:
{research}
"""

DIALOGUE_REVISION_NOTE = """
Your previous JSON draft:
{draft}

Fix these issues and return the complete corrected JSON object:
{feedback}

Rules:
- Keep strictly faithful to verified research brief facts (remove unsupported claims).
- Obey additional user direction ({user_direction}).
- Keep turns short (4 to 13 words each), punchy, conversational, and emotionally alive.
"""


def _format_instructions(story_format: str) -> str:
    if story_format == "dialogue":
        return (
            "2 (or 3) ACTUAL HISTORICAL CHARACTERS inside the event speaking directly to each other with tension, pride, panic, or cunning "
            "(for example: conspirators planning a heist, a king and queen grieving, courtiers plotting in shadows). Show the story happening live!"
        )
    return (
        "2 contrasting MODERN NEPALI FRIENDS / HOSTS (for example: an excited conspiracy-loving insider spilling wild historical tea vs. a skeptical/shocked friend reacting, pushing back, and asking what people at home actually want to know). "
        "Keep it super lively like a hit podcast or chiya-pasal argument!"
    )


def _normalize_speakers(raw_speakers: list[dict]) -> list[DialogueSpeaker]:
    speakers: list[DialogueSpeaker] = []
    for idx, item in enumerate(raw_speakers[:3]):
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or f"speaker_{idx + 1}").strip()
        gender = "female" if str(item.get("gender") or "").lower().startswith("f") else "male"
        archetype = str(item.get("voice_archetype") or "").strip()
        if archetype not in VALID_ARCHETYPES:
            if gender == "female":
                archetype = "expressive_female" if idx % 2 == 0 else "warm_female"
            else:
                archetype = "energetic_male" if idx % 2 == 0 else "calm_male"
        speakers.append(
            DialogueSpeaker(
                id=sid,
                name=str(item.get("name") or f"Speaker {idx + 1}").strip(),
                role=str(item.get("role") or "Host").strip(),
                gender=gender,
                voice_archetype=archetype,
                caption_color=SPEAKER_COLORS[idx % len(SPEAKER_COLORS)],
                visual_description=str(item.get("visual_description") or "").strip(),
            )
        )
    if len(speakers) < 2:
        speakers = [
            DialogueSpeaker(
                id="speaker_a",
                name="Aarav",
                role="Insider Storyteller",
                gender="male",
                voice_archetype="energetic_male",
                caption_color=SPEAKER_COLORS[0],
                visual_description="Nepali guy in mustard hoodie and Dhaka topi",
            ),
            DialogueSpeaker(
                id="speaker_b",
                name="Kiran",
                role="Skeptical Friend",
                gender="male",
                voice_archetype="calm_male",
                caption_color=SPEAKER_COLORS[1],
                visual_description="Nepali friend in dark denim jacket and round glasses",
            ),
        ]
    return speakers


def _normalize_turns(raw_turns: list[dict], speakers: list[DialogueSpeaker], language: str) -> list[DialogueTurn]:
    valid_ids = [s.id for s in speakers]
    turns: list[DialogueTurn] = []
    for idx, item in enumerate(raw_turns or []):
        if not isinstance(item, dict):
            continue
        raw_text = str(item.get("text") or "").strip()
        if not raw_text:
            continue
        text = nepali_punctuation(raw_text) if language in ("ne", "hi") else raw_text
        sid = str(item.get("speaker_id") or "").strip()
        if sid not in valid_ids:
            sid = valid_ids[idx % len(valid_ids)]
        expr = str(item.get("expression") or "neutral").strip()
        gest = str(item.get("gesture") or "talk").strip()
        cam = str(item.get("camera") or "closeup_speaker").strip()
        turns.append(
            DialogueTurn(
                speaker_id=sid,
                text=text,
                delivery=str(item.get("delivery") or "Energetic conversational delivery").strip(),
                interrupt=bool(item.get("interrupt", False)),
                expression=expr if expr in VALID_EXPRESSIONS else "neutral",
                gesture=gest if gest in VALID_GESTURES else "talk",
                camera=cam if cam in VALID_CAMERAS else "closeup_speaker",
                card_title=str(item.get("card_title")).strip() if item.get("card_title") else None,
                card_subtitle=str(item.get("card_subtitle")).strip() if item.get("card_subtitle") else None,
                real_search=str(item.get("real_search")).strip() if item.get("real_search") else None,
            )
        )
    return turns


def _find_dialogue_problems(
    topic: str | None,
    script: DialogueScript,
    brief: str,
    additional_prompt: str | None = None,
) -> tuple[list[str], bool, list[str]]:
    problems: list[str] = []
    off_topic = False
    unsupported: list[str] = []
    lang = script.language

    if len(script.turns) < 8:
        problems.append(f"Only {len(script.turns)} turns written; write 12 to 18 snappy back-and-forth turns.")
    elif len(script.turns) > 22:
        problems.append(f"{len(script.turns)} turns is too fragmented; tighten to 12 to 18 turns (~110–165 words total).")

    total_words = sum(len(t.text.split()) for t in script.turns)
    if total_words > 185:
        problems.append(f"Total script is {total_words} words (too long for <60s). Trim to 110–165 words.")
    elif total_words < 75:
        problems.append(f"Total script is only {total_words} words (too short). Expand the banter to 110–165 words.")

    long_turns = [t.text for t in script.turns if len(t.text.split()) > 16]
    if long_turns:
        problems.append(
            f"{len(long_turns)} turn(s) exceed 16 words (feels like a monologue). Split/tighten: {long_turns[0]}"
        )

    if len({t.speaker_id for t in script.turns}) < 2:
        problems.append("Only one speaker talks! Make sure at least two characters actively speak and react.")

    if script.turns:
        first = script.turns[0].text.lstrip().lower()
        banned = BANNED_OPENERS_EN if lang == "en" else BANNED_OPENERS_NE
        if any(first.startswith(b.lower()) for b in banned):
            problems.append("Turn 1 starts with a stock/tourist opener. Open immediately with shock, banter, or contrast.")

    plain = script.to_plain_text()
    if lang in ("ne", "hi"):
        if stray := stray_characters(plain):
            problems.append("Remove stray non-Devanagari/non-English characters: " + " ".join(stray))
        if bookish := bookish_words(plain):
            problems.append("Replace bookish words with natural spoken words: " + "; ".join(bookish))

    if settings.USE_STORY_REVIEW:
        try:
            review = review_dialogue(
                script.to_dict(),
                topic,
                brief,
                language=lang,
                additional_prompt=additional_prompt,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Dialogue review failed, skipping it: %s", exc)
            return problems, off_topic, unsupported

        if topic and not review.answers_topic:
            off_topic = True
            problems.append(f"Does not answer topic: {topic}")
        for claim in review.unsupported_claims:
            unsupported.append(claim)
            problems.append(f"Remove unsupported claim: {claim}")
        if review.audience_perspective_fault:
            problems.append(f"Audience perspective blunder: {review.audience_perspective_fault}")
        if review.weak_hook:
            problems.append(f"Weak opening hook: {review.hook_issue or 'Make Turn 1 immediately scroll-stopping'}")
        if review.too_educational:
            problems.append("Sounds too much like a lecture/textbook. Make it feel like lively real conversation.")
        for part in review.boring_or_lecture_parts:
            problems.append(f"Dry/lecture line: {part}")
        for part in review.cringe_or_preachy_parts:
            problems.append(f"Cringe/robotic line: {part}")
        for part in review.confusing_parts:
            problems.append(f"Confusing turn: {part}")
        if review.missing_cta:
            problems.append("Missing spoken viral CTA in final turn.")
        if not review.is_too_damn_good:
            for note in review.actionable_rewrite_notes:
                problems.append(f"Evaluator note: {note}")

    return problems, off_topic, unsupported


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=5)
def _generate_dialogue_json(prompt: str) -> dict:
    data = ask_json(prompt)
    if not isinstance(data, dict) or not isinstance(data.get("turns"), list):
        raise ValueError(f"Dialogue response has unexpected shape: {data!r}")
    return data


def write_dialogue(
    topic: str | None = None,
    story_format: str = "banter",
    language: str | None = None,
    additional_prompt: str | None = None,
) -> DialogueScript:
    """Write a multi-speaker conversational script ('banter' or 'dialogue') grounded in research."""
    lang = (language or settings.LANGUAGE or "ne").lower()
    fmt = story_format if story_format in ("banter", "dialogue") else "banter"
    user_dir = (additional_prompt or "").strip() or "(none)"

    brief, sources = "", []
    if settings.USE_WEB_RESEARCH:
        try:
            result = research(topic=topic)
            brief, sources = result.brief, result.sources
        except Exception as exc:  # noqa: BLE001
            if topic:
                raise RuntimeError(f"Web research failed for dialogue topic: {exc}") from exc
            logger.warning("Web research failed: %s", exc)

    prompt = DIALOGUE_PROMPT.format(
        format_instructions=_format_instructions(fmt),
        language=lang,
        audience_context=_audience_context(lang),
        user_direction=user_dir,
        language_tone_instructions=_language_tone_instructions(lang),
        topic=topic or "(none: pick a fascinating untold Nepali historical mystery or event from research)",
        research=brief or "(none)",
    )

    data = _generate_dialogue_json(prompt)
    speakers = _normalize_speakers(data.get("speakers") or [])
    turns = _normalize_turns(data.get("turns") or [], speakers, lang)
    script = DialogueScript(
        topic=topic or "",
        story_format=fmt,
        language=lang,
        setting_hint=str(data.get("setting_hint") or ("durbar_courtyard" if fmt == "dialogue" else "chiya_pasal")).strip(),
        speakers=speakers,
        turns=turns,
        research_brief=brief,
        sources=sources,
    )

    for revision in range(MAX_REVISIONS):
        problems, off_topic, unsupported = _find_dialogue_problems(
            topic, script, brief, additional_prompt=additional_prompt
        )
        if not problems:
            break
        logger.warning("Dialogue draft %d needs changes: %s", revision + 1, "; ".join(problems))
        if revision == MAX_REVISIONS - 1:
            if off_topic:
                raise RuntimeError(f"Dialogue still off-topic after {MAX_REVISIONS} revisions")
            if unsupported:
                raise RuntimeError(
                    "Dialogue still has unsupported claims: " + "; ".join(unsupported)
                )
            logger.warning("Using last dialogue draft despite reviewer notes")
            break
        feedback = "\n".join(f"- {p}" for p in problems)
        revised = _generate_dialogue_json(
            prompt
            + DIALOGUE_REVISION_NOTE.format(
                draft=json.dumps(script.to_dict(), ensure_ascii=False, indent=2),
                feedback=feedback,
                user_direction=user_dir,
            )
        )
        speakers = _normalize_speakers(revised.get("speakers") or [])
        turns = _normalize_turns(revised.get("turns") or [], speakers, lang)
        script = DialogueScript(
            topic=topic or "",
            story_format=fmt,
            language=lang,
            setting_hint=str(revised.get("setting_hint") or script.setting_hint).strip(),
            speakers=speakers,
            turns=turns,
            research_brief=brief,
            sources=sources,
        )

    if lang in ("ne", "hi"):
        for turn in script.turns:
            turn.text = expand_nepali_abbreviations(turn.text)

    return script
