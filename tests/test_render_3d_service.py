import numpy as np
from PIL import Image

from aitihasik_katha.services.render_3d_service import render_3d_video


def test_render_3d_video_produces_valid_nonblank_mp4_and_cover(tmp_path):
    scene_config = {
        "environment": "chiya_pasal",
        "palette": {"accent_primary": "#ff9e2c", "accent_secondary": "#38bdf8", "fog_color": "#0a0f1d"},
        "characters": [
            {
                "id": "a",
                "name": "Aarav",
                "side": "left",
                "skin_color": "#d59b70",
                "hair_color": "#1b1817",
                "hair_style": "short",
                "shirt_color": "#e07a24",
                "accent_color": "#f4d35e",
                "hat": "dhaka_topi",
                "glasses": False,
                "beard": False,
            },
            {
                "id": "b",
                "name": "Kiran",
                "side": "right",
                "skin_color": "#c98b60",
                "hair_color": "#161414",
                "hair_style": "spiky",
                "shirt_color": "#2563eb",
                "accent_color": "#38bdf8",
                "hat": "none",
                "glasses": True,
                "beard": False,
            },
        ],
        "turns": [
            {
                "index": 0,
                "start": 0.0,
                "end": 0.4,
                "speaker_id": "a",
                "camera": "two_shot",
                "expression": "shocked",
                "gesture": "point",
                "card_title": "२०८३ B.S.",
                "card_subtitle": "vs २०२६ A.D.",
                "photo_data_uri": None,
            }
        ],
    }
    lipsync_data = {
        "fps": 12,
        "duration": 0.4,
        "num_frames": 5,
        "tracks": {
            "a": {"jaw": [0.1, 0.7, 0.9, 0.4, 0.2], "wide": [0.3, 0.6, 0.4, 0.7, 0.3], "energy": [0.5] * 5},
            "b": {"jaw": [0.0] * 5, "wide": [0.2] * 5, "energy": [0.0] * 5},
        },
    }
    out_mp4 = str(tmp_path / "smoke_3d.mp4")
    cover_png = str(tmp_path / "cover_3d.png")

    result = render_3d_video(
        scene_config,
        lipsync_data,
        out_mp4,
        cover_frame_path=cover_png,
        width=360,
        height=640,
        fps=12,
    )

    assert result == out_mp4
    assert (tmp_path / "smoke_3d.mp4").stat().st_size > 5000
    assert (tmp_path / "cover_3d.png").exists()

    img = np.array(Image.open(cover_png).convert("RGB"))
    assert img.shape == (640, 360, 3)
    assert img.std() > 10.0  # genuinely shaded non-blank 3D render
