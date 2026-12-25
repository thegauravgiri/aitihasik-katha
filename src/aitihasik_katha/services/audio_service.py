import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from google.api_core.exceptions import GoogleAPICallError
from google.cloud import texttospeech
from moviepy import AudioArrayClip, AudioFileClip
from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.nepali import expand_nepali_abbreviations, nepali_punctuation
from ..utils.retry import retry


VOICE_PROMPTS = [
    "Clear, engaging storytelling voice with a fast pace, confident tone, crisp pronunciation, and strong emphasis on hook words for high retention.",
    "Cinematic documentary-style voice with a fast pace, authoritative tone, sharp articulation, and impactful emphasis on key moments.",
    "High-energy viral shorts voice with fast-paced delivery, dynamic rhythm, strong hooks, and punchy emphasis to retain attention instantly.",
    "Dramatic storytelling voice with a fast pace, mysterious tone, cinematic flow, and suspense-driven emphasis.",
    "Smooth but engaging narration voice with a fast pace, warm tone, and clear articulation designed for continuous attention.",
    "Epic cinematic voice with a fast pace, powerful tone, strong dramatic emphasis, and trailer-like intensity.",
    "Hook-optimized voice with fast opening delivery, sharp clarity, and strong emphasis on curiosity-driven words to grab attention immediately.",
    "Natural creator-style voice with a fast, expressive tone, smooth flow, and engaging emphasis for viral storytelling content.",
]


logger = get_logger(__name__)


def _safe_vocal_vibe_hint(additional_prompt: str | None) -> str:
    """Map freeform creative directives into a short vocal-only pace hint for TTS."""
    raw = (additional_prompt or "").lower()
    if not raw.strip():
        return ""
    if any(k in raw for k in ("brainrot", "brain rot", "brain rod", "chaotic", "unhinged", "hype", "fast", "viral", "energetic", "meme")):
        return "Fast, punchy, high-energy vocal pace."
    if any(k in raw for k in ("calm", "soft", "whisper", "sad", "emotional", "slow", "somber")):
        return "Measured, expressive, emotional vocal pace."
    if any(k in raw for k in ("scary", "horror", "dark", "suspense", "mystery", "thriller")):
        return "Tense, dramatic, suspenseful vocal delivery."
    if any(k in raw for k in ("funny", "comedy", "roast", "sarcastic")):
        return "Playful, snappy, expressive vocal delivery."
    return ""


@lru_cache(maxsize=1)
def _get_client() -> texttospeech.TextToSpeechClient:
    return texttospeech.TextToSpeechClient()


def get_audio_duration(audio_filepath: str) -> timedelta:
    audio_clip = AudioFileClip(audio_filepath)
    duration = timedelta(seconds=audio_clip.duration)
    audio_clip.close()
    return duration


@retry(exceptions=(GoogleAPICallError,), max_attempts=3, delay_seconds=5)
def _synthesize_speech(
    synthesis_input: texttospeech.SynthesisInput,
    voice: texttospeech.VoiceSelectionParams,
    audio_config: texttospeech.AudioConfig,
):
    return _get_client().synthesize_speech(
        input=synthesis_input,
        voice=voice,
        audio_config=audio_config,
    )


_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _awaj_credentials() -> tuple[str, str]:
    """Resolve HTTP Basic Auth credentials for the Awaj TTS service."""
    user = (
        settings.AWAJ_TTS_USER
        or settings.TTS_USER
        or os.getenv("AWAJ_TTS_USER", "")
        or os.getenv("TTS_USER", "")
    ).strip()
    password = (
        settings.AWAJ_TTS_PASS
        or settings.TTS_PASS
        or os.getenv("AWAJ_TTS_PASS", "")
        or os.getenv("TTS_PASS", "")
    ).strip()
    if not user or not password:
        raise RuntimeError(
            "Missing Awaj TTS credentials: set AWAJ_TTS_USER and AWAJ_TTS_PASS "
            "(or TTS_USER and TTS_PASS) in .env"
        )
    return user, password


def _split_tts_sentences(text: str, max_clause_chars: int = 180) -> list[str]:
    """Split text into short single sentences so Awaj TTS never slurs long runs."""
    cleaned = re.sub(r"\s+", " ", (text or "").replace("\r\n", "\n").strip())
    if not cleaned:
        return []

    raw_sentences: list[str] = []
    for line in (text or "").replace("\r\n", "\n").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        # Split after terminal punctuation (preserving decimals like 4.5).
        parts = re.split(r"(?<=[।?!]|(?<!\d)\.(?!\d))\s+", line)
        for p in parts:
            p = p.strip()
            if p:
                raw_sentences.append(p)

    sentences: list[str] = []
    for sent in raw_sentences:
        if len(sent) <= max_clause_chars:
            sentences.append(sent)
            continue
        clauses = re.split(r"(?<=[,;—])\s+", sent)
        buf = ""
        for clause in clauses:
            clause = clause.strip()
            if not clause:
                continue
            if not buf:
                buf = clause
            elif len(buf) + 1 + len(clause) <= max_clause_chars:
                buf = f"{buf} {clause}"
            else:
                sentences.append(buf)
                buf = clause
        if buf:
            sentences.append(buf)
    return sentences


def _synthesize_awaj_sentence(
    text: str,
    output_wav: str | Path,
    voice_id: str | None = None,
    max_attempts: int = 4,
) -> str:
    """Synthesize a single sentence via Awaj TTS (24 kHz mono WAV) with retry."""
    user, password = _awaj_credentials()
    vid = (voice_id or settings.AWAJ_TTS_VOICE_ID).strip()
    url = f"{settings.AWAJ_TTS_BASE_URL.rstrip('/')}/{vid}"
    payload = {"text": text, "num_step": str(settings.AWAJ_TTS_NUM_STEP)}
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)

    last_error = "unknown error"
    for attempt in range(max_attempts):
        try:
            response = requests.post(
                url,
                auth=(user, password),
                data=payload,
                timeout=settings.AWAJ_TTS_TIMEOUT_SECONDS,
            )
            content = response.content or b""
            if response.status_code == 200 and len(content) > 5000 and content[:4] == b"RIFF":
                out.write_bytes(content)
                return str(out)
            last_error = f"HTTP {response.status_code}, bytes={len(content)}"
        except requests.RequestException as exc:
            last_error = type(exc).__name__

        if attempt < max_attempts - 1:
            logger.warning(
                "Awaj TTS attempt %d/%d failed (%s); retrying in 3s",
                attempt + 1,
                max_attempts,
                last_error,
            )
            time.sleep(3)

    raise RuntimeError(f"Awaj TTS failed after {max_attempts} attempts ({last_error})")


def _clean_awaj_clip(raw_wav: str | Path, clean_wav: str | Path) -> str:
    """Trim leading/trailing silence, loudnorm to -16 LUFS, and resample to 48 kHz mono WAV."""
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    raw_p = Path(raw_wav)
    clean_p = Path(clean_wav)
    clean_p.parent.mkdir(parents=True, exist_ok=True)

    full_filter = (
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
        "areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
        "areverse,"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    fallback_filter = "loudnorm=I=-16:TP=-1.5:LRA=11"

    for af in (full_filter, fallback_filter):
        res = subprocess.run(
            [
                ffmpeg_bin,
                "-v",
                "error",
                "-y",
                "-i",
                str(raw_p),
                "-af",
                af,
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(clean_p),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and clean_p.is_file() and clean_p.stat().st_size > 1024:
            return str(clean_p)

    raise RuntimeError(f"ffmpeg _clean_awaj_clip failed for {raw_p}: {res.stderr.strip()}")


def _stitch_wav_clips_to_mp3(
    wav_paths: list[str],
    output_mp3: str | Path,
    gap_seconds: float = 0.16,
) -> str:
    """Concatenate 48 kHz mono PCM WAV clips with breathable gaps and encode as MP3."""
    if not wav_paths:
        raise ValueError("No cleaned WAV clips to stitch")

    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    out_p = Path(output_mp3)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_combined:
        combined_wav = tmp_combined.name

    try:
        gap_frames = b""
        sample_rate = 48000
        sampwidth = 2
        nchannels = 1
        with wave.open(combined_wav, "wb") as out_w:
            for idx, wp in enumerate(wav_paths):
                with wave.open(wp, "rb") as in_w:
                    if idx == 0:
                        sample_rate = in_w.getframerate()
                        sampwidth = in_w.getsampwidth()
                        nchannels = in_w.getnchannels()
                        out_w.setnchannels(nchannels)
                        out_w.setsampwidth(sampwidth)
                        out_w.setframerate(sample_rate)
                        if gap_seconds > 0:
                            gap_frames = b"\x00" * (
                                int(round(gap_seconds * sample_rate)) * sampwidth * nchannels
                            )
                    elif gap_frames:
                        out_w.writeframes(gap_frames)
                    out_w.writeframes(in_w.readframes(in_w.getnframes()))

        res = subprocess.run(
            [
                ffmpeg_bin,
                "-v",
                "error",
                "-y",
                "-i",
                combined_wav,
                "-c:a",
                "libmp3lame",
                "-ar",
                str(sample_rate),
                "-ac",
                str(nchannels),
                "-b:a",
                "128k",
                str(out_p),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not out_p.is_file() or out_p.stat().st_size == 0:
            raise RuntimeError(f"ffmpeg MP3 encode failed: {res.stderr.strip()}")
    finally:
        if os.path.exists(combined_wav):
            os.remove(combined_wav)

    return str(out_p)


def _generate_awaj_audio(
    text: str,
    output_path: str,
    language: str | None = None,
    voice_id: str | None = None,
    gap_seconds: float = 0.16,
) -> str:
    """Synthesize text sentence-by-sentence via Awaj TTS, trim/normalize, and write MP3."""
    lang = (language or settings.LANGUAGE or "ne").lower()
    tts_text = expand_nepali_abbreviations(text) if lang in ("ne", "hi") else text
    sentences = _split_tts_sentences(tts_text)
    if not sentences:
        raise ValueError("Cannot synthesize empty narration text")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="awaj_tts_") as tmpdir:
        tmp = Path(tmpdir)
        jobs = [(idx, sent, str(tmp / f"raw_{idx:03d}.wav")) for idx, sent in enumerate(sentences)]
        workers = max(1, min(len(jobs), int(settings.AWAJ_TTS_MAX_WORKERS or 2)))

        def _synth(job: tuple[int, str, str]) -> str:
            _, sent, raw_wav = job
            return _synthesize_awaj_sentence(sent, raw_wav, voice_id=voice_id)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            raw_paths = list(executor.map(_synth, jobs))

        clean_paths = [
            _clean_awaj_clip(raw_wav, tmp / f"clean_{idx:03d}.wav")
            for idx, raw_wav in enumerate(raw_paths)
        ]
        _stitch_wav_clips_to_mp3(clean_paths, output_path, gap_seconds=gap_seconds)

    logger.info(
        "Awaj TTS synthesized %d sentence(s) (voice=%s) -> %s",
        len(sentences),
        voice_id or settings.AWAJ_TTS_VOICE_ID,
        output_path,
    )
    return output_path


def generate_audio(
    text: str,
    output_path: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    """Generate an MP3 audio file from plain text narration in the selected language."""
    provider = (settings.TTS_PROVIDER or "awaj").strip().lower()
    if provider == "awaj":
        return _generate_awaj_audio(text, output_path, language=language, gap_seconds=0.16)

    settings.require("AUDIO_MODEL")
    voice_prompt = random.choice(VOICE_PROMPTS)
    vibe_hint = _safe_vocal_vibe_hint(additional_prompt)
    if vibe_hint:
        voice_prompt = f"{voice_prompt} {vibe_hint}"
    logger.info("Using voice prompt: %s", voice_prompt)

    lang = (language or settings.LANGUAGE or "ne").lower()
    if lang == "en":
        language_code = "en-US"
        voice_name = "Puck"
        tts_text = text
    elif lang == "hi":
        language_code = "hi-IN"
        voice_name = "Kore"
        tts_text = text
    else:
        language_code = "ne-NP"
        voice_name = "Charon"
        tts_text = expand_nepali_abbreviations(text)

    synthesis_input = texttospeech.SynthesisInput(text=tts_text, prompt=voice_prompt)

    voice = texttospeech.VoiceSelectionParams(
        language_code=language_code,
        name=voice_name,
        model_name=settings.AUDIO_MODEL,
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3,
    )

    response = _synthesize_speech(synthesis_input, voice, audio_config)

    with open(output_path, "wb") as out:
        out.write(response.audio_content)
        logger.info("Audio content written to %s", output_path)

    return output_path


DIALOGUE_VOICES: dict[str, str] = {
    "energetic_male": "Puck",
    "calm_male": "Charon",
    "deep_male": "Fenrir",
    "crisp_male": "Orus",
    "expressive_female": "Zephyr",
    "warm_female": "Aoede",
    "bright_female": "Kore",
    "soft_female": "Leda",
}

_FALLBACK_MALE_VOICES = ("Puck", "Charon", "Fenrir", "Orus")
_FALLBACK_FEMALE_VOICES = ("Zephyr", "Aoede", "Kore", "Leda")


def _assign_speaker_voices(speakers: list) -> dict[str, str]:
    """Assign distinct Gemini TTS voice names to every speaker in a dialogue."""
    assigned: dict[str, str] = {}
    used: set[str] = set()
    for spk in speakers:
        sid = spk.id if hasattr(spk, "id") else spk["id"]
        archetype = spk.voice_archetype if hasattr(spk, "voice_archetype") else spk.get("voice_archetype", "")
        gender = (spk.gender if hasattr(spk, "gender") else spk.get("gender", "male")).lower()
        preferred = DIALOGUE_VOICES.get(archetype)
        pool = _FALLBACK_FEMALE_VOICES if gender.startswith("f") else _FALLBACK_MALE_VOICES
        voice = preferred if (preferred and preferred not in used) else next((v for v in pool if v not in used), pool[0])
        used.add(voice)
        assigned[sid] = voice
    return assigned


def _language_code(language: str | None) -> str:
    lang = (language or settings.LANGUAGE or "ne").lower()
    if lang == "en":
        return "en-US"
    if lang == "hi":
        return "hi-IN"
    return "ne-NP"


def decode_audio_pcm(audio_path: str, fps: int = 44100, channels: int = 2) -> np.ndarray:
    """Decode any audio file to float64 PCM via ffmpeg (avoids MoviePy sub-1s MP3 chunk bugs)."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(audio_path),
            "-f",
            "f32le",
            "-ac",
            str(channels),
            "-ar",
            str(fps),
            "pipe:1",
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if res.returncode == 0 and res.stdout:
            samples = np.frombuffer(res.stdout, dtype=np.float32).astype(np.float64)
            if channels > 1:
                usable = (len(samples) // channels) * channels
                return samples[:usable].reshape(-1, channels)
            return samples

    clip = AudioFileClip(str(audio_path))
    try:
        safe_end = max(0.01, float(clip.duration or 0.1) - 0.01)
        sub = clip.subclipped(0, safe_end) if clip.duration and clip.duration > 0.05 else clip
        arr = sub.to_soundarray(fps=fps).astype(np.float64)
        return arr if channels > 1 else (np.mean(arr, axis=1) if arr.ndim == 2 else arr)
    finally:
        clip.close()


def _trim_silence(arr: np.ndarray, fps: int, threshold: float = 0.008) -> np.ndarray:
    """Trim leading/trailing digital silence while keeping subtle breathable edges and fade."""
    if arr.ndim == 1:
        arr = np.stack([arr, arr], axis=1)
    elif arr.shape[1] == 1:
        arr = np.repeat(arr, 2, axis=1)
    elif arr.shape[1] > 2:
        arr = arr[:, :2]

    mono = np.max(np.abs(arr), axis=1)
    active = np.where(mono > threshold)[0]
    if len(active) == 0:
        return arr

    pad_head = int(0.03 * fps)
    pad_tail = int(0.04 * fps)
    start_idx = max(0, int(active[0]) - pad_head)
    end_idx = min(len(arr), int(active[-1]) + pad_tail)
    trimmed = arr[start_idx:end_idx].copy()

    fade = min(len(trimmed) // 4, max(1, int(0.01 * fps)))
    if fade > 1:
        trimmed[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        trimmed[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    return trimmed


def _compress_internal_silences(
    arr: np.ndarray, fps: int, max_pause_sec: float = 0.32, target_pause_sec: float = 0.24, threshold: float = 0.012
) -> np.ndarray:
    """Shorten overly long mid-turn TTS pauses so dialogue stays brisk without choppy cuts."""
    if len(arr) < int(fps * 0.5):
        return arr

    # Envelope over 40ms frames for clean pause detection without clipping consonants.
    win = max(1, int(0.04 * fps))
    mono = np.max(np.abs(arr), axis=1)
    n_frames = len(mono) // win
    if n_frames < 3:
        return arr

    frame_peaks = mono[: n_frames * win].reshape(n_frames, win).max(axis=1)
    is_silent = frame_peaks < threshold
    max_pause_frames = max(1, int(round(max_pause_sec / 0.04)))
    keep_half = max(1, int(round((target_pause_sec * 0.5) / 0.04)))

    pieces: list[np.ndarray] = []
    idx = 0
    while idx < n_frames:
        if not is_silent[idx]:
            end = idx + 1
            while end < n_frames and not is_silent[end]:
                end += 1
            pieces.append(arr[idx * win : end * win])
            idx = end
        else:
            end = idx + 1
            while end < n_frames and is_silent[end]:
                end += 1
            run_len = end - idx
            if run_len > max_pause_frames and idx > 0 and end < n_frames:
                head_slice = arr[idx * win : (idx + keep_half) * win]
                tail_slice = arr[(end - keep_half) * win : end * win]
                pieces.append(np.concatenate([head_slice, tail_slice], axis=0))
            else:
                pieces.append(arr[idx * win : end * win])
            idx = end

    rem = len(arr) - n_frames * win
    if rem > 0:
        pieces.append(arr[n_frames * win :])
    return np.concatenate(pieces, axis=0) if pieces else arr


def _normalize_turn_loudness(arr: np.ndarray, target_rms: float = 0.16) -> np.ndarray:
    """Match spoken volume evenly across speakers while guarding peaks."""
    mono = np.mean(arr, axis=1) if arr.ndim == 2 else arr
    active = np.abs(mono) > 0.015
    rms = float(np.sqrt(np.mean(mono[active] ** 2))) if np.any(active) else float(np.sqrt(np.mean(mono ** 2)))
    if rms <= 1e-5:
        return arr
    gain = min(2.8, max(0.4, target_rms / rms))
    scaled = arr * gain
    peak = float(np.max(np.abs(scaled)))
    if peak > 0.92:
        scaled *= 0.92 / peak
    return scaled


def _chunk_turn_words(text: str, words_per_chunk: int = 3) -> list[str]:
    words = text.strip().split()
    if not words:
        return []
    if len(words) <= words_per_chunk:
        return [" ".join(words)]
    chunks: list[str] = []
    i = 0
    while i < len(words):
        rem = len(words) - i
        if rem == 4 and words_per_chunk >= 3:
            chunks.append(" ".join(words[i : i + 2]))
            chunks.append(" ".join(words[i + 2 : i + 4]))
            break
        step = min(words_per_chunk, rem)
        chunks.append(" ".join(words[i : i + step]))
        i += step
    return chunks


def build_dialogue_subtitles(
    turn_timings: list[dict],
    words_per_chunk: int = 3,
    language: str | None = None,
) -> list[tuple[tuple[float, float], str, str]]:
    """Build 100%-covered speaker-colored subtitles aligned via acoustic speech-energy CDF."""
    lang = (language or settings.LANGUAGE or "ne").lower()
    subtitles: list[tuple[tuple[float, float], str, str]] = []

    for turn in turn_timings:
        raw_text = str(turn.get("text") or "").strip()
        clean_text = nepali_punctuation(raw_text) if lang in ("ne", "hi") else raw_text
        chunks = _chunk_turn_words(clean_text, words_per_chunk=words_per_chunk)
        if not chunks:
            continue

        start = float(turn.get("start", 0.0))
        end = float(turn.get("end", start + max(0.4, float(turn.get("duration", 0.8)))))
        dur = max(0.15, end - start)
        color = str(turn.get("caption_color") or "#FFFFFF")
        weights = [max(2, len(c.replace(" ", ""))) for c in chunks]
        total_w = float(sum(weights))

        # Map word-chunk boundaries through cumulative active vocal energy so pauses never skew words.
        cdf = None
        audio_path = turn.get("audio_path")
        if audio_path and os.path.exists(audio_path):
            try:
                mono = decode_audio_pcm(audio_path, fps=16000, channels=1)
                win = 160  # 10ms energy bins
                n_bins = len(mono) // win
                if n_bins >= 3:
                    rms_bins = np.sqrt(np.mean(mono[: n_bins * win].reshape(n_bins, win) ** 2, axis=1))
                    vocal_energy = np.where(rms_bins > 0.015, rms_bins ** 0.75, 0.0)
                    total_e = float(np.sum(vocal_energy))
                    if total_e > 1e-6:
                        cdf = np.cumsum(vocal_energy) / total_e
            except Exception:  # noqa: BLE001 - fall back cleanly for fake test audio stubs
                cdf = None

        cum_w = 0.0
        for chunk, w in zip(chunks, weights):
            frac_s = cum_w / total_w
            frac_e = (cum_w + w) / total_w
            cum_w += w

            if cdf is not None:
                n_bins = len(cdf)
                target_s = min(0.999, frac_s + 1e-4) if cum_w > w else 0.0
                target_e = max(target_s, frac_e - 1e-4)
                bin_s = int(np.searchsorted(cdf, target_s, side="left"))
                bin_e = int(np.searchsorted(cdf, target_e, side="left"))
                c_start = start + (min(bin_s, n_bins - 1) / float(n_bins)) * dur
                c_end = start + (max(min(bin_e + 1, n_bins), bin_s + 1) / float(n_bins)) * dur
            else:
                c_start = start + frac_s * dur
                c_end = start + frac_e * dur

            c_start = max(start, min(c_start, end - 0.08))
            c_end = min(end, max(c_start + 0.08, c_end))
            subtitles.append(((round(c_start, 2), round(c_end, 2)), chunk, color))

    return subtitles


def synthesize_turn_audio(
    text: str,
    output_path: str,
    voice_name: str,
    language: str | None = None,
    delivery_prompt: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    """Generate a single speaker turn MP3 with explicit voice and emotion cue."""
    provider = (settings.TTS_PROVIDER or "awaj").strip().lower()
    if provider == "awaj":
        resolved_voice_id = voice_name if _UUID_RE.match((voice_name or "").strip()) else None
        return _generate_awaj_audio(
            text,
            output_path,
            language=language,
            voice_id=resolved_voice_id,
            gap_seconds=0.12,
        )

    settings.require("AUDIO_MODEL")
    lang = (language or settings.LANGUAGE or "ne").lower()
    tts_text = expand_nepali_abbreviations(text) if lang in ("ne", "hi") else text

    prompt_parts = [
        (delivery_prompt or "Fast, natural conversational delivery.").strip()[:120]
    ]
    vibe_hint = _safe_vocal_vibe_hint(additional_prompt)
    if vibe_hint:
        prompt_parts.append(vibe_hint)
    voice_prompt = " ".join(prompt_parts)

    synthesis_input = texttospeech.SynthesisInput(text=tts_text, prompt=voice_prompt)
    voice = texttospeech.VoiceSelectionParams(
        language_code=_language_code(lang),
        name=voice_name,
        model_name=settings.AUDIO_MODEL,
    )
    audio_config = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.MP3)
    response = _synthesize_speech(synthesis_input, voice, audio_config)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as out:
        out.write(response.audio_content)
    return output_path


def generate_dialogue_audio(
    turns: list,
    speakers: list,
    audio_dir: str | Path,
    output_path: str | Path,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> tuple[str, list[dict]]:
    """Synthesize each conversational turn with distinct speaker voices and stitch into one track."""
    lang = (language or settings.LANGUAGE or "ne").lower()
    audio_dir_path = Path(audio_dir)
    audio_dir_path.mkdir(parents=True, exist_ok=True)
    out_path = str(output_path)

    voice_map = _assign_speaker_voices(speakers)
    speaker_meta = {
        (s.id if hasattr(s, "id") else s["id"]): {
            "name": s.name if hasattr(s, "name") else s.get("name", "Speaker"),
            "color": s.caption_color if hasattr(s, "caption_color") else s.get("caption_color", "#FFFFFF"),
        }
        for s in speakers
    }

    fps = 44100
    max_workers = max(1, min(len(turns), settings.MAX_PARALLEL_SCENES))

    turn_specs: list[dict] = []
    for idx, turn in enumerate(turns):
        tid = turn.speaker_id if hasattr(turn, "speaker_id") else turn["speaker_id"]
        text = turn.text if hasattr(turn, "text") else turn["text"]
        delivery = turn.delivery if hasattr(turn, "delivery") else turn.get("delivery", "")
        interrupt = bool(turn.interrupt if hasattr(turn, "interrupt") else turn.get("interrupt", False))
        turn_path = str(audio_dir_path / f"turn_{idx:02d}.mp3")
        turn_specs.append({
            "index": idx,
            "speaker_id": tid,
            "text": text,
            "delivery": delivery,
            "interrupt": interrupt,
            "voice_name": voice_map.get(tid, "Puck"),
            "word_count": max(1, len(str(text).split())),
            "turn_path": turn_path,
            "already_existed": os.path.exists(turn_path),
        })

    # Phase 1: Parallel gRPC TTS only (never fork ffmpeg subprocesses concurrently with gRPC threads on macOS).
    missing_specs = [spec for spec in turn_specs if not spec["already_existed"]]
    if missing_specs:
        def _initial_tts(spec: dict) -> None:
            synthesize_turn_audio(
                text=spec["text"],
                output_path=spec["turn_path"],
                voice_name=spec["voice_name"],
                language=lang,
                delivery_prompt=spec["delivery"],
                additional_prompt=additional_prompt,
            )

        worker_cap = (
            int(settings.AWAJ_TTS_MAX_WORKERS or 2)
            if (settings.TTS_PROVIDER or "awaj").strip().lower() == "awaj"
            else settings.MAX_PARALLEL_SCENES
        )
        with ThreadPoolExecutor(max_workers=max(1, min(len(missing_specs), worker_cap))) as executor:
            list(executor.map(_initial_tts, missing_specs))

    # Phase 2: Sequential decode, clean, duration-guardrail retries, and save.
    segments: list[tuple[dict, np.ndarray, float]] = []
    for spec in turn_specs:
        idx = spec["index"]
        tid = spec["speaker_id"]
        text = spec["text"]
        voice_name = spec["voice_name"]
        word_count = spec["word_count"]
        expected_max = max(4.2, word_count * 0.65 + 1.2)
        turn_path = spec["turn_path"]

        best_arr = None
        best_dur = 999.0
        max_attempts = 1 if spec["already_existed"] else 3

        for attempt in range(max_attempts):
            if attempt > 0:
                synth_text = text
                # Exclamation/mid-line question marks occasionally cause Gemini TTS to stretch or repeat lines.
                if "!" in synth_text:
                    parts = [p.strip() for p in re.split(r"!+", synth_text) if p.strip()]
                    synth_text = ", ".join(parts) + ("।" if lang in ("ne", "hi") else ".")
                if attempt >= 2 and "?" in synth_text:
                    q_parts = [p.strip() for p in re.split(r"\?+", synth_text) if p.strip()]
                    if len(q_parts) > 1:
                        ending = "?" if synth_text.rstrip().endswith("?") else ("।" if lang in ("ne", "hi") else ".")
                        synth_text = ", ".join(q_parts) + ending
                synthesize_turn_audio(
                    text=synth_text,
                    output_path=turn_path,
                    voice_name=voice_name,
                    language=lang,
                    delivery_prompt="Fast, crisp, energetic delivery in one single continuous take. Never pause or repeat.",
                    additional_prompt=None,
                )

            raw_arr = decode_audio_pcm(turn_path, fps=fps, channels=2)
            cleaned = _trim_silence(raw_arr, fps)
            cleaned = _compress_internal_silences(cleaned, fps)
            cleaned = _normalize_turn_loudness(cleaned)
            dur = len(cleaned) / float(fps)

            if dur >= 0.25 and (best_arr is None or dur < best_dur):
                best_arr = cleaned
                best_dur = dur

            if 0.25 <= dur <= expected_max:
                break
            if attempt < max_attempts - 1:
                logger.warning(
                    "Turn %d duration %.2fs out of bounds (expected <= %.2fs for %d words); retrying brisk TTS (%d/%d)",
                    idx, dur, expected_max, word_count, attempt + 1, max_attempts,
                )

        if best_arr is None:
            raw_arr = decode_audio_pcm(turn_path, fps=fps, channels=2)
            best_arr = _normalize_turn_loudness(_trim_silence(raw_arr, fps))
            best_dur = len(best_arr) / float(fps)

        # Persist the cleaned/pause-compressed clip back so 30fps lip-sync matches millisecond-for-millisecond.
        cleaned_clip = AudioArrayClip(np.ascontiguousarray(best_arr, dtype=np.float64), fps=fps)
        try:
            cleaned_clip.write_audiofile(turn_path, codec="libmp3lame", logger=None)
        finally:
            cleaned_clip.close()

        meta = speaker_meta.get(tid, {"name": tid, "color": "#FFFFFF"})
        segments.append((
            {
                "index": idx,
                "speaker_id": tid,
                "speaker_name": meta["name"],
                "caption_color": meta["color"],
                "text": text,
                "voice": voice_name,
                "interrupt": spec["interrupt"],
                "audio_path": turn_path,
            },
            best_arr,
            best_dur,
        ))

    if not segments:
        raise ValueError("Dialogue has no spoken turns to synthesize")

    # Compute conversational start/end offsets (micro-overlap on interruptions, snappy 110ms gap otherwise).
    turn_timings: list[dict] = []
    placed: list[tuple[int, np.ndarray]] = []
    cursor_sec = 0.0
    prev_dur = 0.0
    for idx, (info, arr, dur) in enumerate(segments):
        if idx > 0:
            if info["interrupt"] and prev_dur > 0.55:
                cursor_sec = max(0.0, cursor_sec - 0.045)
            else:
                cursor_sec += 0.11
        start_sample = int(round(cursor_sec * fps))
        placed.append((start_sample, arr))
        turn_timings.append({
            **info,
            "start": round(cursor_sec, 3),
            "end": round(cursor_sec + dur, 3),
            "duration": round(dur, 3),
        })
        cursor_sec += dur
        prev_dur = dur

    total_samples = max(start + len(arr) for start, arr in placed) + int(0.15 * fps)
    mixed = np.zeros((total_samples, 2), dtype=np.float64)
    for start, arr in placed:
        end = start + len(arr)
        mixed[start:end] += arr
    mixed = np.ascontiguousarray(np.clip(mixed, -1.0, 1.0), dtype=np.float64)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    combined = AudioArrayClip(mixed, fps=fps)
    try:
        combined.write_audiofile(out_path, codec="libmp3lame", logger=None)
    finally:
        combined.close()

    logger.info("Stitched %d dialogue turn(s) into %s (%.2fs)", len(turn_timings), out_path, total_samples / fps)
    return out_path, turn_timings
