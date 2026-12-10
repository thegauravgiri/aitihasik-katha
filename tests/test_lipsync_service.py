import numpy as np
from moviepy import AudioArrayClip

from aitihasik_katha.services.lipsync_service import extract_lipsync_tracks, extract_single_speaker_lipsync


def _write_test_mp3(path, duration=0.8, freq=440.0, amplitude=0.6):
    fps = 22050
    t = np.arange(int(duration * fps)) / fps
    wave = (amplitude * np.sin(2 * np.pi * freq * t))[:, None].repeat(2, axis=1)
    clip = AudioArrayClip(wave, fps=fps)
    try:
        clip.write_audiofile(str(path), codec="libmp3lame", logger=None)
    finally:
        clip.close()


def test_extract_lipsync_tracks_separates_speakers(tmp_path):
    t0 = tmp_path / "t0.mp3"
    t1 = tmp_path / "t1.mp3"
    _write_test_mp3(t0, duration=0.6, freq=300.0, amplitude=0.5)
    _write_test_mp3(t1, duration=0.6, freq=3200.0, amplitude=0.5)

    timings = [
        {"speaker_id": "a", "start": 0.0, "end": 0.6, "duration": 0.6, "audio_path": str(t0)},
        {"speaker_id": "b", "start": 0.7, "end": 1.3, "duration": 0.6, "audio_path": str(t1)},
    ]
    data = extract_lipsync_tracks(timings, total_duration=1.4, fps=30)

    assert data["fps"] == 30
    assert data["num_frames"] == 42
    jaw_a = data["tracks"]["a"]["jaw"]
    jaw_b = data["tracks"]["b"]["jaw"]
    assert max(jaw_a[:15]) > 0.3
    assert max(jaw_a[24:]) == 0.0
    assert max(jaw_b[:15]) == 0.0
    assert max(jaw_b[22:36]) > 0.3
    # Higher frequency speaker b produces higher `wide` ratio than bassy speaker a.
    assert max(data["tracks"]["b"]["wide"][22:36]) > max(data["tracks"]["a"]["wide"][3:15])


def test_extract_single_speaker_lipsync(tmp_path):
    aud = tmp_path / "narrator.mp3"
    _write_test_mp3(aud, duration=0.5, freq=500.0)
    data = extract_single_speaker_lipsync(str(aud), "narrator", total_duration=0.5, fps=30)
    assert "narrator" in data["tracks"]
    assert len(data["tracks"]["narrator"]["jaw"]) == data["num_frames"]
