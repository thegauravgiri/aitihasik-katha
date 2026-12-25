import io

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


def test_build_and_verify_3d_storyboard_plans_probes_and_applies_vision_patch(monkeypatch, tmp_path):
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
                    "archetype": "vehicle_drive",
                    "world": "durbar_street",
                    "camera_angle": "three_quarter",
                    "visual_summary": "Rana driving luxury car down brick street",
                    "hero_cover": True,
                    "card_title": "1922 AD",
                },
                {
                    "index": 1,
                    "archetype": "porter_carry_convoy",
                    "world": "mountain_pass",
                    "direction": "uphill",
                    "camera_angle": "high_wide",
                    "visual_summary": "Porters carry dismantled car on bamboo poles",
                    "card_title": "64 Porters",
                },
            ],
        },
    )

    buf = io.BytesIO()
    Image.new("RGB", (360, 640), (80, 120, 180)).save(buf, format="JPEG")
    dummy_jpg = buf.getvalue()
    probe_calls = []

    def _fake_probe(entries, scenes_dir=None, palette=None, width=360, height=640, style_bible=None):
        probe_calls.append([(int(e["index"]), e.get("archetype"), e.get("camera_angle")) for e in entries])
        return {
            int(e["index"]): {
                "ok": True,
                "error": None,
                "collisions": [],
                "std_min": 35.0,
                "mean": 110.0,
                "motion_diff": 9.0,
                "mid_frame_bytes": dummy_jpg,
            }
            for e in entries
        }

    monkeypatch.setattr(storyboard_3d_service, "probe_3d_storyboard_scenes", _fake_probe)
    monkeypatch.setattr(
        storyboard_3d_service,
        "critique_storyboard_contact_sheet",
        lambda preview_png, scenes, topic=None: [
            {"index": 0, "issue": "Tight framing", "patch": {"camera_angle": "low_push"}}
        ],
    )

    timings = [
        {"index": 0, "start": 0.0, "end": 3.5, "duration": 3.5, "text": "Scene zero"},
        {"index": 1, "start": 3.5, "end": 7.5, "duration": 4.0, "text": "Scene one"},
    ]
    cfg, _ = storyboard_3d_service.build_and_verify_3d_storyboard(
        str(tmp_path), "First cars in Kathmandu", "Scene zero. Scene one.", timings
    )

    assert len(cfg["scenes"]) == 2
    assert cfg["scenes"][0]["camera_angle"] == "low_push"
    assert cfg["scenes"][1]["archetype"] == "porter_carry_convoy"
    assert (tmp_path / "output" / "storyboard_preview.png").exists()
    assert (tmp_path / "output" / "storyboard_3d.json").exists()
    assert (tmp_path / "output" / "vision_qa_log.json").exists()
    assert probe_calls[1] == [(0, "vehicle_drive", "low_push")]


def test_live_chrome_all_12_diorama_archetypes_collision_free_and_render(tmp_path):
    """Verify EVERY one of the 12 diorama archetypes renders in Metal Chrome with 0 Box3 collisions and clear motion."""
    style_bible = {
        "hero_character": {"name": "Rana", "hat": "bhadgaunle_topi", "shirt_color": "#991b1b"},
        "hero_vehicle_color": "#7f1d1d",
        "palette": {"accent_primary": "#f59e0b", "accent_secondary": "#38bdf8", "fog_color": "#090d16"},
    }
    world_for = {
        "vehicle_drive": "durbar_street",
        "porter_carry_convoy": "mountain_pass",
        "vehicle_cliff_tilt": "mountain_pass",
        "roadblock_halt": "mountain_pass",
        "workshop_dismantle": "hill_village",
        "doko_trek_convoy": "mountain_pass",
        "museum_showcase": "palace_museum",
        "palace_inspection": "durbar_street",
        "airplane_flight": "night_runway",
        "crowd_reaction": "durbar_street",
        "hero_journey": "hill_village",
        "dramatic_reveal": "palace_museum",
    }

    entries = []
    for idx, arch in enumerate(storyboard_3d_service.VALID_ARCHETYPES):
        entries.append(
            {
                "index": idx,
                "start": idx * 0.35,
                "end": (idx + 1) * 0.35,
                "duration": 0.35,
                "archetype": arch,
                "world": world_for[arch],
                "vehicle_type": "airplane" if arch == "airplane_flight" else "vintage_car",
                "direction": "downhill" if idx % 2 else "uphill",
                "mood": "panic" if arch == "vehicle_cliff_tilt" else "smug",
                "smoke": arch == "palace_inspection",
                "sign_text": "1979 BS" if arch == "dramatic_reveal" else "NO ROADS",
                "actor_count": 2,
                "camera_angle": storyboard_3d_service.VALID_CAMERA_ANGLES[idx % len(storyboard_3d_service.VALID_CAMERA_ANGLES)],
                "card_title": "1922 AD" if idx == 1 else None,
                "hero_cover": idx == 1,
            }
        )

    probe = render_3d_service.probe_3d_storyboard_scenes(
        entries, scenes_dir=None, palette=style_bible["palette"], style_bible=style_bible, width=270, height=480
    )

    for entry in entries:
        idx = entry["index"]
        arch = entry["archetype"]
        res = probe[idx]
        assert res["ok"] is True, f"{arch} failed probe: {res}"
        assert res["collisions"] == [], f"{arch} had Box3 collisions: {res['collisions']}"
        assert res["std_min"] > 16.0, f"{arch} frame too flat: {res}"
        assert res["motion_diff"] >= 0.8, f"{arch} static: {res}"

    out_mp4 = str(tmp_path / "diorama_smoke.mp4")
    cover_png = str(tmp_path / "diorama_cover.png")
    storyboard_cfg = {
        "fps": 12,
        "duration": 1.05,
        "style_bible": style_bible,
        "palette": style_bible["palette"],
        "scenes": entries[:3],
    }
    res = render_3d_service.render_3d_storyboard_video(
        storyboard_cfg,
        scenes_dir=tmp_path,
        output_mp4=out_mp4,
        cover_frame_path=cover_png,
        width=270,
        height=480,
        fps=12,
    )
    assert res == out_mp4
    assert (tmp_path / "diorama_smoke.mp4").stat().st_size > 5000
    assert (tmp_path / "diorama_cover.png").exists()
