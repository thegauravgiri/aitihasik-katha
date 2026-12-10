import os
import random
import shutil
import subprocess
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
from google.api_core.exceptions import GoogleAPICallError
from google.cloud import texttospeech
from moviepy import AudioArrayClip, AudioFileClip
from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.nepali import expand_nepali_abbreviations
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


def generate_audio(
    text: str,
    output_path: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    """Generate an MP3 audio file from plain text narration in the selected language."""
    settings.require("AUDIO_MODEL")
    voice_prompt = random.choice(VOICE_PROMPTS)
    if additional_prompt and additional_prompt.strip():
        voice_prompt = (
            f"{voice_prompt} Adapt vocal delivery and energy to match this creative direction: "
            f"{additional_prompt.strip()[:250]}"
        )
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


def synthesize_turn_audio(
    text: str,
    output_path: str,
    voice_name: str,
    language: str | None = None,
    delivery_prompt: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    """Generate a single speaker turn MP3 with explicit voice and emotion cue."""
    settings.require("AUDIO_MODEL")
    lang = (language or settings.LANGUAGE or "ne").lower()
    tts_text = expand_nepali_abbreviations(text) if lang in ("ne", "hi") else text

    prompt_parts = [
        (delivery_prompt or "Natural, engaging conversational delivery with clear emphasis.").strip()
    ]
    if additional_prompt and additional_prompt.strip():
        prompt_parts.append(f"Overall vibe: {additional_prompt.strip()[:180]}")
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
    segments: list[tuple[dict, np.ndarray, float]] = []
    for idx, turn in enumerate(turns):
        tid = turn.speaker_id if hasattr(turn, "speaker_id") else turn["speaker_id"]
        text = turn.text if hasattr(turn, "text") else turn["text"]
        delivery = turn.delivery if hasattr(turn, "delivery") else turn.get("delivery", "")
        interrupt = bool(turn.interrupt if hasattr(turn, "interrupt") else turn.get("interrupt", False))
        voice_name = voice_map.get(tid, "Puck")

        turn_path = str(audio_dir_path / f"turn_{idx:02d}.mp3")
        if not os.path.exists(turn_path):
            synthesize_turn_audio(
                text=text,
                output_path=turn_path,
                voice_name=voice_name,
                language=lang,
                delivery_prompt=delivery,
                additional_prompt=additional_prompt,
            )

        raw_arr = decode_audio_pcm(turn_path, fps=fps, channels=2)
        trimmed = _trim_silence(raw_arr, fps)
        meta = speaker_meta.get(tid, {"name": tid, "color": "#FFFFFF"})
        segments.append((
            {
                "index": idx,
                "speaker_id": tid,
                "speaker_name": meta["name"],
                "caption_color": meta["color"],
                "text": text,
                "voice": voice_name,
                "interrupt": interrupt,
                "audio_path": turn_path,
            },
            trimmed,
            len(trimmed) / float(fps),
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
