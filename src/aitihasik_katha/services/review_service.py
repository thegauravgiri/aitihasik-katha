from dataclasses import dataclass, field

from ..utils.llm_json import ask_json
from ..utils.retry import retry


REVIEW_PROMPT = """You are the Chief Viral Content Strategist and Guardrailing Evaluator for high-retention short-form history videos about Nepal (Instagram Reels, TikTok, YouTube Shorts).
Your sole job is to review the video narration with extreme rigor and guardrail standards. You must identify every flaw, weak hook, tourist perspective blunder, boring exposition, or cringe line, and demand changes until the entire script is captivating, thrilling, and certified too damn good to skip.

Target Language: {language}
Target Audience: {audience_desc}

Topic: {topic}

Additional user direction (highest priority; follow strictly if provided):
{user_direction}

Research brief:
{research}

Narration:
{story}

Return ONLY a JSON object with this exact shape:
{{
  "answers_topic": true or false,
  "audience_perspective_fault": "...",
  "weak_hook": true or false,
  "hook_issue": "...",
  "too_educational": true or false,
  "boring_or_lecture_parts": ["..."],
  "cringe_or_preachy_parts": ["..."],
  "unsupported_claims": ["..."],
  "confusing_parts": ["..."],
  "missing_cta": true or false,
  "virality_score": 8.5,
  "is_too_damn_good": true or false,
  "actionable_rewrite_notes": ["..."]
}}

EVALUATION CRITERIA & STRICT GUARDRAILS:

1. AUDIENCE PERSPECTIVE GUARDRAIL (CRITICAL):
   - For Nepali narration (and general Nepal content), the audience is LOCAL NEPALIS in Nepal and the Nepali diaspora. They are ALREADY IN NEPAL or intimately identify with it.
   - FATAL FLAW: Speaking to the audience like a foreign tourist or outsider visiting Nepal (e.g., "नेपाल छिर्ने बित्तिकै तपाईं सिधै ५७ वर्ष भविष्यमा पुग्नुहुन्छ", "तपाईं नेपाल आउनुभयो भने", "नेपाल पस्दा", "When you visit Nepal", "If you ever go to Nepal"). This completely shatters immersion and instantly alienates local viewers!
   - INSIDER SHARED REALITY: The script must speak from within our shared reality (e.g., "विश्व २०२६ मा हुँदा, हामी नेपालीहरू मात्रै कसरी २०८३ मा बाँचिरहेका छौँ?", "हामी नेपालीहरू आज पनि सिधै ५७ वर्ष भविष्यको क्यालेन्डर किन चलाउँछौँ?").
   - If the script addresses the audience as an outsider or tourist arriving in Nepal, set "audience_perspective_fault" to a clear explanation of what phrase violated this. Otherwise, use an empty string "".

2. HOOK SCROLL-STOPPER (Under 2.5 seconds):
   - "weak_hook": true if the opening sentence fails to halt scrolling within 2.5 seconds. Disqualifiers: generic "what if...", "did you know...", scenic descriptions, slow background intros, or merely repeating the topic. A viral hook presents an unhinged shock, crazy dilemma, or relatable insider contrast.
   - "hook_issue": One concise sentence explaining the hook flaw, or "".

3. ZERO BORING LECTURES & NO CLASSROOM TONE:
   - "too_educational": true if it sounds like a teacher reading from a textbook, a dry Wikipedia entry, or a boring documentary voiceover.
   - "boring_or_lecture_parts": Quote specific lines where narrative tension flatlines, dates/facts are dumped without drama, or pacing drags. Empty list if none.

4. ZERO CRINGE OR PREACHINESS:
   - "cringe_or_preachy_parts": Quote any lines that sound preachy, patronizing, overly sentimental, or fake-deep. Gen Z skips preachiness immediately. Empty list if none.

5. TRUTH & INTEGRITY:
   - "answers_topic": true only if narration directly answers the topic question. (True if topic is "(none)").
   - "unsupported_claims": Specific names, dates, numbers, or claims not verified by the research brief. Empty list if none.
   - "confusing_parts": Put yourself in the place of a 16-year-old in Kathmandu who knows no history and hears this once at normal speed. Quote any sentence they would not understand, that does not follow, repeats, or contradicts. Empty list if none.

6. SPOKEN VIRAL CALL TO ACTION (CTA):
   - "missing_cta": true if the script ends abruptly without an organic spoken CTA (debate question, share prompt, or save/follow trigger).

7. VIRALITY SCORE & "TOO DAMN GOOD" VERDICT:
   - "virality_score": Number between 1.0 and 10.0 reflecting viral potential, retention power, and shareability.
   - "is_too_damn_good": true ONLY IF virality_score >= 8.5, weak_hook is false, audience_perspective_fault is "", too_educational is false, boring_or_lecture_parts is empty, cringe_or_preachy_parts is empty, unsupported_claims is empty, and missing_cta is false.
   - "actionable_rewrite_notes": Punchy, specific instructions on how to transform the script into an unskippable 10/10 masterpiece.

8. USER DIRECTION COMPLIANCE (WHEN PROVIDED):
   - If "Additional user direction" is provided (not "(none)"), the script MUST faithfully follow that style, tone, or rule (for example, brainrot, meme pacing, Gen-Z humor, chaotic delivery).
   - Do NOT penalize slang, meme pacing, or chaotic humor explicitly requested by the user as "cringe_or_preachy_parts", "confusing_parts", or "weak_hook".
   - If the script ignores or dilutes the user's explicit direction, record a specific fix in "actionable_rewrite_notes" and set "is_too_damn_good": false.
"""


def _audience_description(language: str) -> str:
    lang = (language or "ne").lower()
    if lang == "en":
        return "Global curious viewers and English-speaking Nepalis. High-retention creator style, witty, gripping, no tourist condescension."
    if lang == "hi":
        return "Hindi-speaking audience. Dramatic, high-suspense storytelling, relatable and engaging, no condescension."
    return "Local Nepalis in Nepal and the Nepali diaspora. Kathmandu street-smart Gen Z/millennials. Must speak from an INSIDER shared reality."


@dataclass
class Review:
    answers_topic: bool = True
    unsupported_claims: list[str] = field(default_factory=list)
    weak_hook: bool = False
    hook_issue: str = ""
    confusing_parts: list[str] = field(default_factory=list)
    missing_cta: bool = False
    too_educational: bool = False
    audience_perspective_fault: str = ""
    boring_or_lecture_parts: list[str] = field(default_factory=list)
    cringe_or_preachy_parts: list[str] = field(default_factory=list)
    virality_score: float = 8.5
    is_too_damn_good: bool = True
    actionable_rewrite_notes: list[str] = field(default_factory=list)


def _strings(value) -> list[str]:
    return [str(v).strip() for v in value if str(v).strip()] if isinstance(value, list) else []


DIALOGUE_REVIEW_PROMPT = """You are the Chief Viral Content Strategist and Guardrailing Evaluator for dialogue-driven, multi-character short-form history videos about Nepal (Instagram Reels, TikTok, YouTube Shorts).
Your sole job is to review the conversational script with extreme rigor and demand changes until the dialogue feels completely natural, hilarious/shocking, snappy, and certified too damn good to skip.

Target Language: {language}
Target Audience: {audience_desc}

Topic: {topic}

Additional user direction (highest priority; follow strictly if provided):
{user_direction}

Research brief:
{research}

Dialogue JSON:
{dialogue}

Return ONLY a JSON object with this exact shape:
{{
  "answers_topic": true or false,
  "audience_perspective_fault": "...",
  "weak_hook": true or false,
  "hook_issue": "...",
  "too_educational": true or false,
  "boring_or_lecture_parts": ["..."],
  "cringe_or_preachy_parts": ["..."],
  "unsupported_claims": ["..."],
  "confusing_parts": ["..."],
  "missing_cta": true or false,
  "virality_score": 8.5,
  "is_too_damn_good": true or false,
  "actionable_rewrite_notes": ["..."]
}}

EVALUATION CRITERIA & DIALOGUE GUARDRAILS:

1. AUDIENCE PERSPECTIVE GUARDRAIL (CRITICAL):
   - Local Nepalis in Nepal and Nepali diaspora; speak from an INSIDER shared reality.
   - FATAL FLAW: Speaking like a tourist visiting Nepal ("नेपाल छिर्दा", "When you visit Nepal"). Flag in "audience_perspective_fault". Otherwise "".

2. HOOK SCROLL-STOPPER (Turn 1, under 2.5 seconds):
   - "weak_hook": true if Turn 1 does not immediately grab attention with shock, conflict, interruption, or relatable contrast.

3. REAL CONVERSATION VS. TWO ROBOTS LECTURING (CRITICAL):
   - "too_educational": true if speakers take turns reciting Wikipedia trivia or textbook paragraphs.
   - Flag any turn over 15 words or any dry exposition dump in "boring_or_lecture_parts".
   - Flag lack of real banter/contrast (reactions, skepticism, interruptions like "पख पख, साँच्चै?!", gasps, emotional pushes) in "actionable_rewrite_notes" and set "is_too_damn_good": false.

4. ZERO CRINGE / ROBOTIC POLITENESS:
   - Quote fake-polite greetings ("नमस्ते साथी, आज म तिमीलाई भन्छु...") or preachy lines in "cringe_or_preachy_parts".

5. TRUTH & CLARITY:
   - "answers_topic": true only if the conversation actually resolves the topic.
   - "unsupported_claims": specific historical names, dates, numbers, or claims not backed by the research brief.
   - "confusing_parts": turns that don't flow logically in spoken conversation.

6. SPOKEN CTA & VIRALITY:
   - "missing_cta": true if the final turn lacks a natural spoken debate hook, share prompt, or follow trigger.
   - "virality_score": 1.0–10.0; "is_too_damn_good" true ONLY IF score >= 8.5 and zero flaws above.

7. USER DIRECTION COMPLIANCE (WHEN PROVIDED):
   - If "Additional user direction" is provided (not "(none)"), speakers MUST obey that style/tone/setting. Do not penalize user-requested slang, meme pacing, or brainrot humor as cringe or confusing.
"""


def _parse_review_data(data: dict) -> Review:
    if not isinstance(data, dict):
        raise ValueError(f"Review has unexpected shape: {data!r}")

    answers_topic = bool(data.get("answers_topic", True))
    unsupported_claims = _strings(data.get("unsupported_claims"))
    weak_hook = bool(data.get("weak_hook", False))
    hook_issue = str(data.get("hook_issue") or "").strip()
    confusing_parts = _strings(data.get("confusing_parts"))
    missing_cta = bool(data.get("missing_cta", False))
    too_educational = bool(data.get("too_educational", False))
    audience_perspective_fault = str(data.get("audience_perspective_fault") or "").strip()
    boring_or_lecture_parts = _strings(data.get("boring_or_lecture_parts"))
    cringe_or_preachy_parts = _strings(data.get("cringe_or_preachy_parts"))
    actionable_rewrite_notes = _strings(data.get("actionable_rewrite_notes"))

    try:
        virality_score = float(data.get("virality_score", 8.5))
    except (TypeError, ValueError):
        virality_score = 8.5

    has_flaws = bool(
        not answers_topic
        or unsupported_claims
        or weak_hook
        or audience_perspective_fault
        or too_educational
        or boring_or_lecture_parts
        or cringe_or_preachy_parts
        or confusing_parts
        or missing_cta
        or virality_score < 8.5
    )
    raw_too_good = bool(data.get("is_too_damn_good", True))
    is_too_damn_good = raw_too_good and not has_flaws

    return Review(
        answers_topic=answers_topic,
        unsupported_claims=unsupported_claims,
        weak_hook=weak_hook,
        hook_issue=hook_issue,
        confusing_parts=confusing_parts,
        missing_cta=missing_cta,
        too_educational=too_educational,
        audience_perspective_fault=audience_perspective_fault,
        boring_or_lecture_parts=boring_or_lecture_parts,
        cringe_or_preachy_parts=cringe_or_preachy_parts,
        virality_score=virality_score,
        is_too_damn_good=is_too_damn_good,
        actionable_rewrite_notes=actionable_rewrite_notes,
    )


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=5)
def review_story(
    topic: str | None,
    story: str,
    research_brief: str,
    language: str = "ne",
    additional_prompt: str | None = None,
) -> Review:
    audience_desc = _audience_description(language)
    prompt = REVIEW_PROMPT.format(
        topic=topic or "(none)",
        user_direction=(additional_prompt or "").strip() or "(none)",
        research=research_brief or "(none)",
        story=story,
        language=language,
        audience_desc=audience_desc,
    )
    return _parse_review_data(ask_json(prompt))


@retry(exceptions=(Exception,), max_attempts=2, delay_seconds=5)
def review_dialogue(
    dialogue: dict | str,
    topic: str | None,
    research_brief: str,
    language: str = "ne",
    additional_prompt: str | None = None,
) -> Review:
    import json

    audience_desc = _audience_description(language)
    dialogue_text = dialogue if isinstance(dialogue, str) else json.dumps(dialogue, ensure_ascii=False, indent=2)
    prompt = DIALOGUE_REVIEW_PROMPT.format(
        topic=topic or "(none)",
        user_direction=(additional_prompt or "").strip() or "(none)",
        research=research_brief or "(none)",
        dialogue=dialogue_text,
        language=language,
        audience_desc=audience_desc,
    )
    return _parse_review_data(ask_json(prompt))
