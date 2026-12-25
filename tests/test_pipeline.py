import os
from datetime import timedelta

import pytest

from aitihasik_katha import pipeline
from aitihasik_katha.core.settings import settings
from aitihasik_katha.services.reference_service import Reference
from aitihasik_katha.services.story_service import Story
from aitihasik_katha.storage import run_store


class _FakeInstagram:
    def __init__(self, calls):
        self._calls = calls

    def upload_media(self, media_url, caption, media_type, cover_url=None):
        self._calls.append(("instagram", media_url, caption, media_type, cover_url))


@pytest.fixture
def wired_pipeline(tmp_path, monkeypatch):
    """Point the pipeline at a scratch directory and stub out every external call."""
    monkeypatch.setattr(settings, "RUNS_PATH", str(tmp_path))
    monkeypatch.setattr(settings, "CLIP_MODE", "video")
    monkeypatch.setattr(settings, "AUTO_PUBLISH", True)
    monkeypatch.setattr(settings, "INSTAGRAM_UPLOAD_MODE", "gcs")
    monkeypatch.setattr(settings, "BUCKET", "test-bucket")

    calls = []

    def _generate_audio(story, output_path):
        calls.append(("audio", output_path))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-audio")
        return output_path

    def _build_character_sheet(story, visual_style=None):
        calls.append(("sheet", visual_style))
        return {
            "style": "Malla-era Kathmandu",
            "supporting": "soldiers in period dress",
            "characters": [{"id": "king", "name": "The King", "description": "grey beard, red robe"}],
        }

    def _plan_scenes(scenes, sheet):
        calls.append(("plan",))
        return [
            {"characters": ["king"], "shot": "king on balcony", "clip": "video"},
            {"characters": [], "shot": "city", "clip": "image", "real_search": "Kathmandu Durbar Square"},
        ]

    def _resolve_reference(character, style, image_path, visual_style=None):
        # Like the real one: an existing reference is reused rather than re-fetched.
        if not os.path.exists(image_path):
            calls.append(("reference", character["id"], visual_style))
            with open(image_path, "w", encoding="utf-8") as f:
                f.write("fake-reference")
        return Reference(
            image_path=image_path,
            source="wikimedia",
            description="portrait: grey beard, red robe",
            credit='The King: "King.jpg" by Court Painter, Public domain, via Wikimedia Commons',
        )

    def _generate_scene_frame(prompt, reference_paths, output_path):
        calls.append(("frame", prompt, tuple(reference_paths)))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-frame")
        return output_path

    def _generate_scene_clip(prompt, first_frame_path, seconds, output_path):
        calls.append(("clip", prompt, first_frame_path, seconds))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-raw-clip")
        return output_path

    def _animate_still(image_path, duration, output_path, zoom_in=True, motion=None):
        calls.append(("still", image_path, duration))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-still-clip")
        return output_path

    def _real_video_clip(input_path, duration, output_path):
        calls.append(("real_video", input_path, duration))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-real-video-clip")
        return output_path

    def _fit_clip_to_duration(input_path, duration, output_path):
        calls.append(("fit", duration))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-clip")
        return output_path

    def _merge_video_clips(output_path, voice_over, subtitles, clip_filenames, hook_title=None, branding=False,
                           background_music=None):
        calls.append(("merge", tuple(clip_filenames), hook_title))
        return output_path

    def _plan_cover(scenes):
        calls.append(("cover_plan",))
        return {"title": "राजाको रहस्य", "highlight": "रहस्य", "scene": 1}

    def _render_cover(frame_path, title, highlight, output_path):
        calls.append(("cover", frame_path, title, highlight))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-cover")
        return output_path

    monkeypatch.setattr(
        pipeline,
        "write_story",
        lambda topic=None: Story(
            text="one two three. four five six.",
            research_brief="Hook: a surprising fact.",
            sources=[{"title": "britannica.com", "uri": "https://example.com/1"}],
            plan={"seconds": 45, "reason": "a story", "target_words": 99},
        ),
    )
    monkeypatch.setattr(pipeline, "generate_audio", _generate_audio)
    monkeypatch.setattr(pipeline, "get_audio_duration", lambda path: timedelta(seconds=6))
    monkeypatch.setattr(pipeline, "generate_transcription", lambda path: object())
    monkeypatch.setattr(pipeline, "get_subtitle", lambda response: [])
    monkeypatch.setattr(pipeline, "build_character_sheet", _build_character_sheet)
    monkeypatch.setattr(pipeline, "plan_scenes", _plan_scenes)
    monkeypatch.setattr(pipeline, "resolve_reference", _resolve_reference)
    monkeypatch.setattr(pipeline, "generate_scene_frame", _generate_scene_frame)
    monkeypatch.setattr(pipeline, "generate_scene_clip", _generate_scene_clip)
    monkeypatch.setattr(pipeline, "fit_clip_to_duration", _fit_clip_to_duration)
    monkeypatch.setattr(pipeline, "animate_still", _animate_still)
    monkeypatch.setattr(pipeline, "merge_video_clips", _merge_video_clips)
    monkeypatch.setattr(pipeline, "get_background_music", lambda **kwargs: None)
    monkeypatch.setattr(settings, "USE_REAL_MEDIA", True)
    monkeypatch.setattr(pipeline, "find_real_media", lambda query, line: calls.append(("real_search", query)) and None)
    monkeypatch.setattr(pipeline, "real_video_clip", _real_video_clip)
    monkeypatch.setattr(pipeline, "plan_cover", _plan_cover)
    monkeypatch.setattr(pipeline, "render_cover", _render_cover)
    monkeypatch.setattr(pipeline, "upload_file_to_gcs", lambda bucket, src, dst: "https://example.com/cover.jpg")
    monkeypatch.setattr(pipeline, "generate_caption", lambda story: "a caption")
    monkeypatch.setattr(pipeline, "upload_folder_to_gcs", lambda bucket, src, dst: "https://example.com/")
    monkeypatch.setattr(pipeline, "get_instagram_service", lambda: _FakeInstagram(calls))

    return tmp_path, calls


def test_run_pipeline_v1_happy_path(wired_pipeline):
    tmp_path, calls = wired_pipeline

    result = pipeline.run_pipeline_v1(topic="test", run_id="abc123")

    run_path = os.path.join(str(tmp_path), "abc123")
    assert result == os.path.join(run_path, settings.OUTPUT_PATH, "final_video.mp4")

    kinds = [call[0] for call in calls]
    # Audio and the visuals stage (sheet -> references -> plan -> frames) run concurrently,
    # so only counts and dependency ordering are checked, not the exact interleaving.
    for kind, expected in [
        ("audio", 1), ("sheet", 1), ("reference", 1), ("plan", 1), ("frame", 2),
        ("clip", 2), ("fit", 2), ("merge", 1), ("instagram", 1), ("cover_plan", 1), ("cover", 1),
        ("real_search", 1),
    ]:
        assert kinds.count(kind) == expected, kind

    first_frame = min(i for i, kind in enumerate(kinds) if kind == "frame")
    last_frame = max(i for i, kind in enumerate(kinds) if kind == "frame")
    first_clip = min(i for i, kind in enumerate(kinds) if kind == "clip")
    assert kinds.index("sheet") < kinds.index("reference") < kinds.index("plan") < first_frame
    assert last_frame < first_clip
    assert kinds.index("audio") < first_clip
    last_fit = max(i for i, kind in enumerate(kinds) if kind == "fit")
    assert last_fit < kinds.index("merge") < kinds.index("instagram")

    output_dir = os.path.join(run_path, settings.OUTPUT_PATH)
    for name in ("story.txt", "research.md", "sources.json", "caption.txt", "characters.json", "scene_plan.json",
                 "cover.json", "cover.jpg", "script_plan.json"):
        assert os.path.exists(os.path.join(output_dir, name)), name


def test_scene_frames_use_their_characters_references_and_clips_animate_them(wired_pipeline):
    tmp_path, calls = wired_pipeline

    pipeline.run_pipeline_v1(topic="test", run_id="refs")

    images = os.path.join(str(tmp_path), "refs", settings.IMAGE_PATH)
    frames = {prompt: refs for _, prompt, refs in (c for c in calls if c[0] == "frame")}
    king_frame = next(p for p in frames if "king on balcony" in p)
    city_frame = next(p for p in frames if "city" in p)
    assert frames[king_frame] == (os.path.join(images, "ref_king.png"),)
    # The description taken from the real portrait replaces the character sheet's guess.
    assert "portrait: grey beard, red robe" in king_frame
    assert frames[city_frame] == ()
    assert "grey beard" not in city_frame

    clips = {frame: (prompt, seconds) for _, prompt, frame, seconds in (c for c in calls if c[0] == "clip")}
    king_clip_prompt, king_seconds = clips[os.path.join(images, "scene_0.png")]
    assert "king on balcony" in king_clip_prompt
    assert king_seconds == 4  # 3s of narration -> shortest Veo clip that covers it


def test_caption_credits_the_reference_portraits(wired_pipeline):
    tmp_path, _ = wired_pipeline

    pipeline.run_pipeline_v1(topic="test", run_id="credits")

    caption = open(os.path.join(str(tmp_path), "credits", settings.OUTPUT_PATH, "caption.txt"), encoding="utf-8").read()
    assert caption.startswith("a caption")
    assert '"King.jpg" by Court Painter, Public domain, via Wikimedia Commons' in caption


def test_failed_scene_clip_fails_the_run_instead_of_publishing(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline

    def _broken_clip(prompt, first_frame_path, seconds, output_path):
        raise RuntimeError("video model unavailable")

    monkeypatch.setattr(pipeline, "generate_scene_clip", _broken_clip)

    with pytest.raises(RuntimeError, match="video model unavailable"):
        pipeline.run_pipeline_v1(topic="test", run_id="broken")

    record = run_store.get_run("broken")
    assert record.status == "failed"
    assert record.video_ready is False
    assert "instagram" not in [call[0] for call in calls]


def test_blocked_scene_clip_falls_back_to_the_still_and_the_run_completes(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline

    def _blocked_clip(prompt, first_frame_path, seconds, output_path):
        raise pipeline.VideoBlockedError("Input blocked: real people's likenesses")

    monkeypatch.setattr(pipeline, "generate_scene_clip", _blocked_clip)

    pipeline.run_pipeline_v1(topic="test", run_id="blocked")

    assert run_store.get_run("blocked").video_ready is True
    assert any(call[0] == "still" for call in calls)


def test_cover_comes_from_the_planned_scene_and_is_posted_and_shown_over_the_video(wired_pipeline):
    tmp_path, calls = wired_pipeline

    pipeline.run_pipeline_v1(topic="test", run_id="covers")

    images = os.path.join(str(tmp_path), "covers", settings.IMAGE_PATH)
    cover_call = next(c for c in calls if c[0] == "cover")
    assert cover_call[1:] == (os.path.join(images, "scene_1.png"), "राजाको रहस्य", "रहस्य")
    merge_call = next(c for c in calls if c[0] == "merge")
    assert merge_call[2] == {"title": "राजाको रहस्य", "highlight": "रहस्य", "scene": 1}
    instagram_call = next(c for c in calls if c[0] == "instagram")
    assert instagram_call[4] == "https://example.com/cover.jpg"


def test_a_cover_that_cannot_be_rendered_does_not_stop_the_post(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline

    def _broken_cover(frame_path, title, highlight, output_path):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "render_cover", _broken_cover)

    pipeline.run_pipeline_v1(topic="test", run_id="no-cover")

    instagram_call = next(c for c in calls if c[0] == "instagram")
    assert instagram_call[4] is None


def test_blocked_scenes_are_listed_in_a_report_for_review(wired_pipeline, monkeypatch):
    tmp_path, _ = wired_pipeline

    def _blocked(prompt, first_frame_path, seconds, output_path):
        raise pipeline.VideoBlockedError("Request blocked due to safety violations")

    monkeypatch.setattr(pipeline, "generate_scene_clip", _blocked)

    pipeline.run_pipeline_v1(topic="test", run_id="blocked-report")

    report = os.path.join(str(tmp_path), "blocked-report", settings.OUTPUT_PATH, "clip_fallbacks.json")
    import json
    why = "Request blocked due to safety violations"
    assert json.load(open(report, encoding="utf-8")) == {"0": why, "1": why}  # both scenes are video in this fixture


def test_a_run_with_no_blocked_scenes_writes_no_report(wired_pipeline):
    tmp_path, _ = wired_pipeline

    pipeline.run_pipeline_v1(topic="test", run_id="no-blocks")

    assert not os.path.exists(os.path.join(str(tmp_path), "no-blocks", settings.OUTPUT_PATH, "clip_fallbacks.json"))


def test_without_auto_publish_the_run_stops_for_review(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline
    monkeypatch.setattr(settings, "AUTO_PUBLISH", False)

    result = pipeline.run_pipeline_v1(topic="test", run_id="review")

    assert result is not None
    assert "instagram" not in [call[0] for call in calls]
    output_dir = os.path.join(str(tmp_path), "review", settings.OUTPUT_PATH)
    for name in ("caption.txt", "cover.jpg"):
        assert os.path.exists(os.path.join(output_dir, name)), name
    record = run_store.get_run("review")
    assert record.status == "video_ready"
    assert record.video_ready is True
    assert record.instagram_uploaded is False


def _real_photo(tmp_path, title="Durbar.jpg", kind="image"):
    from aitihasik_katha.services.real_media_service import RealMedia

    path = tmp_path / title
    path.write_bytes(b"real")
    return RealMedia(path=str(path), kind=kind, credit=f'"{title}" by A Photographer, CC BY 4.0, via Wikimedia Commons', title=title)


def test_a_real_photo_replaces_the_generated_frame_and_is_credited(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline
    photo = _real_photo(tmp_path)
    monkeypatch.setattr(pipeline, "find_real_media", lambda query, line: calls.append(("real_search", query)) or photo)
    monkeypatch.setattr(settings, "CLIP_MODE", "mixed")

    pipeline.run_pipeline_v1(topic="test", run_id="real-photo")

    assert ("real_search", "Kathmandu Durbar Square") in calls
    # Only the king's scene is drawn; the city scene is the real photo, shown with a camera move.
    assert [c[0] for c in calls].count("frame") == 1
    assert ("still", photo.path, pytest.approx(3.0, abs=3.0)) in [(c[0], c[1], c[2]) for c in calls if c[0] == "still"]
    output = os.path.join(str(tmp_path), "real-photo", settings.OUTPUT_PATH)
    assert photo.credit in open(os.path.join(output, "caption.txt"), encoding="utf-8").read()
    assert os.path.exists(os.path.join(output, "real_media.json"))


def test_real_footage_is_used_as_a_clip_and_its_first_frame_can_be_the_cover(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline
    footage = _real_photo(tmp_path, "Festival.webm", kind="video")
    monkeypatch.setattr(pipeline, "find_real_media", lambda query, line: footage)
    monkeypatch.setattr(pipeline, "_still_of_real_media", lambda item, idx, run_path: str(tmp_path / "first_frame.jpg"))

    pipeline.run_pipeline_v1(topic="test", run_id="real-video")

    assert any(c[0] == "real_video" and c[1] == footage.path for c in calls)


def test_a_failed_real_media_lookup_falls_back_to_a_generated_shot(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline

    def _broken(query, line):
        raise OSError("commons unreachable")

    monkeypatch.setattr(pipeline, "find_real_media", _broken)

    pipeline.run_pipeline_v1(topic="test", run_id="real-fail")

    assert [c[0] for c in calls].count("frame") == 2
    assert run_store.get_run("real-fail").video_ready is True


def test_real_media_can_be_turned_off(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline
    monkeypatch.setattr(settings, "USE_REAL_MEDIA", False)

    pipeline.run_pipeline_v1(topic="test", run_id="real-off")

    assert "real_search" not in [c[0] for c in calls]


def test_the_same_photo_is_never_used_twice_in_one_video(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline
    photo = _real_photo(tmp_path)
    monkeypatch.setattr(pipeline, "plan_scenes", lambda scenes, sheet: [
        {"characters": [], "shot": "a", "clip": "image", "real_search": "Patan"},
        {"characters": [], "shot": "b", "clip": "image", "real_search": "Patan Durbar"},
    ])
    monkeypatch.setattr(pipeline, "find_real_media", lambda query, line: photo)
    monkeypatch.setattr(pipeline, "MAX_REAL_SHARE", 1.0)

    pipeline.run_pipeline_v1(topic="test", run_id="real-dupe")

    assert [c[0] for c in calls].count("frame") == 1  # the second scene falls back to a generated shot


def test_run_pipeline_v1_resume_skips_completed_stages_and_does_not_republish(wired_pipeline):
    tmp_path, calls = wired_pipeline

    pipeline.run_pipeline_v1(topic="test", run_id="abc123")
    calls.clear()

    pipeline.run_pipeline_v1(topic="test", run_id="abc123")

    # Story, audio, character sheet, references and clips already exist on disk,
    # so a resume should only redo transcription/merge, not regenerate media. The
    # run was already fully published on the first call, so resuming it must not
    # post to Instagram again.
    kinds = [call[0] for call in calls]
    for kind in ("audio", "sheet", "plan", "reference", "frame", "clip", "fit", "cover_plan", "cover", "real_search"):
        assert kind not in kinds, kind
    assert "merge" in kinds
    assert "instagram" not in kinds


def test_run_pipeline_v1_recovers_and_retries_publish_after_earlier_failure(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline

    attempt_count = {"n": 0}

    class _FlakyInstagram:
        def upload_media(self, media_url, caption, media_type, cover_url=None):
            attempt_count["n"] += 1
            if attempt_count["n"] == 1:
                raise RuntimeError("simulated instagram outage")
            calls.append(("instagram", media_url, caption, media_type, cover_url))

    monkeypatch.setattr(pipeline, "get_instagram_service", lambda: _FlakyInstagram())

    with pytest.raises(RuntimeError, match="simulated instagram outage"):
        pipeline.run_pipeline_v1(topic="test", run_id="flaky-run")

    record = run_store.get_run("flaky-run")
    assert record.status == "failed"
    assert record.video_ready is True
    assert record.instagram_uploaded is False

    calls.clear()
    result = pipeline.run_pipeline_v1(topic="test", run_id="flaky-run")

    # Generation stages stay skipped (already on disk); publish is retried and succeeds.
    kinds = [call[0] for call in calls]
    assert "audio" not in kinds
    assert "instagram" in kinds
    assert result is not None

    record = run_store.get_run("flaky-run")
    assert record.instagram_uploaded is True


@pytest.mark.parametrize(
    "mode, expected_kinds",
    [
        ("video", ["clip", "clip"]),
        ("image", ["still", "still"]),
        # Scene 0 is the hook (always video); scene 1 follows the planner's "image" choice.
        ("mixed", ["clip", "still"]),
    ],
)
def test_clip_mode_decides_how_each_scene_is_rendered(wired_pipeline, monkeypatch, mode, expected_kinds):
    tmp_path, calls = wired_pipeline
    monkeypatch.setattr(settings, "CLIP_MODE", mode)

    pipeline.run_pipeline_v1(topic="test", run_id=f"mode-{mode}")

    videos = os.path.join(str(tmp_path), f"mode-{mode}", settings.IMAGE_PATH)
    per_scene = {}
    for call in calls:
        if call[0] == "clip":
            per_scene[call[2]] = "clip"
        elif call[0] == "still":
            per_scene[call[1]] = "still"
    assert [per_scene[os.path.join(videos, f"scene_{i}.png")] for i in range(2)] == expected_kinds
    if mode == "image":
        assert "fit" not in [call[0] for call in calls]


def test_invalid_clip_mode_is_rejected_before_any_work(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline
    monkeypatch.setattr(settings, "CLIP_MODE", "slideshow")

    with pytest.raises(ValueError, match="CLIP_MODE"):
        pipeline.run_pipeline_v1(topic="test", run_id="bad-mode")
    assert calls == []


def test_pipeline_accepts_visual_style(wired_pipeline):
    tmp_path, calls = wired_pipeline
    pipeline.run_pipeline_v1(topic="test", run_id="anime-run", visual_style="anime")

    # Sheet and reference calls should receive the requested visual style
    sheet_calls = [c for c in calls if c[0] == "sheet"]
    assert len(sheet_calls) == 1
    assert sheet_calls[0][1] == "anime"

    ref_calls = [c for c in calls if c[0] == "reference"]
    assert len(ref_calls) == 1
    assert ref_calls[0][2] == "anime"

    # Run store should record visual_style
    record = run_store.get_run("anime-run")
    assert record is not None
    assert record.visual_style == "anime"


def test_pipeline_rejects_invalid_visual_style(wired_pipeline):
    _, calls = wired_pipeline
    with pytest.raises(ValueError, match="Unknown visual style"):
        pipeline.run_pipeline_v1(topic="test", run_id="bad-style", visual_style="nonexistent")
    assert calls == []


def test_pipeline_accepts_language_option(wired_pipeline, monkeypatch):
    _, calls = wired_pipeline
    passed_lang = []
    monkeypatch.setattr(
        pipeline,
        "_generate_story_stage",
        lambda run_path, topic, language=None: passed_lang.append(language) or "story",
    )
    pipeline.run_pipeline_v1(topic="test", run_id="english-run", language="en")
    assert passed_lang == ["en"]


def test_pipeline_forwards_additional_prompt_and_music_and_cli_flags(wired_pipeline, monkeypatch):
    from aitihasik_katha.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(["run", "--prompt", "make a brain rot content", "--music", "phonk beat"])
    assert args.prompt == "make a brain rot content"
    assert args.music == "phonk beat"

    tmp_path, _ = wired_pipeline
    seen = {}

    def _write_story(topic=None, language=None, additional_prompt=None):
        seen["story_prompt"] = additional_prompt
        return Story(text="one two three. four five six.", plan={"seconds": 45, "reason": "r", "target_words": 99})

    def _bgm(topic=None, story=None, plan=None, output_path=None, additional_prompt=None, visual_style=None, music_override=None):
        seen["music_prompt"] = additional_prompt
        seen["music_override"] = music_override
        return None

    monkeypatch.setattr(pipeline, "write_story", _write_story)
    monkeypatch.setattr(pipeline, "get_background_music", _bgm)

    pipeline.run_pipeline_v1(
        topic="test",
        run_id="prompt-run",
        additional_prompt="make a brain rot content",
        music="none",
    )

    assert seen["story_prompt"] == "make a brain rot content"
    assert seen["music_prompt"] == "make a brain rot content"
    assert seen["music_override"] == "none"
    saved = tmp_path / "prompt-run" / settings.OUTPUT_PATH / "user_prompt.txt"
    assert saved.read_text(encoding="utf-8") == "make a brain rot content"


def test_pipeline_3d_dialogue_mode_skips_ai_image_and_video(wired_pipeline, monkeypatch):
    from aitihasik_katha.cli import build_parser
    from aitihasik_katha.services.dialogue_service import DialogueScript, DialogueSpeaker, DialogueTurn

    parser = build_parser()
    args = parser.parse_args(["run", "--mode", "3d", "--format", "banter"])
    assert args.mode == "3d"
    assert args.format == "banter"

    tmp_path, calls = wired_pipeline
    monkeypatch.setattr(settings, "CLIP_MODE", "3d")
    monkeypatch.setattr(settings, "AUTO_PUBLISH", False)

    script = DialogueScript(
        topic="Bikram Sambat",
        story_format="banter",
        language="ne",
        setting_hint="chiya_pasal",
        speakers=[
            DialogueSpeaker(id="a", name="Aarav", role="Host", caption_color="#FFFFFF"),
            DialogueSpeaker(id="b", name="Kiran", role="Friend", caption_color="#FFD166"),
        ],
        turns=[
            DialogueTurn(speaker_id="a", text="हामी ५७ वर्ष अगाडि छौँ।", card_title="२०८३ B.S."),
            DialogueTurn(speaker_id="b", text="साँच्चै हो र?", interrupt=True),
        ],
    )

    monkeypatch.setattr(pipeline, "write_dialogue", lambda **kwargs: script)

    def _fake_dialogue_audio(turns, speakers, audio_dir, output_path, language=None, additional_prompt=None):
        calls.append(("dialogue_audio", len(turns)))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("fake-dialogue-audio")
        return output_path, [
            {"index": 0, "speaker_id": "a", "speaker_name": "Aarav", "caption_color": "#FFFFFF", "text": turns[0].text, "start": 0.0, "end": 1.5, "duration": 1.5, "audio_path": output_path},
            {"index": 1, "speaker_id": "b", "speaker_name": "Kiran", "caption_color": "#FFD166", "text": turns[1].text, "start": 1.55, "end": 3.0, "duration": 1.45, "audio_path": output_path},
        ]

    monkeypatch.setattr(pipeline, "generate_dialogue_audio", _fake_dialogue_audio)
    monkeypatch.setattr(pipeline, "extract_lipsync_tracks", lambda timings, total_duration, fps=30: {"fps": fps, "duration": total_duration, "num_frames": 90, "tracks": {}})
    monkeypatch.setattr(pipeline, "resolve_3d_real_media", lambda turns, rp: {})
    monkeypatch.setattr(pipeline, "build_3d_scene_blueprint", lambda *a, **kw: {"environment": "chiya_pasal", "characters": [], "turns": []})

    def _fake_render_3d(cfg, lipsync, output_mp4, cover_frame_path=None):
        calls.append(("render_3d", output_mp4))
        with open(output_mp4, "w", encoding="utf-8") as f:
            f.write("fake-3d-mp4")
        if cover_frame_path:
            with open(cover_frame_path, "w", encoding="utf-8") as f:
                f.write("fake-3d-cover")
        return output_mp4

    monkeypatch.setattr(pipeline, "render_3d_video", _fake_render_3d)

    res = pipeline.run_pipeline_v1(topic="Bikram Sambat", run_id="mode-3d-test", story_format="banter")
    assert res is not None
    kinds = [c[0] for c in calls]
    assert "dialogue_audio" in kinds
    assert "render_3d" in kinds
    # Must NOT generate per-scene AI images or Veo/Omni clips in 3d mode
    assert "frame" not in kinds
    assert "clip" not in kinds
    out_dir = tmp_path / "mode-3d-test" / settings.OUTPUT_PATH
    for fname in ("dialogue.json", "turn_timings.json", "lipsync_3d.json", "scene_3d.json", "format.txt"):
        assert (out_dir / fname).exists(), fname


def test_pipeline_3d_narrative_mode_uses_storyboard_and_skips_ai_clips(wired_pipeline, monkeypatch):
    tmp_path, calls = wired_pipeline
    monkeypatch.setattr(settings, "CLIP_MODE", "3d")
    monkeypatch.setattr(settings, "STORY_FORMAT", "narrative")
    monkeypatch.setattr(settings, "AUTO_PUBLISH", False)

    def _fake_build_sb(run_path, topic, story, turn_timings, visual_style="realistic", additional_prompt=None):
        calls.append(("build_storyboard", len(turn_timings)))
        scenes_dir = tmp_path / "mode-3d-narrative" / "scenes_3d"
        scenes_dir.mkdir(parents=True, exist_ok=True)
        return {
            "fps": 30,
            "duration": 3.0,
            "palette": {},
            "scenes": [{"index": 0, "start": 0.0, "end": 3.0, "module_url": "/run_scenes/scene_00.js"}],
        }, scenes_dir

    def _fake_render_sb(cfg, scenes_dir, output_mp4, cover_frame_path=None):
        calls.append(("render_storyboard", output_mp4))
        with open(output_mp4, "w", encoding="utf-8") as f:
            f.write("fake-sb-mp4")
        if cover_frame_path:
            with open(cover_frame_path, "w", encoding="utf-8") as f:
                f.write("fake-sb-cover")
        return output_mp4

    monkeypatch.setattr(pipeline, "build_and_verify_3d_storyboard", _fake_build_sb)
    monkeypatch.setattr(pipeline, "render_3d_storyboard_video", _fake_render_sb)
    monkeypatch.setattr(pipeline, "render_3d_video", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("should use storyboard")))

    res = pipeline.run_pipeline_v1(topic="First Car", run_id="mode-3d-narrative", story_format="narrative")
    assert res is not None
    kinds = [c[0] for c in calls]
    assert "build_storyboard" in kinds
    assert "render_storyboard" in kinds
    assert "frame" not in kinds
    assert "clip" not in kinds
    assert (tmp_path / "mode-3d-narrative" / settings.OUTPUT_PATH / "turn_timings.json").exists()


def test_cli_captions_toggle_and_pipeline_respects_show_captions_false(wired_pipeline, monkeypatch):
    from aitihasik_katha.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["run", "--no-captions"]).captions is False
    assert parser.parse_args(["run", "--captions"]).captions is True
    assert parser.parse_args(["run"]).captions is None

    _, calls = wired_pipeline
    monkeypatch.setattr(settings, "SHOW_CAPTIONS", False)
    seen_subs = []

    def _capture_merge(output_path, voice_over, subtitles, clip_filenames, hook_title=None, branding=False,
                       background_music=None):
        seen_subs.append(subtitles)
        calls.append(("merge", tuple(clip_filenames), hook_title))
        return output_path

    monkeypatch.setattr(pipeline, "merge_video_clips", _capture_merge)
    monkeypatch.setattr(pipeline, "get_subtitle", lambda response: [((0.0, 0.5), "one")])
    pipeline.run_pipeline_v1(topic="test", run_id="no-caps-run")

    assert seen_subs == [None]


