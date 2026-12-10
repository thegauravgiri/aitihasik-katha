import pytest
from PIL import Image

from aitihasik_katha.core.settings import settings
from aitihasik_katha.services import render_3d_service, storyboard_3d_service


def test_validate_scene_js_strips_fences_and_blocks_external_imports():
    good = """```javascript
    export function buildScene(THREE, kit, scene, duration) {
      const world = kit.makeWorld('mountain_pass', scene);
      return {
        update(p, t, camera) {
          world.update(t);
          camera.position.set(0, 2, 6);
          camera.lookAt(0, 1, 0);
        }
      };
    }
    ```"""
    cleaned = storyboard_3d_service.validate_scene_js(good)
    assert cleaned.startswith("export function buildScene")
    assert "```" not in cleaned

    with pytest.raises(ValueError, match="forbidden"):
        storyboard_3d_service.validate_scene_js(
            "import * as THREE from 'https://cdn.example/three.js';\nexport function buildScene() { return { update() {} }; }"
        )

    with pytest.raises(ValueError, match="missing"):
        storyboard_3d_service.validate_scene_js("function wrong() { return 1; }")


def test_build_and_verify_3d_storyboard_self_heals_and_applies_vision_fix(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "OUTPUT_PATH", "output/")

    monkeypatch.setattr(
        storyboard_3d_service,
        "_ask_storyboard_json",
        lambda prompt: {
            "style_bible": {
                "hero_character": {"name": "Rana", "hat": "bhadgaunle_topi"},
                "hero_vehicle_color": "#7f1d1d",
                "palette": {"accent_primary": "#f59e0b", "accent_secondary": "#38bdf8", "fog_color": "#090d16"},
            },
            "scenes": [
                {
                    "index": 0,
                    "world": "durbar_street",
                    "visual_summary": "Rana driving luxury car down brick street",
                    "action_beat": "Car glides forward",
                    "camera_plan": "Tracking angle",
                    "hero_cover": True,
                    "card_title": "1922 AD",
                },
                {
                    "index": 1,
                    "world": "mountain_pass",
                    "visual_summary": "Porters carry dismantled car on bamboo poles",
                    "action_beat": "Porters march uphill",
                    "camera_plan": "Front tracking shot",
                    "card_title": "64 Porters",
                },
            ],
        },
    )

    gen_calls = []

    def _fake_raw(prompt):
        gen_calls.append(prompt)
        if "Scene Index: 1" in prompt and "PREVIOUS ATTEMPT" not in prompt:
            return "export function buildScene(THREE, kit, scene) { return { update() { /* broken stub */ } }; }"
        if "Visual defect" in prompt:
            return "export function buildScene(THREE, kit, scene, duration) { /* polished */ return { update(p,t,c) {} }; }"
        return "export function buildScene(THREE, kit, scene, duration) { return { update(p,t,c) {} }; }"

    monkeypatch.setattr(storyboard_3d_service, "_generate_raw_scene_code", _fake_raw)

    probe_calls = []
    import io
    buf = io.BytesIO()
    Image.new("RGB", (360, 640), (80, 120, 180)).save(buf, format="JPEG")
    dummy_jpg = buf.getvalue()

    def _fake_probe(entries, scenes_dir, palette=None, width=360, height=640):
        probe_calls.append(([e["index"] for e in entries], len(gen_calls)))
        out = {}
        for e in entries:
            idx = int(e["index"])
            # Fail scene 1 on the very first probe, pass after repair!
            if idx == 1 and len(probe_calls) == 1:
                out[idx] = {"ok": False, "error": "scene appears static/frozen", "mid_frame_bytes": None}
            else:
                out[idx] = {"ok": True, "error": None, "std_min": 32.0, "mean": 110.0, "motion_diff": 8.0, "mid_frame_bytes": dummy_jpg}
        return out

    monkeypatch.setattr(storyboard_3d_service, "probe_3d_storyboard_scenes", _fake_probe)
    monkeypatch.setattr(
        storyboard_3d_service,
        "critique_storyboard_contact_sheet",
        lambda preview_png, scenes, topic=None: [{"index": 0, "issue": "Car slightly small", "fix_instruction": "Zoom in closer"}],
    )

    timings = [
        {"index": 0, "start": 0.0, "end": 3.5, "duration": 3.5, "text": "Scene zero"},
        {"index": 1, "start": 3.5, "end": 7.5, "duration": 4.0, "text": "Scene one"},
    ]
    cfg, scenes_dir = storyboard_3d_service.build_and_verify_3d_storyboard(
        str(tmp_path), "First cars in Kathmandu", "Scene zero. Scene one.", timings
    )

    assert len(cfg["scenes"]) == 2
    assert (scenes_dir / "scene_00.js").exists()
    assert (scenes_dir / "scene_01.js").exists()
    assert "/* polished */" in (scenes_dir / "scene_00.js").read_text(encoding="utf-8")
    assert (tmp_path / "output" / "storyboard_preview.png").exists()
    assert (tmp_path / "output" / "storyboard_3d.json").exists()
    # Probe called: initial [0, 1], repair [1], then vision verify [0]
    assert probe_calls[0][0] == [0, 1]
    assert probe_calls[1][0] == [1]
    assert probe_calls[2][0] == [0]


def test_live_chrome_storyboard_probe_and_render_with_kit(tmp_path):
    """End-to-end headless Metal Chrome test exercising kit.js worlds, actors, dismantled car & props."""
    scenes_dir = tmp_path / "scenes_3d"
    scenes_dir.mkdir(parents=True)

    style_bible = {
        "hero_character": {"name": "Rana", "hat": "bhadgaunle_topi", "shirt_color": "#991b1b"},
        "hero_vehicle_color": "#7f1d1d",
        "palette": {"accent_primary": "#f59e0b", "accent_secondary": "#38bdf8", "fog_color": "#090d16"},
    }
    s0 = {
        "index": 0,
        "start": 0.0,
        "end": 0.35,
        "duration": 0.35,
        "world": "durbar_street",
        "visual_summary": "Rana driving vintage car down brick palace road",
        "card_title": "1922 AD",
        "card_subtitle": "First Car",
        "module_file": "scene_00.js",
        "module_url": "/run_scenes/scene_00.js",
    }
    s1 = {
        "index": 1,
        "start": 0.35,
        "end": 0.7,
        "duration": 0.35,
        "world": "mountain_pass",
        "visual_summary": "Porters carry dismantled luxury car on bamboo poles over Chandragiri",
        "hero_cover": True,
        "card_title": "64 Porters",
        "card_subtitle": "Mountain Trail",
        "module_file": "scene_01.js",
        "module_url": "/run_scenes/scene_01.js",
    }

    (scenes_dir / "scene_00.js").write_text(storyboard_3d_service._fallback_scene_code(s0, style_bible), encoding="utf-8")
    (scenes_dir / "scene_01.js").write_text(storyboard_3d_service._fallback_scene_code(s1, style_bible), encoding="utf-8")

    probe = render_3d_service.probe_3d_storyboard_scenes(
        [s0, s1], scenes_dir, palette=style_bible["palette"], width=270, height=480
    )
    assert probe[0]["ok"] is True, probe[0]
    assert probe[1]["ok"] is True, probe[1]
    assert probe[0]["std_min"] > 18.0
    assert probe[1]["motion_diff"] > 1.2

    out_mp4 = str(tmp_path / "storyboard_smoke.mp4")
    cover_png = str(tmp_path / "storyboard_cover.png")
    storyboard_cfg = {
        "fps": 12,
        "duration": 0.7,
        "palette": style_bible["palette"],
        "scenes": [s0, s1],
    }
    res = render_3d_service.render_3d_storyboard_video(
        storyboard_cfg,
        scenes_dir,
        out_mp4,
        cover_frame_path=cover_png,
        width=270,
        height=480,
        fps=12,
    )
    assert res == out_mp4
    assert (tmp_path / "storyboard_smoke.mp4").stat().st_size > 4000
    assert (tmp_path / "storyboard_cover.png").exists()
