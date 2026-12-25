import json
import os
from pathlib import Path

import pytest

from aitihasik_katha import pipeline
from aitihasik_katha.core.settings import settings
from aitihasik_katha.storage import run_store


class _FakeInstagram:
    def __init__(self, calls, bytes_calls=None, bytes_error=None):
        self._calls = calls
        self._bytes_calls = bytes_calls if bytes_calls is not None else []
        self._bytes_error = bytes_error

    def upload_media(self, media_url, caption, media_type, cover_url=None):
        self._calls.append((media_url, caption, media_type, cover_url))

    def upload_media_bytes(self, video_path, caption, media_type="REELS", thumb_offset=0):
        if self._bytes_error is not None:
            raise self._bytes_error
        self._bytes_calls.append((video_path, caption, media_type, thumb_offset))
        return {"id": "ig-post-bytes-1"}


def _make_completed_run(tmp_path, run_id, seed_registry=True):
    run_path = os.path.join(str(tmp_path), run_id)
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    output_dir.mkdir(parents=True)
    (output_dir / "story.txt").write_text("a story", encoding="utf-8")
    video_path = output_dir / "final_video.mp4"
    video_path.write_text("fake video bytes", encoding="utf-8")

    if seed_registry:
        run_store.upsert_run(
            run_id, status="video_ready", video_ready=True, final_video_path=str(video_path)
        )
    return run_path


@pytest.fixture
def wired_publish(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "RUNS_PATH", str(tmp_path))
    monkeypatch.setattr(settings, "INSTAGRAM_UPLOAD_MODE", "gcs")
    monkeypatch.setattr(settings, "BUCKET", "test-bucket")

    calls = {"caption": 0, "gcs_upload": 0, "instagram": [], "instagram_bytes": []}

    def _generate_caption(story):
        calls["caption"] += 1
        return "a caption"

    def _upload_folder_to_gcs(bucket, src, dst):
        calls["gcs_upload"] += 1
        return "https://example.com/"

    monkeypatch.setattr(pipeline, "generate_caption", _generate_caption)
    monkeypatch.setattr(pipeline, "upload_folder_to_gcs", _upload_folder_to_gcs)
    monkeypatch.setattr(
        pipeline,
        "get_instagram_service",
        lambda: _FakeInstagram(calls["instagram"], calls["instagram_bytes"]),
    )

    return tmp_path, calls


def test_publish_run_uploads_and_records_state(wired_publish):
    tmp_path, calls = wired_publish
    _make_completed_run(tmp_path, "run-a")

    pipeline.publish_run("run-a")

    assert calls["caption"] == 1
    assert calls["gcs_upload"] == 1
    assert len(calls["instagram"]) == 1

    record = run_store.get_run("run-a")
    assert record.instagram_uploaded is True
    assert record.media_uri == "https://example.com/output/final_video.mp4"


def test_publish_run_reuses_existing_caption_and_upload_on_retry(wired_publish):
    tmp_path, calls = wired_publish
    _make_completed_run(tmp_path, "run-b")

    pipeline.publish_run("run-b")
    calls["instagram"].clear()

    # Simulate retrying a publish (e.g. after a transient Instagram failure):
    # caption + GCS upload should not be redone.
    pipeline.publish_run("run-b")

    assert calls["caption"] == 1
    assert calls["gcs_upload"] == 1
    assert len(calls["instagram"]) == 1


def test_publish_run_raises_if_video_missing(wired_publish):
    tmp_path, _ = wired_publish
    run_path = Path(str(tmp_path)) / "run-missing" / settings.OUTPUT_PATH
    run_path.mkdir(parents=True)

    with pytest.raises(RuntimeError):
        pipeline.publish_run("run-missing")


def test_publish_run_registers_untracked_run_on_first_publish(wired_publish):
    tmp_path, calls = wired_publish
    _make_completed_run(tmp_path, "not-in-registry-yet", seed_registry=False)

    assert run_store.get_run("not-in-registry-yet") is None

    pipeline.publish_run("not-in-registry-yet")

    assert len(calls["instagram"]) == 1
    assert run_store.get_run("not-in-registry-yet").instagram_uploaded is True


def test_publish_all_pending_only_publishes_ready_unpublished_runs(wired_publish):
    tmp_path, calls = wired_publish
    _make_completed_run(tmp_path, "ready-1")
    _make_completed_run(tmp_path, "ready-2")
    _make_completed_run(tmp_path, "already-done")
    run_store.upsert_run("already-done", status="published", instagram_uploaded=True)

    published = pipeline.publish_all_pending()

    assert sorted(published) == ["ready-1", "ready-2"]
    assert len(calls["instagram"]) == 2


def test_publish_run_posts_the_cover_image_when_there_is_one(wired_publish, monkeypatch):
    tmp_path, calls = wired_publish
    run_path = _make_completed_run(tmp_path, "run-cover")
    (Path(run_path) / settings.OUTPUT_PATH / "cover.jpg").write_bytes(b"jpeg")
    uploaded = []
    monkeypatch.setattr(
        pipeline, "upload_file_to_gcs", lambda bucket, src, dst: uploaded.append(dst) or "https://example.com/cover.jpg"
    )

    pipeline.publish_run("run-cover")

    assert calls["instagram"][0][3] == "https://example.com/cover.jpg"
    assert uploaded == [os.path.join(run_path, settings.OUTPUT_PATH, "cover.jpg")]


def test_publish_run_still_posts_when_the_cover_cannot_be_uploaded(wired_publish, monkeypatch):
    tmp_path, calls = wired_publish
    run_path = _make_completed_run(tmp_path, "run-cover-fail")
    (Path(run_path) / settings.OUTPUT_PATH / "cover.jpg").write_bytes(b"jpeg")

    def _broken(bucket, src, dst):
        raise OSError("network down")

    monkeypatch.setattr(pipeline, "upload_file_to_gcs", _broken)

    pipeline.publish_run("run-cover-fail")

    assert calls["instagram"][0][3] is None


def test_publish_run_resumable_mode_skips_gcs_and_uses_thumb_offset(wired_publish, monkeypatch):
    tmp_path, calls = wired_publish
    monkeypatch.setattr(settings, "INSTAGRAM_UPLOAD_MODE", "resumable")
    monkeypatch.setattr(settings, "BUCKET", "unused-bucket")
    gcs_cover_calls = []
    monkeypatch.setattr(pipeline, "upload_file_to_gcs", lambda *a, **kw: gcs_cover_calls.append(a))

    run_path = _make_completed_run(tmp_path, "run-resumable")
    out_dir = Path(run_path) / settings.OUTPUT_PATH
    (out_dir / "cover.json").write_text(json.dumps({"scene": 2}), encoding="utf-8")
    (out_dir / "turn_timings.json").write_text(
        json.dumps([{"start": 0.0, "end": 4.0}, {"start": 10.0, "end": 14.0}]),
        encoding="utf-8",
    )

    pipeline.publish_run("run-resumable")

    assert calls["gcs_upload"] == 0
    assert gcs_cover_calls == []
    assert calls["instagram"] == []
    assert len(calls["instagram_bytes"]) == 1
    video_path, caption, media_type, thumb_offset = calls["instagram_bytes"][0]
    assert video_path == os.path.join(run_path, settings.OUTPUT_PATH, "final_video.mp4")
    assert caption == "a caption"
    assert media_type == "REELS"
    assert thumb_offset == 12000
    assert run_store.get_run("run-resumable").instagram_uploaded is True


def test_publish_run_resumable_failure_does_not_mark_published(wired_publish, monkeypatch):
    tmp_path, _ = wired_publish
    monkeypatch.setattr(settings, "INSTAGRAM_UPLOAD_MODE", "resumable")
    _make_completed_run(tmp_path, "run-resumable-fail")
    monkeypatch.setattr(
        pipeline,
        "get_instagram_service",
        lambda: _FakeInstagram([], bytes_error=RuntimeError("rupload failed")),
    )

    with pytest.raises(RuntimeError, match="rupload failed"):
        pipeline.publish_run("run-resumable-fail")

    assert run_store.get_run("run-resumable-fail").instagram_uploaded is False


def test_publish_run_resumable_bakes_cover_jpg_at_t0_and_cleans_temp_file(wired_publish, monkeypatch):
    tmp_path, calls = wired_publish
    monkeypatch.setattr(settings, "INSTAGRAM_UPLOAD_MODE", "resumable")
    run_path = _make_completed_run(tmp_path, "run-resumable-cover")
    out_dir = Path(run_path) / settings.OUTPUT_PATH
    cover_path = out_dir / "cover.jpg"
    cover_path.write_bytes(b"fake-cover-jpg")

    prepended = []

    def _fake_prepend(video_path, c_path, output_path):
        prepended.append((video_path, c_path, output_path))
        Path(output_path).write_bytes(b"video-with-cover")
        return str(output_path)

    monkeypatch.setattr(pipeline, "prepend_cover_frame", _fake_prepend)

    pipeline.publish_run("run-resumable-cover")

    assert len(prepended) == 1
    assert prepended[0][1] == str(cover_path)
    video_path, _, _, thumb_offset = calls["instagram_bytes"][0]
    assert video_path == str(out_dir / ".upload_with_cover.mp4")
    assert thumb_offset is None
    assert not (out_dir / ".upload_with_cover.mp4").exists()
    assert run_store.get_run("run-resumable-cover").instagram_uploaded is True
