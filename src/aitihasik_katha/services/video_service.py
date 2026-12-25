import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Iterable

import numpy as np
from moviepy import (
    AudioArrayClip,
    AudioFileClip,
    ColorClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ImageClip,
    TextClip,
    VideoFileClip,
    concatenate_videoclips,
    afx,
    vfx,
)
from moviepy.video.tools.subtitles import file_to_subtitles
from scipy import ndimage, signal

from ..core.logging import get_logger
from ..core.settings import settings
from ..utils.nepali import nepali_punctuation
from .title_card import plain_layer, title_layer


logger = get_logger(__name__)


def format_text(text: str) -> str:
    text = nepali_punctuation(text).strip().replace("\n", " ")
    words = text.split()
    formatted_text = ""
    while len(words) > 5:
        first_part = " ".join(words[:5])
        formatted_text += f" {first_part} \n"
        words = words[5:]
    formatted_text += f" {' '.join(words)} "
    return formatted_text


REEL_SIZE = (720, 1280)


def _cover(clip, size: tuple[int, int]):
    """Scale to fill `size` and center-crop the overflow, preserving aspect ratio."""
    target_w, target_h = size
    scale = max(target_w / clip.w, target_h / clip.h)
    resized = clip.resized(scale)
    return resized.cropped(
        x_center=resized.w / 2, y_center=resized.h / 2, width=target_w, height=target_h
    )


def _vignette(size: tuple[int, int]) -> np.ndarray:
    w, h = size
    y, x = np.ogrid[:h, :w]
    distance = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
    return (1 - 0.34 * np.clip(distance - 0.45, 0, 1) ** 1.6)[..., None].astype(np.float32)


def _with_film_look(clip):
    """Fine grain, a soft vignette and a little contrast, so every shot looks like part of one film."""
    if not settings.FILM_LOOK:
        return clip
    vignette = _vignette(tuple(clip.size))
    rng = np.random.default_rng(7)

    def _look(frame):
        graded = (frame.astype(np.float32) - 128) * 1.07 + 128
        graded = graded * vignette + rng.normal(0, 3.2, frame.shape[:2] + (1,))
        return np.clip(graded, 0, 255).astype(np.uint8)

    return clip.image_transform(_look)


MOTIONS = ("zoom_in", "pan_right", "zoom_out", "pan_left")


def animate_still(
    image_path: str,
    duration: float,
    output_path: str,
    zoom_in: bool = True,
    size: tuple[int, int] = REEL_SIZE,
    motion: str | None = None,
) -> str:
    """A `duration`-second silent clip of a still image with a slow, eased camera move.

    `motion` is one of MOTIONS; without it `zoom_in` picks between a slow zoom in and out. A wide
    photo (landscape) is always shown by panning across it, so its subject is not cropped away.
    """
    motion = motion or ("zoom_in" if zoom_in else "zoom_out")
    target_w, target_h = size
    source = ImageClip(image_path)
    wide = source.w / source.h > 0.8

    def _eased(t: float) -> float:
        progress = min(1.0, max(0.0, t / duration))
        return progress * progress * (3 - 2 * progress)

    if wide:
        scale = max(target_w / source.w, target_h * 1.1 / source.h)
        scaled = source.resized(scale).with_duration(duration)
        travel_x, travel_y = scaled.w - target_w, scaled.h - target_h
        rightwards = motion in ("pan_right", "zoom_in")
        moving = scaled.with_position(
            lambda t: (-travel_x * (_eased(t) if rightwards else 1 - _eased(t)), -travel_y * (0.5 + 0.15 * (_eased(t) - 0.5)))
        )
    else:
        still = _cover(source.with_duration(duration), size)
        zoom = 0.15
        zooming_in = motion != "zoom_out"

        def _scale(t: float) -> float:
            return 1 + zoom * _eased(t) if zooming_in else 1 + zoom * (1 - _eased(t))

        moving = still.with_effects([vfx.Resize(_scale)]).with_position(("center", "center"))
    clip = _with_film_look(CompositeVideoClip([moving], size=size).with_duration(duration))
    try:
        clip.write_videofile(output_path, codec="libx264", fps=24, audio=False, logger=None)
    finally:
        clip.close()
        source.close()
    return output_path


def real_video_clip(
    input_path: str, duration: float, output_path: str, size: tuple[int, int] = REEL_SIZE
) -> str:
    """A `duration`-second silent vertical clip of real footage. Wide footage is shown whole over a
    darkened, blurred copy of itself instead of being cropped to its middle."""
    clip = VideoFileClip(input_path, audio=False)
    try:
        if clip.duration >= duration:
            fitted = clip.subclipped(0, duration)
        else:
            fitted = clip.with_effects([vfx.MultiplySpeed(final_duration=duration)])
        if fitted.w / fitted.h > 0.8:
            background = _cover(fitted, size).resized((size[0] // 16, size[1] // 16)).resized(size)
            background = background.with_effects([vfx.MultiplyColor(0.5)])
            foreground = fitted.resized(width=size[0]).with_position(("center", "center"))
            composed = CompositeVideoClip([background, foreground], size=size).with_duration(duration)
        else:
            composed = _cover(fitted, size) if tuple(fitted.size) != tuple(size) else fitted
        _with_film_look(composed).write_videofile(output_path, codec="libx264", fps=24, audio=False, logger=None)
    finally:
        clip.close()
    return output_path


def fit_clip_to_duration(
    input_path: str, duration: float, output_path: str, size: tuple[int, int] = REEL_SIZE
) -> str:
    """Make a generated clip exactly `duration` seconds long, silent, and `size` pixels.

    Longer clips are cut; shorter ones are slowed down rather than looped or frozen.
    The model's own soundtrack is dropped since the narration replaces it.
    """
    clip = VideoFileClip(input_path, audio=False)
    try:
        if clip.duration >= duration:
            fitted = clip.subclipped(0, duration)
        else:
            fitted = clip.with_effects([vfx.MultiplySpeed(final_duration=duration)])
        if tuple(fitted.size) != tuple(size):
            fitted = _cover(fitted, size)
        _with_film_look(fitted).write_videofile(output_path, codec="libx264", fps=24, audio=False, logger=None)
    finally:
        clip.close()
    return output_path


def _build_reels_caption_clip(
    text: str,
    start_time: float,
    end_time: float,
    video_w: int,
    video_h: int,
    color: str = "#ffffff",
):
    duration = max(0.1, float(end_time) - float(start_time))
    caption_text = format_text(nepali_punctuation(text)).upper()
    caption_font = str(Path("data/fonts/NotoSerifDevanagari-ExtraBold.ttf"))

    font_size = max(42, int(video_w * 0.064))
    max_text_width = int(video_w * 0.88)
    caption_box_h = int(video_h * 0.20)

    text_kwargs = dict(
        text=caption_text,
        method="caption",
        size=(max_text_width, caption_box_h),
        font=caption_font,
        margin=(16, 16),
        font_size=font_size,
        text_align="center",
        horizontal_align="center",
        vertical_align="center",
        transparent=True,
        interline=6,
        duration=duration,
    )

    # Clean high-contrast documentary typography: crisp dark drop shadow + bold speaker-colored text with sharp dark outline
    shadow = TextClip(**text_kwargs, color="black", stroke_color="black", stroke_width=6).with_opacity(0.40).with_position((3, 3))
    main = TextClip(**text_kwargs, color=color or "#ffffff", stroke_color="#0b1020", stroke_width=4)

    def _bump_scale(t: float) -> float:
        pop_duration = 0.12
        if t >= pop_duration:
            return 1.0
        p = t / pop_duration
        return 0.95 + 0.05 * p

    pad = max(20, int(font_size * 0.8))
    layer_w = max(shadow.w, main.w)
    layer_h = max(shadow.h, main.h)
    canvas_size = (layer_w + 2 * pad, layer_h + 2 * pad)

    animated_caption = CompositeVideoClip(
        [
            shadow.with_position(("center", "center")),
            main.with_position(("center", "center")),
        ],
        size=canvas_size,
        bg_color=None,
    ).with_effects([vfx.Resize(_bump_scale)])

    # Position in the lower safe zone over chest/table (never covering faces/mouths or Instagram's bottom UI)
    target_center_y = int(video_h * 0.75)
    caption_y = max(0, target_center_y - (animated_caption.h // 2))

    full_frame_caption = CompositeVideoClip(
        [animated_caption.with_position(("center", caption_y))],
        size=(video_w, video_h),
        bg_color=None,
    )
    return full_frame_caption.with_start(start_time).with_end(end_time)


HOOK_TITLE_SECONDS = 2.4
FOLLOW_TAG_SECONDS = 2.6


def _build_branding_clips(duration: float, video_w: int, video_h: int) -> list:
    """A small channel handle in the corner from the 3rd second on, and a "follow" line over the
    closing seconds. Both sit clear of Instagram's buttons and caption."""
    clips = []
    if settings.CHANNEL_HANDLE and duration > 5:
        handle = plain_layer(settings.CHANNEL_HANDLE, int(video_w * 0.5), int(video_w * 0.042), stroke=2)
        clips.append(
            ImageClip(np.array(handle)).with_opacity(0.8).with_start(HOOK_TITLE_SECONDS + 0.4)
            .with_end(duration).with_position((int(video_w * 0.04), int(video_h * 0.115)))
        )
    if settings.FOLLOW_TAG and duration > FOLLOW_TAG_SECONDS + 4:
        tag = plain_layer(settings.FOLLOW_TAG, int(video_w * 0.8), int(video_w * 0.05), fill="#F2B632", stroke=3)
        clips.append(
            ImageClip(np.array(tag)).with_start(duration - FOLLOW_TAG_SECONDS).with_end(duration)
            .with_position(("center", int(video_h * 0.8))).with_effects([vfx.CrossFadeIn(0.3)])
        )
    return clips


def _build_hook_title_clip(title: str, highlight: str | None, video_w: int, video_h: int):
    """The cover title shown over the opening seconds, for viewers watching without sound."""
    layer = title_layer(title, highlight, max_width=int(video_w * 0.86), max_font_size=int(video_w * 0.13))
    clip = ImageClip(np.array(layer)).with_duration(HOOK_TITLE_SECONDS)
    clip = clip.with_position(("center", int(video_h * 0.2) - layer.height // 2))
    return clip.with_effects([vfx.CrossFadeOut(0.35)])


def build_transition_overlays(
    clips: list, style: str | None = None, duration: float | None = None
) -> list:
    """Build seamless optical transition overlays between clips with zero audio drift.

    - 'dissolve': optical cross-dissolve overlay where the outgoing scene smoothly blends into
      the incoming scene without black dips, preserving exact audio and subtitle synchronization.
    - 'film_flash': archival 16mm warm shutter light leak flash across scene cuts.
    - 'none': straight cuts without transition overlays.
    """
    style = settings.TRANSITION_STYLE if style is None else style
    duration = settings.TRANSITION_DURATION if duration is None else duration

    if style in ("none", "", None) or duration <= 0 or len(clips) <= 1:
        return []

    overlays = []
    cut_time = 0.0
    for i in range(len(clips) - 1):
        c = clips[i]
        c_dur = getattr(c, "duration", 0.0) or 0.0
        cut_time += c_dur
        eff_dur = min(duration, c_dur / 2.0 if c_dur > 0 else duration)

        if style == "dissolve":
            try:
                frame_t = max(0.0, c_dur - 0.04)
                last_frame = c.get_frame(frame_t)
                overlay = (
                    ImageClip(last_frame)
                    .with_duration(eff_dur)
                    .with_start(cut_time)
                    .with_effects([vfx.CrossFadeOut(eff_dur)])
                )
                overlays.append(overlay)
            except Exception as exc:
                logger.warning("Could not build dissolve overlay at cut %d: %s", i, exc)
        elif style == "film_flash":
            try:
                half = eff_dur / 2.0
                start_t = max(0.0, cut_time - half)
                flash_w, flash_h = getattr(c, "w", 720), getattr(c, "h", 1280)
                flash = (
                    ColorClip(size=(flash_w, flash_h), color=(255, 240, 220), duration=eff_dur)
                    .with_start(start_t)
                    .with_opacity(0.85)
                    .with_effects([vfx.CrossFadeIn(half), vfx.CrossFadeOut(half)])
                )
                overlays.append(flash)
            except Exception as exc:
                logger.warning("Could not build film flash overlay at cut %d: %s", i, exc)

    return overlays


def apply_cinematic_transitions(
    clips: list, style: str | None = None, duration: float | None = None
) -> list:
    """Apply transitions between consecutive scene clips.

    For 'dip_to_black', applies soft fade-out and fade-in directly to clip ends.
    For optical overlays like 'dissolve' and 'film_flash', clips are kept intact so that
    `build_transition_overlays` can generate zero-drift non-black transitions during merge.
    """
    style = settings.TRANSITION_STYLE if style is None else style
    duration = settings.TRANSITION_DURATION if duration is None else duration

    if style in ("none", "", None) or duration <= 0 or len(clips) <= 1:
        return clips

    if style == "dip_to_black":
        result = []
        n = len(clips)
        for i, clip in enumerate(clips):
            effects = []
            clip_dur = getattr(clip, "duration", None)
            eff_dur = min(duration, clip_dur / 2.5) if clip_dur else duration
            if i > 0:
                effects.append(vfx.FadeIn(eff_dur))
            if i < n - 1:
                effects.append(vfx.FadeOut(eff_dur))
            result.append(clip.with_effects(effects) if effects else clip)
        return result

    return clips


def _crossfade_loop(arr: np.ndarray, total_samples: int, fade_samples: int) -> np.ndarray:
    """Repeat `arr` cleanly with smooth boundary crossfades to reach `total_samples`."""
    if total_samples <= 0:
        return np.zeros((0, 2), dtype=np.float64)
    if len(arr) >= total_samples:
        return arr[:total_samples].copy()

    n = len(arr)
    fade = min(fade_samples, n // 4)
    if fade < 8:
        reps = int(math.ceil(total_samples / n))
        return np.tile(arr, (reps, 1))[:total_samples]

    step = n - fade
    reps = int(math.ceil((total_samples - fade) / step))
    out = np.zeros((reps * step + fade, arr.shape[1]), dtype=np.float64)
    fade_out = np.linspace(1.0, 0.0, fade)[:, None]
    fade_in = 1.0 - fade_out

    for idx in range(reps):
        start = idx * step
        chunk = arr.copy()
        if idx > 0:
            chunk[:fade] *= fade_in
        if idx < reps - 1:
            chunk[-fade:] *= fade_out
        out[start:start + n] += chunk
    return out[:total_samples]


def _apply_voice_pocket_eq(arr: np.ndarray, fps: int) -> np.ndarray:
    """Trim sub-45 Hz rumble and gently carve a ~2.4 kHz presence pocket so voice stays crisp."""
    if len(arr) < 64:
        return arr
    nyquist = fps / 2.0
    hp_sos = signal.butter(2, min(45.0 / nyquist, 0.9), btype="highpass", output="sos")
    filtered = signal.sosfilt(hp_sos, arr, axis=0)

    # RBJ peaking EQ biquad: -5.0 dB at 2400 Hz, Q = 1.0
    f0, db_gain, q = 2400.0, -5.0, 1.0
    if f0 < nyquist * 0.95:
        a_amp = 10 ** (db_gain / 40.0)
        w0 = 2.0 * math.pi * f0 / fps
        alpha = math.sin(w0) / (2.0 * q)
        b0 = 1.0 + alpha * a_amp
        b1 = -2.0 * math.cos(w0)
        b2 = 1.0 - alpha * a_amp
        a0 = 1.0 + alpha / a_amp
        a1 = -2.0 * math.cos(w0)
        a2 = 1.0 - alpha / a_amp
        sos_peak = np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)
        filtered = signal.sosfilt(sos_peak, filtered, axis=0)
    return filtered


def _compute_ducking_envelope(voice_arr: np.ndarray, fps: int) -> tuple[np.ndarray, float]:
    """Return a smoothed per-sample ducking gain curve and active voice RMS level."""
    mono = np.mean(voice_arr, axis=1) if voice_arr.ndim == 2 else voice_arr
    active = np.abs(mono) > 0.01
    voice_rms = float(np.sqrt(np.mean(mono[active] ** 2))) if np.any(active) else float(np.sqrt(np.mean(mono ** 2)))
    if voice_rms <= 1e-6:
        return np.ones(len(mono), dtype=np.float64), 0.0

    rms_win = max(1, int(0.15 * fps))
    short_rms = np.sqrt(np.maximum(0.0, ndimage.uniform_filter1d(mono ** 2, size=rms_win, mode="nearest")))
    speaking = (short_rms > voice_rms * 0.25).astype(np.float64)
    raw_gain = 1.30 - 0.55 * speaking  # 0.75 under active speech, 1.30 during pauses
    smooth_win = max(1, int(0.18 * fps))
    return ndimage.uniform_filter1d(raw_gain, size=smooth_win, mode="nearest"), voice_rms


def _mix_background_music(
    bgm_path: str, duration: float, voice_clip=None, fps: int = 44100
) -> AudioArrayClip:
    """Prepare BGM with seamless looping, voice-pocket EQ, RMS normalization, and sidechain ducking."""
    src = AudioFileClip(bgm_path)
    try:
        raw_bgm = src.to_soundarray(fps=fps).astype(np.float64)
    finally:
        src.close()

    if raw_bgm.ndim == 1:
        raw_bgm = np.stack([raw_bgm, raw_bgm], axis=1)
    elif raw_bgm.shape[1] == 1:
        raw_bgm = np.repeat(raw_bgm, 2, axis=1)
    elif raw_bgm.shape[1] > 2:
        raw_bgm = raw_bgm[:, :2]

    total_samples = max(1, int(round(duration * fps)))
    bgm = _crossfade_loop(raw_bgm, total_samples, int(0.5 * fps))
    bgm = _apply_voice_pocket_eq(bgm, fps)
    bgm_rms = float(np.sqrt(np.mean(bgm ** 2)))

    if voice_clip is not None:
        raw_voice = voice_clip.to_soundarray(fps=fps).astype(np.float64)
        if len(raw_voice) < total_samples:
            pad_shape = (total_samples - len(raw_voice),) + raw_voice.shape[1:]
            raw_voice = np.concatenate([raw_voice, np.zeros(pad_shape, dtype=np.float64)], axis=0)
        else:
            raw_voice = raw_voice[:total_samples]
        duck_env, voice_rms = _compute_ducking_envelope(raw_voice, fps)
        if voice_rms > 1e-6 and bgm_rms > 1e-6:
            base_gain = min(3.0, max(0.01, (voice_rms * settings.BACKGROUND_MUSIC_TARGET_RATIO) / bgm_rms))
            bgm *= (base_gain * duck_env)[:, None]
        else:
            bgm *= settings.BACKGROUND_MUSIC_VOLUME
    else:
        bgm *= settings.BACKGROUND_MUSIC_VOLUME

    fade_in_samples = min(total_samples // 3, int(min(1.0, duration * 0.2) * fps))
    if fade_in_samples > 1:
        bgm[:fade_in_samples] *= np.linspace(0.0, 1.0, fade_in_samples)[:, None]
    fade_out_samples = min(total_samples // 2, int(min(2.0, duration * 0.25) * fps))
    if fade_out_samples > 1:
        bgm[-fade_out_samples:] *= np.linspace(1.0, 0.0, fade_out_samples)[:, None]

    return AudioArrayClip(np.ascontiguousarray(np.clip(bgm, -1.0, 1.0), dtype=np.float64), fps=fps)


def merge_video_clips(
    output_path: str | None = None,
    voice_over: str | None = None,
    subtitles: str | Iterable[tuple[tuple[float, float], str]] | None = None,
    background_music: str | None = None,
    clip_filenames: list[str] | None = None,
    video_path: str = "",
    hook_title: dict | None = None,
    branding: bool = False,
    show_hook_title: bool | None = None,
    transition_style: str | None = None,
    transition_duration: float | None = None,
    fps: int | None = None,
) -> str | None:
    if clip_filenames:
        videos = [v for v in clip_filenames if v.lower().endswith(".mp4")]
    else:
        videos = [v for v in video_path if v.lower().endswith(".mp4")]

    def _video_sort_key(video_name: str):
        stem = os.path.splitext(video_name)[0]
        match = re.search(r"(\d+)$", stem)
        index = int(match.group(1)) if match else float("inf")
        return (index, stem)

    videos = sorted(videos, key=_video_sort_key)
    if not videos:
        logger.warning("No video clips found. Skipping merge")
        return None

    logger.info("Merging %s video clip(s)", len(videos))

    video_clips = []
    for video in videos:
        try:
            video_clips.append(VideoFileClip(video))
        except (OSError, ValueError) as exc:
            logger.error("Error occurred while loading clip '%s': %s", video, exc)

    if not video_clips:
        logger.warning("No valid video clips could be loaded. Skipping merge")
        return None

    video_clips = apply_cinematic_transitions(video_clips, style=transition_style, duration=transition_duration)
    final_clip = concatenate_videoclips(video_clips)
    transition_overlays = build_transition_overlays(video_clips, style=transition_style, duration=transition_duration)
    voice_clip = None
    bgm_clip = None

    if voice_over:
        voice_clip = AudioFileClip(voice_over)
        final_clip = final_clip.with_audio(voice_clip)

    overlays = [*transition_overlays]
    if subtitles:
        subtitle_items = file_to_subtitles(subtitles) if isinstance(subtitles, (str, os.PathLike)) else subtitles
        for item in subtitle_items:
            if len(item) >= 3:
                (start, end), text, color = item[0], item[1], item[2]
            else:
                (start, end), text = item[0], item[1]
                color = "#ffffff"
            overlays.append(
                _build_reels_caption_clip(
                    nepali_punctuation(text), start, end, final_clip.w, final_clip.h, color=color
                )
            )
    should_show_hook = settings.SHOW_HOOK_TITLE if show_hook_title is None else show_hook_title
    if hook_title and hook_title.get("title") and should_show_hook:
        overlays.append(_build_hook_title_clip(hook_title["title"], hook_title.get("highlight"), final_clip.w, final_clip.h))
    if branding:
        overlays.extend(_build_branding_clips(final_clip.duration, final_clip.w, final_clip.h))
    if overlays:
        final_clip = CompositeVideoClip([final_clip, *overlays])

    if background_music:
        bgm_clip = _mix_background_music(
            background_music, final_clip.duration, voice_clip=voice_clip or final_clip.audio
        )
        tracks = [final_clip.audio, bgm_clip] if final_clip.audio else [bgm_clip]
        final_clip = final_clip.with_audio(CompositeAudioClip(tracks))

    src_fps = getattr(video_clips[0], "fps", None)
    detected_fps = int(round(src_fps)) if isinstance(src_fps, (int, float)) and 24 <= src_fps <= 60 else 24
    target_fps = int(fps) if fps else detected_fps
    final_clip.write_videofile(output_path, codec="libx264", audio_codec="aac", fps=target_fps)

    final_clip.close()
    for clip in video_clips:
        clip.close()
    for clip in transition_overlays:
        try:
            clip.close()
        except Exception:
            pass
    if voice_clip:
        voice_clip.close()
    if bgm_clip:
        bgm_clip.close()

    return output_path


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 30.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            den = float(den_s)
            return float(num_s) / den if den > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        val = float(rate_str)
        return val if val > 0 else 30.0
    except ValueError:
        return 30.0


def prepend_cover_frame(
    video_path: str | Path,
    cover_path: str | Path,
    output_path: str | Path,
    duration_seconds: float = 0.15,
) -> str:
    """Prepend `cover_path` at t=0 of `video_path` so Reels default thumbnails show the cover."""
    src_video = Path(video_path)
    src_cover = Path(cover_path)
    dst_video = Path(output_path)
    if not src_video.is_file():
        raise FileNotFoundError(f"Video file not found: {src_video}")
    if not src_cover.is_file():
        raise FileNotFoundError(f"Cover file not found: {src_cover}")
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,r_frame_rate,sample_rate,channels",
            "-of",
            "json",
            str(src_video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {src_video}: {probe.stderr.strip()}")

    streams = json.loads(probe.stdout or "{}").get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v_stream:
        raise RuntimeError(f"No video stream found in {src_video}")
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v_stream.get("width") or 720)
    height = int(v_stream.get("height") or 1280)
    fps = _parse_fps(v_stream.get("r_frame_rate"))
    fps_expr = v_stream.get("r_frame_rate") if v_stream.get("r_frame_rate") not in (None, "0/0") else f"{fps:.3f}"

    dst_video.parent.mkdir(parents=True, exist_ok=True)
    v_norm = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps_expr},format=yuv420p,"
        "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    )
    dur_arg = f"{duration_seconds:.3f}"
    color_flags = [
        "-pix_fmt", "yuv420p",
        "-color_range", "tv",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
    ]

    if a_stream:
        sample_rate = int(a_stream.get("sample_rate") or 44100)
        channels = int(a_stream.get("channels") or 2)
        ch_layout = "mono" if channels == 1 else "stereo"
        filter_complex = (
            f"[0:v]{v_norm}[v0];"
            f"[2:v]{v_norm}[v1];"
            f"[v0][1:a][v1][2:a]concat=n=2:v=1:a=1[v][a]"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-t",
            dur_arg,
            "-i",
            str(src_cover),
            "-f",
            "lavfi",
            "-t",
            dur_arg,
            "-i",
            f"anullsrc=channel_layout={ch_layout}:sample_rate={sample_rate}",
            "-i",
            str(src_video),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "24",
            *color_flags,
            "-c:a",
            "aac",
            "-ar",
            str(sample_rate),
            "-ac",
            str(channels),
            "-b:a",
            "96k",
            "-movflags",
            "+faststart",
            str(dst_video),
        ]
    else:
        filter_complex = f"[0:v]{v_norm}[v0];[1:v]{v_norm}[v1];[v0][v1]concat=n=2:v=1:a=0[v]"
        cmd = [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-t",
            dur_arg,
            "-i",
            str(src_cover),
            "-i",
            str(src_video),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "24",
            *color_flags,
            "-movflags",
            "+faststart",
            str(dst_video),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not dst_video.is_file() or dst_video.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg prepend_cover_frame failed: {res.stderr[-600:]}")
    return str(dst_video)
