import re
from dataclasses import dataclass, field
from functools import lru_cache

from langchain_google_genai import ChatGoogleGenerativeAI

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.nepali import (
    bookish_words,
    expand_nepali_abbreviations,
    long_sentences,
    nepali_punctuation,
    stray_characters,
)
from ..utils.retry import retry
from .research_service import research
from .review_service import review_story
from .script_planner import ScriptPlan, plan_script


logger = get_logger(__name__)

MAX_REVISIONS = 3
BANNED_OPENERS_NE = (
    "तपाईंलाई थाहा छ",
    "के तपाईंलाई",
    "कल्पना गर्नुहोस्",
    "भनिन्छ",
    "किंवदन्ती",
    "एक समयको",
    "इतिहासमा",
    "आज हामी",
    "यो भिडियोमा",
    "नेपाल छिर्ने",
    "नेपाल छिर्दा",
    "तपाईं नेपाल आउनुभयो",
    "तपाईं नेपाल पस्दा",
)
BANNED_OPENERS_EN = (
    "did you know",
    "imagine",
    "have you ever",
    "once upon a time",
    "in history",
    "in this video",
    "today we",
    "when you visit nepal",
    "if you go to nepal",
    "upon entering nepal",
)

STORY_PROMPT = """You write gripping, cinematic, high-retention storytelling for a vertical history video about Nepal (Instagram Reels, TikTok,
YouTube Shorts) planned to run about {seconds} seconds. It is read aloud by a voice-over and shown as word-by-word captions.

TARGET LANGUAGE: {language}
AUDIENCE CONTEXT: {audience_context}

ADDITIONAL USER DIRECTION & RULES (HIGHEST PRIORITY — OVERRIDES DEFAULT STYLE/TONE WHERE APPLICABLE):
{user_direction}
If specific direction, tone, rules, or style (e.g. brainrot, meme pacing, humor, specific structure) are provided above, obey them fully while keeping historical facts grounded in the research brief.

CRITICAL MANDATE 1 - INSIDER SHARED REALITY (NEVER A TOURIST PERSPECTIVE):
- The audience is composed of local Nepalis in Nepal and the Nepali diaspora. They are ALREADY IN NEPAL!
- NEVER address the audience like a foreign traveler, tourist, or outsider visiting Nepal.
- BANNED: "नेपाल छिर्ने बित्तिकै", "तपाईं नेपाल आउनुभयो भने", "नेपाल पस्दा", "When you enter Nepal", "If you ever visit Nepal".
- ALWAYS speak from an INSIDER shared reality:
  * "विश्व २०२६ मा हुँदा, हामी नेपालीहरू मात्रै कसरी २०८३ मा बाँचिरहेका छौँ?"
  * "हामी नेपालीहरू सिधै ५७ वर्ष भविष्यको क्यालेन्डर किन चलाउँछौँ?"
  * "तपाईंलाई आफ्नो साथीहरूको योजना पागल लाग्छ? जरा हाम्रो इतिहासको यो काण्ड सुन्नुस्—"

CRITICAL MANDATE 2 - ZERO BORING LECTURES & MAXIMUM ENTERTAINMENT:
Do NOT write an educational lecture, documentary narration, or dry Wikipedia summary. Viewers instantly skip boring history classes!
Tell this like a friend spilling the most scandalous, unhinged, high-stakes 'tea' in a group chat. It must feel like a real-life thriller
filled with human drama, crazy risks, petty rivalries, insane bluffs, or shocking twists. A 17-year-old scrolling Instagram must stop dead,
get hooked instantly, find it relatable, and be compelled to send it to their group chat or tag a friend saying "bro look at this crazy history".

LANGUAGE & TONE:
{language_tone_instructions}

CLARITY & TRUSTABILITY
- Ground the drama in concrete, deeply researched trust anchors from the research brief: authentic names, real places, exact amounts. Truth is stranger than fiction! Specific evidence makes the story undeniably credible and captivating.
- The video tells ONE gripping story with rising stakes. Follow the plan beats below; do not add dry trivia from outside it.
  Leave out side details that do not move the answer forward. Keep religion out unless the topic is about it, and then stay neutral.
- Each sentence must build suspense, intrigue, or anticipation for the next sentence. Use dramatic storytelling connectors.
- Use ONLY the research brief for facts. If the brief does not confirm something, say so in one short plain sentence:
  "यसको पक्का प्रमाण भने भेटिँदैन।" Never invent it. A legend is told as a legend.

DATES & HISTORICAL ACCURACY (CRITICAL)
- For historical events in Nepal, ALWAYS write iconic dates in Nepali Bikram Sambat format.
- PRONUNCIATION RULE: Text-to-speech engines mispronounce abbreviations! NEVER write the abbreviated "वि.सं." (the voice engine corrupts it into "बिषम"). ALWAYS write it fully as "विक्रम संवत्" (e.g. "विक्रम संवत् २०३० जेठ २८") or simply with "साल" (e.g. "२०३० साल जेठ २८", "२००७ साल फागुन ७", "१९०३ साल", "२०२८ साल").
- STRICT RULE: NEVER write English/Western month names in Devanagari (such as "फेब्रुअरी", "नोभेम्बर", "मार्च", "अप्रिल"). Speech recognition mistranscribes these.
  When referencing Gregorian years, write only the year in Nepali (e.g. "सन् १९७३ मा", never "फेब्रुअरी १९७३ मा").

STRUCTURE - DOPAMINE RETENTION ENGINE
1. THE HOOK (First sentence, under 2.5 seconds):
   Must stop the scroll dead! Open with an unhinged historical shock, a crazy dilemma, or a relatable insider contrast:
   - "तपाईंलाई आफ्नो साथीहरूको योजना पागल लाग्छ? जरा यो सुन्नुस्—"
   - "नेपालको इतिहासकै सबैभन्दा अनहिन्ज्ड काण्ड, जहाँ..."
   - "विश्व २०२६ मा हुँदा, हामी नेपालीहरू मात्रै कसरी २०८३ मा बाँचिरहेका छौँ?"
   Never open with stock openers ("तपाईंलाई थाहा छ", "कल्पना गर्नुहोस्", "भनिन्छ", a date, scenery or background, and never with a question that merely
   restates the topic ("दसैँमा पिङ किन खेलिन्छ?"). A legend can be the hook: tell it as the surprising story itself, then say in the very next sentence that it is a folk tale ("यो लोककथा हो।"). Tourist openers like "नेपाल छिर्दा" are strictly banned.
2. THE SETUP & RISING STAKES:
   Jump straight into the tension! Who were the characters, what insane gamble were they taking, and what was at risk?
   Focus on the human emotions: the audacity, the panic, the greed, the impossible bluff.
3. THE TWIST & CLIMAX:
   Every great story has a turning point where things go wild ("तर ट्विस्ट त यहाँबाट सुरु भयो...", "अनि पाइलटको होस उड्यो जब...").
   Deliver the payoff with concrete historical proof.
4. SPOKEN CALL TO ACTION (CTA) & VIRAL PAYOFF (The final sentence):
   Deliver a high-converting, natural spoken call-to-action that sparks comments or shares:
   - DEBATE / COMMENT HOOK: "यदि तपाईं त्यो ठाउँमा हुनुभएको भए के गर्नुहुन्थ्यो? कमेन्टमा लेख्नुहोस्।"
   - SHARE TRIGGER: "नेपालको यो अनौठो काण्ड आफ्नो त्यो मिल्ने साथीलाई सेयर गर्नुस्।"
   - SAVE & FOLLOW: "नेपालका यस्तै रोमाञ्चक र सत्य इतिहासका लागि अहिले नै फलो गर्नुहोस्।"
   Keep the spoken CTA completely natural and integrated with the story's ending—never sound robotic or salesy.

STYLE
- Short, punchy sentences: 5 to 10 words, never more than 12. Each sentence is an energetic visual beat.
- Total length: {min_words} to {max_words} words in total, the planned length. Every sentence must build intrigue or tension.
- Plain text only: no headings, labels, emojis, quotation marks, or stage directions.

This is the voice to aim for (different stories, shown only for tone):
- ३०० वर्ष अघि मरेको राजाको ओछ्यान आज पनि हरेक दिन सजाइन्छ। पाटनका राजा योगनरेन्द्र मल्लले मर्नु अघि अचम्मको कसम खाएका थिए। उनले आफ्नै मूर्तिमाथि सुनको चरा राखे। अनि भने, यो चरा नउडेसम्म म मरेको होइन।
- तपाईं आफ्नो जब रिभ्युलाई क्रुर ठान्नुहुन्छ? मल्लकालमा फेल हुने हाकिमको टोपी दरबारको आँगनमै खोसेर बेइज्जत गरिन्थ्यो।

Hooks that worked best on this channel (translated; copy the pattern, not the topic):
- They banned this ancient dance forever after a man was swallowed alive. (a ban plus a shocking consequence)
- There is only one country on Earth where... (a uniqueness claim)
- Before celebrating its biggest festival, an entire nation pauses for... (a festival plus a surprising act)
- This king died 300 years ago, but his palace still prepares his bed. (a present-day fact that sounds impossible)
- You think your friend group has crazy ideas? Listen to how 3 boys pulled off Nepal's first plane heist. (relatable modern contrast)

## Topic
{topic}

## Plan
Through-line: {angle}
Beats, in order:
{beats}

## Research brief
{research}
"""

REVISION_NOTE = """

## Revision needed
Your previous draft:
{draft}

Fix these problems:
{feedback}

IMPORTANT RULES FOR THIS REWRITE:
- If additional user direction was provided ({user_direction}), preserve and intensify adherence to it cleanly without dropping verified facts.
- If a sentence was flagged as an audience perspective fault (e.g. treating local Nepali viewers like foreign tourists visiting Nepal), FIX IT IMMEDIATELY to speak from an insider shared reality.
- If a sentence was flagged as an unsupported claim or unconfirmed fact, REMOVE that sentence entirely from the story or replace it only with facts confirmed in the research brief. Do NOT repeat or rephrase the unconfirmed claim.
- If flagged as too educational or bookish, rewrite it with high human tension, relatable drama, and conversational tone.
- Keep the exact word count within the planned budget.

Write the full corrected narration again, following every rule above."""


def _audience_context(language: str) -> str:
    lang = (language or "ne").lower()
    if lang == "en":
        return "Global curious viewers and English-speaking Nepalis. High-retention creator style, witty, gripping, no tourist condescension."
    if lang == "hi":
        return "Hindi-speaking audience. Dramatic, high-suspense storytelling, relatable and engaging, no condescension."
    return "Local Nepalis in Nepal and the Nepali diaspora. Kathmandu street-smart Gen Z/millennials. Must speak from an INSIDER shared reality."


def _language_tone_instructions(language: str) -> str:
    lang = (language or "ne").lower()
    if lang == "en":
        return """- Write punchy, witty, high-retention creator English. Conversational, energetic, cinematic.
- Talk like a top YouTube or TikTok creator breaking down a wild heist or shocking mystery with friends.
- Sentence-ending: Use standard English punctuation (., !). Short, vivid sentences."""
    if lang == "hi":
        return """- Write dramatic, engaging, conversational Hindi in Devanagari script.
- Energetic storyteller tone, full of suspense, intrigue, and relatable modern expressions.
- Sentence-ending: Always use "।" in Devanagari, never "."."""
    return """- Conversational, punchy, modern Kathmandu street Nepali.
- Write the way an energetic Nepali storyteller talks to close friends in Kathmandu: everyday spoken Nepali in Devanagari,
  effortlessly mixed with common modern loanwords people really say (plan, mission, drama, crazy, unhinged, twist, risk, tension,
  mastermind, real-life heist, secret, shock, boss, scene). Not a news anchor, not a textbook, not a poem.
- Never use bookish or Sanskritised words. Say "भनिन्छ" or "मान्छेहरू भन्छन्", never "किंवदन्ती" or "जनविश्वास";
  "रोक" never "प्रतिबन्ध"; "देखाउँछ" never "दर्शाउँछ"; "मरिसकेका" never "दिवंगत"; "सुरु भयो" never "थालनी भयो".
- If you must use an old or unfamiliar word (पिङ, तान्त्रिक, नरबलि, पजनी), demystify it instantly in plain words
  the first time ("पजनी, मतलब हरेक वर्ष हुने भयानक जब रिभ्यु").
- Sentence-ending: Always use "।" in Devanagari, never "."."""


@dataclass
class Story:
    text: str
    research_brief: str = ""
    sources: list[dict] = field(default_factory=list)
    plan: dict = field(default_factory=dict)  # the planned length, see script_planner.ScriptPlan


@lru_cache(maxsize=1)
def _get_llm() -> ChatGoogleGenerativeAI:
    settings.require("CHAT_MODEL", "GEMINI_API_KEY")
    return ChatGoogleGenerativeAI(model=settings.CHAT_MODEL, api_key=settings.GEMINI_API_KEY)


@retry(exceptions=(Exception,), max_attempts=3, delay_seconds=5)
def _invoke(prompt: str) -> str:
    content = _get_llm().invoke(prompt).content
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    text = str(content).strip()
    if not text:
        raise RuntimeError("Story generation returned empty text")
    return text


def write_story(
    topic: str | None = None,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> Story:
    """Narration for one video.

    With a topic, web research investigates that topic. Without one, web research
    identifies an authentic, fascinating untold subject from Nepali history and researches it.
    """
    lang = (language or settings.LANGUAGE or "ne").lower()
    user_dir = (additional_prompt or "").strip() or "(none)"
    brief, sources = "", []
    if settings.USE_WEB_RESEARCH:
        try:
            result = research(topic=topic)
            brief, sources = result.brief, result.sources
        except Exception as exc:  # noqa: BLE001
            if topic:
                raise RuntimeError(f"Web research failed for the topic, not writing the story: {exc}") from exc
            logger.warning("Web research failed: %s", exc)

    try:
        plan = plan_script(topic, brief, additional_prompt=additional_prompt)
    except TypeError:
        plan = plan_script(topic, brief)
    logger.info("Planned a %ss video (about %d words): %s", plan.seconds, plan.target_words, plan.reason)
    prompt = STORY_PROMPT.format(
        seconds=plan.seconds,
        min_words=plan.min_words,
        max_words=plan.max_words,
        language=lang,
        audience_context=_audience_context(lang),
        user_direction=user_dir,
        language_tone_instructions=_language_tone_instructions(lang),
        topic=topic or "(none: choose an untold story from the research brief)",
        angle=plan.angle or "(choose one clear question and answer it)",
        beats="\n".join(f"- {beat}" for beat in plan.beats) or "- (hook, context, turns, payoff, loop ending)",
        research=brief or "(none)",
    )
    raw_draft = _invoke(prompt)
    text = nepali_punctuation(raw_draft) if lang in ("ne", "hi") else raw_draft.strip()
    for revision in range(MAX_REVISIONS + 1):
        found = _find_problems(topic, text, brief, plan, language=lang, additional_prompt=additional_prompt)
        if not found.problems:
            break
        logger.warning("Draft %d needs changes: %s", revision + 1, "; ".join(found.problems))
        if revision == MAX_REVISIONS:
            if found.off_topic:
                raise RuntimeError(f"The story still does not answer the topic after {MAX_REVISIONS} rewrites")
            if found.unsupported:
                raise RuntimeError(
                    f"The story still contains claims the research does not support after {MAX_REVISIONS} rewrites: "
                    + "; ".join(found.unsupported)
                )
            logger.warning("Using the last draft despite the notes above")
            break
        feedback = "\n".join(f"- {problem}" for problem in found.problems)
        raw_revision = _invoke(prompt + REVISION_NOTE.format(draft=text, feedback=feedback, user_direction=user_dir))
        text = nepali_punctuation(raw_revision) if lang in ("ne", "hi") else raw_revision.strip()
    if lang in ("ne", "hi"):
        text = expand_nepali_abbreviations(text)
    return Story(text=text, research_brief=brief, sources=sources, plan=plan.to_dict())


@dataclass
class _Problems:
    problems: list[str] = field(default_factory=list)
    off_topic: bool = False
    unsupported: list[str] = field(default_factory=list)


def _find_problems(
    topic: str | None,
    text: str,
    brief: str,
    plan: ScriptPlan,
    language: str = "ne",
    additional_prompt: str | None = None,
) -> _Problems:
    """What is wrong with a draft. Off-topic drafts and claims the research does not support are
    kept apart because they are the ones that must never be published."""
    lang = (language or settings.LANGUAGE or "ne").lower()
    found = _Problems()
    words = len(text.split())
    if words > plan.ceiling_words:
        found.problems.append(
            f"It is {words} words. Cut it to at most {plan.max_words} words by removing detail, not the hook."
        )
    elif words < plan.floor_words:
        found.problems.append(
            f"It is only {words} words. Write {plan.min_words} to {plan.max_words} words with the full structure."
        )

    banned = BANNED_OPENERS_EN if lang == "en" else BANNED_OPENERS_NE
    if any(text.lstrip().lower().startswith(b.lower()) for b in banned):
        found.problems.append("The first sentence is a stock or tourist opener. Open with the specific, visual shock itself from an insider perspective.")

    if lang in ("ne", "hi"):
        if stray := stray_characters(text):
            found.problems.append("These letters do not belong in Nepali or English text, remove them: " + " ".join(stray))
        if bookish := bookish_words(text):
            found.problems.append("These words are too bookish to say out loud, use the plain word: " + "; ".join(bookish))

    sentence_count = max(1, len([s for s in re.split(r"[.!?।]+", text) if s.strip()]))
    if (long := long_sentences(text)) and len(long) / sentence_count > 0.25:
        found.problems.append(
            f"{len(long)} sentences are longer than 12 words. Split them so each is 5 to 10 words, for example: {long[0]}"
        )

    if settings.USE_STORY_REVIEW:
        try:
            try:
                review = review_story(topic, text, brief, language=lang, additional_prompt=additional_prompt)
            except TypeError:
                try:
                    review = review_story(topic, text, brief, language=lang)
                except TypeError:
                    review = review_story(topic, text, brief)
        except Exception as exc:  # noqa: BLE001 - a broken reviewer must not block the video
            logger.warning("Story review failed, skipping it: %s", exc)
            return found

        if topic and not review.answers_topic:
            found.off_topic = True
            found.problems.append(f"It does not answer the topic: {topic}")
        for claim in review.unsupported_claims:
            found.unsupported.append(claim)
            found.problems.append(
                f"Remove this claim or say plainly that it is not confirmed, because the research does not support it: {claim}"
            )

        if getattr(review, "audience_perspective_fault", ""):
            found.problems.append(
                f"AUDIENCE PERSPECTIVE BLUNDER: {review.audience_perspective_fault}. "
                "The audience is already in Nepal! Speak from an insider shared reality (e.g. 'विश्व २०२६ मा हुँदा, हामी नेपालीहरू मात्रै कसरी २०८३ मा बाँचिरहेका छौँ?'). "
                "Never address viewers like foreign tourists or outsiders visiting Nepal."
            )

        if review.weak_hook:
            found.problems.append(f"The hook is weak ({review.hook_issue or 'vague'}). Open with one specific, visual shock or unhinged contrast.")

        if getattr(review, "too_educational", False):
            found.problems.append(
                "The story sounds too educational / like a textbook lecture. "
                "Rewrite it with high-stakes human drama, relatable storytelling, rising tension, and punchy conversational tone."
            )

        for part in getattr(review, "boring_or_lecture_parts", []):
            found.problems.append(f"Boring / pacing drop: {part}. Cut the dry exposition and inject suspense.")

        for part in getattr(review, "cringe_or_preachy_parts", []):
            found.problems.append(f"Cringe or preachy line: {part}. Make it natural, authentic, and relatable.")

        found.problems.extend(f"This is confusing or does not follow from the sentence before: {part}" for part in review.confusing_parts)

        if getattr(review, "missing_cta", False):
            found.problems.append(
                "The story ends without an organic spoken call to action. End with a sharp debate question, a share prompt, or a save/follow call."
            )

        if not getattr(review, "is_too_damn_good", True):
            for note in getattr(review, "actionable_rewrite_notes", []):
                found.problems.append(f"Evaluator directive: {note}")

    return found
