from PIL import Image

from aitihasik_katha.services import director_3d_service
from aitihasik_katha.services.dialogue_service import DialogueScript, DialogueSpeaker, DialogueTurn


def test_build_3d_scene_blueprint_resolves_cameras_and_photos(monkeypatch, tmp_path):
    photo_path = tmp_path / "durbar.png"
    Image.new("RGB", (800, 600), (180, 90, 40)).save(photo_path)

    script = DialogueScript(
        topic="Patan Durbar",
        story_format="banter",
        language="ne",
        setting_hint="chiya_pasal",
        speakers=[
            DialogueSpeaker(id="a", name="Aarav", role="Host", caption_color="#FFFFFF"),
            DialogueSpeaker(id="b", name="Kiran", role="Friend", caption_color="#FFD166"),
        ],
        turns=[
            DialogueTurn(speaker_id="a", text="यो हेर त", camera="two_shot", card_title="२०८३ B.S."),
            DialogueTurn(speaker_id="b", text="साँच्चै?", camera="closeup_speaker", expression="shocked"),
        ],
    )
    timings = [
        {"speaker_id": "a", "start": 0.0, "end": 1.2, "text": "यो हेर त"},
        {"speaker_id": "b", "start": 1.3, "end": 2.4, "text": "साँच्चै?"},
    ]

    monkeypatch.setattr(
        director_3d_service,
        "_ask_director_json",
        lambda prompt: {
            "environment": "chiya_pasal",
            "palette": {"accent_primary": "#ff9e2c", "accent_secondary": "#38bdf8", "fog_color": "#090b12"},
            "characters": [
                {"id": "a", "side": "left", "hat": "dhaka_topi", "shirt_color": "#e07a24"},
                {"id": "b", "side": "right", "hat": "headphones", "glasses": True},
            ],
            "turns": [
                {"index": 0, "camera": "two_shot", "expression": "smug", "gesture": "point", "card_title": "२०८३ B.S."},
                {"index": 1, "camera": "closeup_speaker", "expression": "shocked", "gesture": "shrug"},
            ],
        },
    )

    blueprint = director_3d_service.build_3d_scene_blueprint(
        script,
        timings,
        real_media={1: {"path": str(photo_path), "title": "Patan Durbar"}},
        additional_prompt="tea stall vibe",
    )

    assert blueprint["environment"] == "chiya_pasal"
    assert blueprint["characters"][0]["hat"] == "dhaka_topi"
    assert blueprint["turns"][0]["card_title"] == "२०८३ B.S."
    assert blueprint["turns"][1]["camera"] == "closeup_right"
    assert blueprint["turns"][1]["photo_data_uri"].startswith("data:image/jpeg;base64,")


def test_build_3d_scene_blueprint_falls_back_cleanly_on_llm_error(monkeypatch):
    monkeypatch.setattr(
        director_3d_service,
        "_ask_director_json",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("api busy")),
    )
    timings = [{"speaker_id": "narrator", "start": 0.0, "end": 2.0, "text": "Hello Nepal"}]
    bp = director_3d_service.build_3d_scene_blueprint("Hello Nepal", timings)

    assert len(bp["characters"]) == 1
    assert bp["characters"][0]["side"] == "center"
    assert bp["turns"][0]["camera"] in director_3d_service.SOLO_CAMERAS


def test_build_3d_scene_blueprint_solo_narrative_forces_centered_varied_cameras(monkeypatch, tmp_path):
    photo_path = tmp_path / "car.png"
    Image.new("RGB", (600, 400), (120, 140, 160)).save(photo_path)

    monkeypatch.setattr(
        director_3d_service,
        "_ask_director_json",
        lambda prompt: {
            "environment": "durbar_courtyard",
            "characters": [{"id": "narrator", "side": "left", "hat": "dhaka_topi"}],
            "turns": [
                {"index": 0, "camera": "closeup_left", "real_search": "Old car Nepal"},
                {"index": 1, "camera": "ots_right"},
                {"index": 2, "camera": "closeup_center"},
                {"index": 3, "camera": "closeup_center"},
            ],
        },
    )
    monkeypatch.setattr(
        director_3d_service,
        "resolve_3d_real_media",
        lambda turns, run_path: {0: {"path": str(photo_path), "title": "First Car"}},
    )

    timings = [
        {"speaker_id": "narrator", "start": 0.0, "end": 2.0, "text": "Scene 1"},
        {"speaker_id": "narrator", "start": 2.0, "end": 4.0, "text": "Scene 2"},
        {"speaker_id": "narrator", "start": 4.0, "end": 6.0, "text": "Scene 3"},
        {"speaker_id": "narrator", "start": 6.0, "end": 8.0, "text": "Scene 4"},
    ]
    bp = director_3d_service.build_3d_scene_blueprint("Story", timings, run_path=str(tmp_path))

    assert len(bp["characters"]) == 1
    assert bp["characters"][0]["side"] == "center"
    cams = [t["camera"] for t in bp["turns"]]
    assert all(c in director_3d_service.SOLO_CAMERAS for c in cams)
    assert all(c not in ("closeup_left", "closeup_right", "ots_left", "ots_right") for c in cams)
    assert all(cams[i] != cams[i - 1] for i in range(1, len(cams)))
    assert bp["turns"][0]["photo_data_uri"].startswith("data:image/jpeg;base64,")
