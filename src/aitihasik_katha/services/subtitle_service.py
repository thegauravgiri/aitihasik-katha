import difflib
import re
from functools import lru_cache

from google.api_core.exceptions import GoogleAPICallError, InvalidArgument
from google.cloud.speech_v2 import SpeechClient
from google.cloud.speech_v2.types import cloud_speech

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.gcs import delete_file_from_gcs, upload_file_to_gcs
from ..utils.nepali import nepali_punctuation
from ..utils.retry import retry

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def _get_client() -> SpeechClient:
    return SpeechClient()


@retry(exceptions=(GoogleAPICallError,), max_attempts=3, delay_seconds=10)
def _generate_transcription(
    audio_file: str, phrase_hints: list[str] | None = None, language: str | None = None
) -> cloud_speech.RecognizeResponse:
    """Transcribe a GCS audio file URI with word-level time offsets."""
    features = cloud_speech.RecognitionFeatures(
        enable_word_time_offsets=True,
        # enable_automatic_punctuation=True,
    )

    adaptation = None
    if phrase_hints:
        valid = [cloud_speech.PhraseSet.Phrase(value=p) for p in phrase_hints if p.strip()]
        if valid:
            adaptation = cloud_speech.SpeechAdaptation(
                phrase_sets=[
                    cloud_speech.SpeechAdaptation.AdaptationPhraseSet(
                        inline_phrase_set=cloud_speech.PhraseSet(phrases=valid[:1000])
                    )
                ]
            )

    lang = (language or settings.LANGUAGE or "ne").lower()
    if lang == "en":
        language_codes = ["en-US"]
    elif lang == "hi":
        language_codes = ["hi-IN"]
    else:
        language_codes = ["ne-NP"]

    config = cloud_speech.RecognitionConfig(
        auto_decoding_config=cloud_speech.AutoDetectDecodingConfig(),
        language_codes=language_codes,
        model="long",
        features=features,
        adaptation=adaptation,
    )

    file_metadata = cloud_speech.BatchRecognizeFileMetadata(uri=audio_file)
    request = cloud_speech.BatchRecognizeRequest(
        recognizer=f"projects/{settings.PROJECT_ID}/locations/global/recognizers/_",
        config=config,
        files=[file_metadata],
        recognition_output_config=cloud_speech.RecognitionOutputConfig(
            inline_response_config=cloud_speech.InlineOutputConfig(),
        ),
    )

    try:
        operation = _get_client().batch_recognize(request=request)
    except InvalidArgument as exc:
        if adaptation:
            logger.warning("Speech adaptation rejected by recognizer (%s); retrying without adaptation", exc)
            config.adaptation = None
            request.config = config
            operation = _get_client().batch_recognize(request=request)
        else:
            raise

    response = operation.result(timeout=120)
    return response.results[audio_file].transcript


def generate_transcription(
    audio_file_path: str, phrase_hints: list[str] | None = None, language: str | None = None
):
    settings.require("BUCKET", "PROJECT_ID")
    bucket_file_path = upload_file_to_gcs(settings.BUCKET, audio_file_path, audio_file_path, return_public=False)
    try:
        return _generate_transcription(bucket_file_path, phrase_hints=phrase_hints, language=language)
    finally:
        delete_file_from_gcs(bucket_file_path)


def get_subtitle(speech_to_text_response) -> list[tuple[tuple[float, float], str]]:
    subs = []
    for result in speech_to_text_response.results:
        for words in result.alternatives[0].words:
            start_time = words.start_offset.total_seconds()
            end_time = words.end_offset.total_seconds()
            subs.append(((start_time, end_time), nepali_punctuation(words.word)))
    return subs


def _norm_token(word: str) -> str:
    return re.sub(r"[।?!,.;:\"'()\-—]", "", word).strip().lower()


def align_subtitles_to_script(
    stt_subtitles: list[tuple[tuple[float, float], str]],
    script_text: str,
    language: str | None = None,
) -> list[tuple[tuple[float, float], str]]:
    """Replace misheard STT words with exact ground-truth script words while preserving STT timings."""
    if not stt_subtitles or not (script_text or "").strip():
        return list(stt_subtitles or [])

    lang = (language or settings.LANGUAGE or "ne").lower()
    raw_words = [w for w in script_text.strip().split() if w.strip()]
    script_words = [nepali_punctuation(w) if lang in ("ne", "hi") else w for w in raw_words]
    if not script_words:
        return list(stt_subtitles)

    stt_norm = [_norm_token(item[1]) for item in stt_subtitles]
    scr_norm = [_norm_token(w) for w in script_words]

    matcher = difflib.SequenceMatcher(None, stt_norm, scr_norm, autojunk=False)
    aligned: list[tuple[tuple[float, float], str]] = []
    total_end = float(stt_subtitles[-1][0][1])

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "delete":
            continue
        if tag == "equal":
            for si, sj in zip(range(i1, i2), range(j1, j2)):
                aligned.append(((float(stt_subtitles[si][0][0]), float(stt_subtitles[si][0][1])), script_words[sj]))
            continue

        # Map 'replace' or 'insert' script words evenly across the matching audio window.
        if i2 > i1:
            span_start = float(stt_subtitles[i1][0][0])
            span_end = float(stt_subtitles[i2 - 1][0][1])
        else:
            prev_end = float(stt_subtitles[i1 - 1][0][1]) if i1 > 0 else 0.0
            next_start = float(stt_subtitles[i1][0][0]) if i1 < len(stt_subtitles) else total_end
            span_start = prev_end
            span_end = max(prev_end + 0.15 * max(1, j2 - j1), next_start)

        span_dur = max(0.1 * max(1, j2 - j1), span_end - span_start)
        step = span_dur / float(max(1, j2 - j1))
        for k, sj in enumerate(range(j1, j2)):
            s0 = round(span_start + k * step, 2)
            s1 = round(max(s0 + 0.08, span_start + (k + 1) * step), 2)
            aligned.append(((s0, s1), script_words[sj]))

    return aligned

if __name__ == "__main__":
    print(generate_transcription('runs/9f73f49c-8665-4626-ab97-a2754dc6f3be/audios/story.mp3'))