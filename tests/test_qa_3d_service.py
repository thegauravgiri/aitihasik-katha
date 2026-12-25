import json
import numpy as np
import pytest
from moviepy import AudioArrayClip, VideoClip

from aitihasik_katha.core.settings import settings
from aitihasik_katha.services.qa_3d_service import verify_3d_video_output


def _make_sample_video(path, fps=30, duration=1.5):
    def _frame(t):
        h, w = 1280, 720
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        shift = int((t / duration) * 200)
        arr[:, :, 0] = 40
        arr[200:700, 100 + shift : 350 + shift, 1] = 200
        arr[:, :, 2] = 80
        return arr

    vclip = VideoClip(_frame, duration=duration)
    afps = 44100
    at = np.arange(int(duration * afps)) / afps
    wave = (0.2 * np.sin(2 * np.pi * 440 * at))[:, None].repeat(2, axis=1)
    aclip = AudioArrayClip(wave, fps=afps)
    try:
        vclip.with_audio(aclip).write_videofile(str(path), codec="libx264", audio_codec="aac", fps=fps, logger=None)
    finally:
        vclip.close()
        aclip.close()


def test_qa_3d_service_passes_valid_30fps_video_and_flags_defects(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OUTPUT_PATH", "output/")
    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True)
    video_path = out_dir / "final_video.mp4"
    _make_sample_video(video_path, fps=30, duration=1.5)

    timings = [
        {"index": 0, "speaker_id": "a", "caption_color": "#FFFFFF", "text": "हेल्लो नेपाल", "start": 0.0, "end": 0.7, "duration": 0.7},
        {"index": 1, "speaker_id": "b", "caption_color": "#FFD166", "text": "के छ खबर", "start": 0.8, "end": 1.4, "duration": 0.6},
    ]
    subtitles = [
        [[0.05, 0.65], "हेल्लो नेपाल", "#FFFFFF"],
        [[0.85, 1.35], "के छ खबर", "#FFD166"],
    ]
    (out_dir / "turn_timings.json").write_text(json.dumps(timings), encoding="utf-8")
    (out_dir / "subtitles.json").write_text(json.dumps(subtitles), encoding="utf-8")

    report = verify_3d_video_output(str(tmp_path), expected_fps=30, generate_contact_sheet=True)
    assert report["passed"] is True
    assert report["fps"] >= 29.5
    assert (out_dir / "qa_report.json").exists()
    assert (out_dir / "qa_contact_sheet.png").exists()

    # Now introduce a missing subtitle on turn 1 and a bloated duration on turn 0.
    bad_timings = [
        {"index": 0, "speaker_id": "a", "caption_color": "#FFFFFF", "text": "हेल्लो", "start": 0.0, "end": 12.0, "duration": 12.0},
        {"index": 1, "speaker_id": "b", "caption_color": "#FFD166", "text": "खबर", "start": 12.1, "end": 13.0, "duration": 0.9},
    ]
    (out_dir / "turn_timings.json").write_text(json.dumps(bad_timings), encoding="utf-8")
    with pytest.raises(RuntimeError, match="QA verification failed"):
        verify_3d_video_output(str(tmp_path), expected_fps=30, generate_contact_sheet=False)
