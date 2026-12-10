import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from ..core.logging import get_logger
from ..core.settings import settings


logger = get_logger(__name__)


def _parse_rate(rate_str: str | None) -> float:
    if not rate_str or "/" not in str(rate_str):
        try:
            return float(rate_str or 0.0)
        except (TypeError, ValueError):
            return 0.0
    num, den = str(rate_str).split("/", 1)
    try:
        d = float(den)
        return float(num) / d if d > 0 else 0.0
    except (TypeError, ValueError):
        return 0.0


def _probe_streams(video_path: str) -> dict:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe not found in PATH")
    res = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration",
            "-of",
            "json",
            video_path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {video_path}: {res.stderr.decode('utf-8', errors='ignore')}")
    return json.loads(res.stdout.decode("utf-8"))


def _sample_video_frames(video_path: str, duration: float, tmp_dir: Path, count: int = 8) -> list[np.ndarray]:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return []
    tmp_dir.mkdir(parents=True, exist_ok=True)
    arrays: list[np.ndarray] = []
    span = max(0.2, duration - 0.1)
    for i in range(count):
        t = (span * (i + 0.5)) / count
        out_png = tmp_dir / f"qa_frame_{i}.png"
        subprocess.run(
            [ffmpeg_bin, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", video_path, "-frames:v", "1", str(out_png)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if out_png.exists():
            arrays.append(np.array(Image.open(out_png).convert("RGB"), dtype=np.float32))
    return arrays


def _build_contact_sheet(video_path: str, duration: float, output_png: str) -> str | None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None
    step_sec = max(1.0, duration / 16.0)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-i",
        video_path,
        "-vf",
        f"fps=1/{step_sec:.2f},scale=270:480,tile=4x4",
        "-frames:v",
        "1",
        output_png,
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
    return output_png if res.returncode == 0 and os.path.exists(output_png) else None


def verify_3d_video_output(
    run_path: str,
    expected_fps: int | None = None,
    generate_contact_sheet: bool = True,
    check_subtitles: bool | None = None,
) -> dict:
    """Strictly verify stream cadence, A/V sync, turn timing, subtitle coverage/color, and visual motion."""
    exp_fps = int(expected_fps or settings.RENDER_3D_FPS)
    exp_w = int(settings.RENDER_3D_WIDTH)
    exp_h = int(settings.RENDER_3D_HEIGHT)

    output_dir = Path(run_path) / settings.OUTPUT_PATH
    final_video = str(output_dir / "final_video.mp4")
    if not os.path.exists(final_video):
        raise RuntimeError(f"QA check missing final video at {final_video}")

    failures: list[str] = []
    warnings: list[str] = []

    probe = _probe_streams(final_video)
    streams = probe.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if not v_stream:
        failures.append("Missing video stream in final_video.mp4")
    if not a_stream:
        failures.append("Missing audio stream in final_video.mp4")

    width = int(v_stream.get("width", 0)) if v_stream else 0
    height = int(v_stream.get("height", 0)) if v_stream else 0
    fps = _parse_rate(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate")) if v_stream else 0.0
    v_dur = float(v_stream.get("duration") or 0.0) if v_stream else 0.0
    a_dur = float(a_stream.get("duration") or 0.0) if a_stream else 0.0

    if width != exp_w or height != exp_h:
        failures.append(f"Unexpected resolution {width}x{height} (expected {exp_w}x{exp_h})")
    if fps < exp_fps - 0.5:
        failures.append(f"Frame rate {fps:.2f}fps below expected {exp_fps}fps (judder risk)")
    if abs(v_dur - a_dur) > 0.45:
        failures.append(f"A/V duration mismatch: video={v_dur:.2f}s vs audio={a_dur:.2f}s")
    if v_dur > 75.0:
        warnings.append(f"Total video duration {v_dur:.1f}s exceeds 75s vertical reel target")

    # Audit per-turn pacing and subtitle alignment/coverage.
    verify_subs = settings.SHOW_CAPTIONS if check_subtitles is None else bool(check_subtitles)
    timings_path = output_dir / "turn_timings.json"
    subs_path = output_dir / "subtitles.json"
    turn_audits: list[dict] = []
    if timings_path.exists():
        turns = json.loads(timings_path.read_text(encoding="utf-8"))
        subtitles = json.loads(subs_path.read_text(encoding="utf-8")) if subs_path.exists() else []
        for t in turns:
            t_idx = t.get("index", 0)
            t_start = float(t.get("start", 0.0))
            t_end = float(t.get("end", 0.0))
            t_dur = float(t.get("duration", t_end - t_start))
            words = max(1, len(str(t.get("text") or "").split()))
            max_allowed = max(5.5, words * 0.75 + 1.5)
            if t_dur > max_allowed:
                failures.append(
                    f"Turn {t_idx} duration {t_dur:.2f}s exceeds {max_allowed:.2f}s cap for {words} words (TTS bloat)"
                )

            matched_subs = [
                s for s in subtitles if (t_start - 0.05) <= 0.5 * (float(s[0][0]) + float(s[0][1])) <= (t_end + 0.05)
            ]
            if verify_subs:
                expected_color = str(t.get("caption_color") or "#FFFFFF").lower()
                if not matched_subs:
                    failures.append(f"Turn {t_idx} ({t_start:.1f}..{t_end:.1f}s) has 0 subtitles")
                else:
                    wrong_colors = [
                        s[2] for s in matched_subs if len(s) >= 3 and str(s[2]).lower() != expected_color
                    ]
                    if wrong_colors:
                        failures.append(
                            f"Turn {t_idx} subtitle color mismatch: expected {expected_color}, got {set(wrong_colors)}"
                        )
            turn_audits.append(
                {
                    "index": t_idx,
                    "duration": round(t_dur, 2),
                    "words": words,
                    "subtitle_chunks": len(matched_subs),
                }
            )

    # Sample video frames for brightness/contrast & non-frozen motion.
    frame_stds: list[float] = []
    frame_diffs: list[float] = []
    contact_sheet_path = None
    tmp_qa_dir = output_dir / "_qa_tmp"
    try:
        sampled = _sample_video_frames(final_video, max(v_dur, 1.0), tmp_qa_dir, count=8)
        for i, arr in enumerate(sampled):
            std = float(np.std(arr))
            frame_stds.append(round(std, 2))
            if std <= 15.0:
                failures.append(f"Sampled frame {i} appears near-blank/flat (std={std:.2f})")
            if i > 0:
                diff = float(np.mean(np.abs(arr - sampled[i - 1])))
                frame_diffs.append(round(diff, 2))
        if frame_diffs and max(frame_diffs) < 0.5:
            failures.append(f"Sampled video appears visually frozen across frames (max_diff={max(frame_diffs):.2f})")
        if generate_contact_sheet and v_dur > 0.5:
            sheet_file = str(output_dir / "qa_contact_sheet.png")
            contact_sheet_path = _build_contact_sheet(final_video, v_dur, sheet_file)
    finally:
        if tmp_qa_dir.exists():
            shutil.rmtree(tmp_qa_dir, ignore_errors=True)

    report = {
        "passed": len(failures) == 0,
        "resolution": f"{width}x{height}",
        "fps": round(fps, 2),
        "video_duration": round(v_dur, 3),
        "audio_duration": round(a_dur, 3),
        "turn_count": len(turn_audits),
        "frame_std_min": min(frame_stds) if frame_stds else None,
        "frame_motion_max_diff": max(frame_diffs) if frame_diffs else None,
        "contact_sheet": contact_sheet_path,
        "warnings": warnings,
        "failures": failures,
    }
    (output_dir / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if failures:
        raise RuntimeError("3D Video QA verification failed:\n- " + "\n- ".join(failures))
    logger.info("3D Video QA passed: %dx%d @ %.2ffps, %.2fs, %d turns verified", width, height, fps, v_dur, len(turn_audits))
    return report
