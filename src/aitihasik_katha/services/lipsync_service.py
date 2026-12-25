import math

import numpy as np

from .audio_service import decode_audio_pcm


def _load_mono_audio(audio_path: str, sample_rate: int = 22050) -> np.ndarray:
    return decode_audio_pcm(audio_path, fps=sample_rate, channels=1)


def _analyze_segment(mono: np.ndarray, start_sec: float, duration_sec: float, fps: int, sample_rate: int = 22050):
    """Return frame-aligned (jaw, wide, energy) lists covering a single speech audio buffer."""
    num_local_frames = max(1, int(round(duration_sec * fps)))
    samples_per_frame = max(1, int(round(sample_rate / fps)))
    freqs = np.fft.rfftfreq(max(256, samples_per_frame * 2), d=1.0 / sample_rate)
    low_mask = (freqs >= 150.0) & (freqs <= 1200.0)
    high_mask = (freqs >= 1800.0) & (freqs <= 6000.0)

    rms_vals = np.zeros(num_local_frames, dtype=np.float64)
    wide_vals = np.zeros(num_local_frames, dtype=np.float64)

    for i in range(num_local_frames):
        s0 = int(round((i / fps) * sample_rate))
        s1 = min(len(mono), s0 + samples_per_frame * 2)
        chunk = mono[s0:s1]
        if len(chunk) < 16:
            continue
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        rms_vals[i] = rms

        windowed = chunk * np.hanning(len(chunk))
        n_fft = max(256, samples_per_frame * 2)
        spec = np.abs(np.fft.rfft(windowed, n=n_fft))
        low_e = float(np.sum(spec[low_mask])) + 1e-6
        high_e = float(np.sum(spec[high_mask]))
        ratio = high_e / (low_e + high_e)
        wide_vals[i] = min(1.0, max(0.0, ratio * 1.8))

    # Normalize RMS robustly using 92nd percentile so loud peaks don't crush normal words.
    peak = float(np.percentile(rms_vals, 92)) if np.any(rms_vals > 1e-5) else 0.1
    peak = max(peak, 0.02)
    norm_rms = np.clip((rms_vals / peak) ** 0.85, 0.0, 1.0)
    norm_rms[rms_vals < peak * 0.08] = 0.0

    # Smooth jaw (fast attack, gentle decay) and phrase energy.
    jaw_smooth = np.zeros(num_local_frames, dtype=np.float64)
    wide_smooth = np.zeros(num_local_frames, dtype=np.float64)
    energy_smooth = np.zeros(num_local_frames, dtype=np.float64)

    j_prev = 0.0
    w_prev = 0.25
    e_prev = 0.0
    for i in range(num_local_frames):
        target_j = norm_rms[i]
        alpha_j = 0.68 if target_j > j_prev else 0.36
        j_prev = j_prev + alpha_j * (target_j - j_prev)
        jaw_smooth[i] = j_prev

        target_w = wide_vals[i] if target_j > 0.05 else 0.2
        w_prev = w_prev + 0.4 * (target_w - w_prev)
        wide_smooth[i] = w_prev

        e_prev = e_prev + 0.18 * (target_j - e_prev)
        energy_smooth[i] = e_prev

    start_frame = max(0, int(round(start_sec * fps)))
    return start_frame, jaw_smooth, wide_smooth, energy_smooth


def extract_lipsync_tracks(
    turn_timings: list[dict],
    total_duration: float,
    fps: int = 30,
) -> dict:
    """Build per-speaker 30fps jaw/wide/energy curves aligned to the stitched dialogue timeline."""
    num_frames = max(1, int(math.ceil(max(0.1, total_duration) * fps)))
    speaker_ids = list(dict.fromkeys(t["speaker_id"] for t in turn_timings))

    tracks = {
        sid: {
            "jaw": np.zeros(num_frames, dtype=np.float64),
            "wide": np.full(num_frames, 0.2, dtype=np.float64),
            "energy": np.zeros(num_frames, dtype=np.float64),
        }
        for sid in speaker_ids
    }

    for turn in turn_timings:
        sid = turn["speaker_id"]
        audio_path = turn.get("audio_path")
        start_sec = float(turn.get("start", 0.0))
        end_sec = float(turn.get("end", start_sec + float(turn.get("duration", 0.0))))
        dur = max(0.05, end_sec - start_sec)

        if audio_path:
            mono = _load_mono_audio(audio_path)
            start_frame, jaw_s, wide_s, energy_s = _analyze_segment(mono, start_sec, dur, fps)
            length = min(len(jaw_s), max(0, num_frames - start_frame))
            if length > 0:
                end_frame = start_frame + length
                tracks[sid]["jaw"][start_frame:end_frame] = np.maximum(
                    tracks[sid]["jaw"][start_frame:end_frame], jaw_s[:length]
                )
                tracks[sid]["wide"][start_frame:end_frame] = wide_s[:length]
                tracks[sid]["energy"][start_frame:end_frame] = np.maximum(
                    tracks[sid]["energy"][start_frame:end_frame], energy_s[:length]
                )

    return {
        "fps": fps,
        "duration": round(float(total_duration), 3),
        "num_frames": num_frames,
        "tracks": {
            sid: {
                key: [round(float(v), 3) for v in arr]
                for key, arr in data.items()
            }
            for sid, data in tracks.items()
        },
    }


def extract_single_speaker_lipsync(
    audio_path: str,
    speaker_id: str,
    total_duration: float,
    fps: int = 30,
) -> dict:
    """Build 30fps lip-sync curves for single-narrator '--mode 3d --format narrative' runs."""
    return extract_lipsync_tracks(
        [
            {
                "speaker_id": speaker_id,
                "start": 0.0,
                "end": total_duration,
                "duration": total_duration,
                "audio_path": audio_path,
            }
        ],
        total_duration=total_duration,
        fps=fps,
    )
