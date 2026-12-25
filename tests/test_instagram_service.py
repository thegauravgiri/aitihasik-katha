import pytest

from aitihasik_katha.services.instagram_service import InstagramService


class _Recorder(InstagramService):
    def __init__(self, replies, binary_replies=None):
        super().__init__("user-1", "token")
        self.posts = []
        self.binary_posts = []
        self._replies = list(replies)
        self._binary_replies = list(binary_replies or [])

    def _post(self, url, params):
        self.posts.append(params)
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def _post_binary(self, url, headers, video_path):
        payload = open(video_path, "rb").read()
        self.binary_posts.append((url, headers, payload))
        reply = self._binary_replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_reel_with_a_cover_sends_cover_url_instead_of_a_frame_offset():
    service = _Recorder([{"id": "c1"}])

    assert service.create_media_container("https://v/x.mp4", "cap", "REELS", cover_url="https://v/cover.jpg") == "c1"

    params = service.posts[0]
    assert params["cover_url"] == "https://v/cover.jpg"
    assert "thumb_offset" not in params


def test_reel_without_a_cover_lets_instagram_pick_the_first_frame():
    service = _Recorder([{"id": "c1"}])

    service.create_media_container("https://v/x.mp4", "cap", "REELS")

    assert service.posts[0]["thumb_offset"] == 0
    assert "cover_url" not in service.posts[0]


def test_a_rejected_cover_is_retried_without_it(monkeypatch):
    service = _Recorder([RuntimeError("bad cover"), {"id": "c2"}, {"id": "published"}])
    monkeypatch.setattr(service, "is_media_ready", lambda container_id: True)

    service.upload_media("https://v/x.mp4", "cap", "REELS", cover_url="https://v/cover.jpg")

    assert "cover_url" in service.posts[0]
    assert "cover_url" not in service.posts[1]
    assert service.posts[2]["creation_id"] == "c2"


def test_resumable_container_sends_upload_type_and_returns_uri():
    service = _Recorder([{"id": "c-res", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/c-res"}])

    media_id, uri = service.create_resumable_media_container("cap", thumb_offset=32000)

    assert media_id == "c-res"
    assert uri == "https://rupload.facebook.com/ig-api-upload/v25.0/c-res"
    params = service.posts[0]
    assert params["media_type"] == "REELS"
    assert params["upload_type"] == "resumable"
    assert params["thumb_offset"] == 32000


def test_resumable_container_falls_back_to_default_rupload_uri():
    service = _Recorder([{"id": "c-fallback"}])

    media_id, uri = service.create_resumable_media_container("cap")

    assert media_id == "c-fallback"
    assert uri == "https://rupload.facebook.com/ig-api-upload/v25.0/c-fallback"


def test_upload_video_bytes_streams_file_with_oauth_headers(tmp_path):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"mp4-binary-payload")
    service = _Recorder([], binary_replies=[{"success": True}])

    reply = service.upload_video_bytes("https://rupload.facebook.com/ig-api-upload/v25.0/c1", video)

    assert reply == {"success": True}
    url, headers, payload = service.binary_posts[0]
    assert url == "https://rupload.facebook.com/ig-api-upload/v25.0/c1"
    assert headers["Authorization"] == "OAuth token"
    assert headers["offset"] == "0"
    assert headers["file_size"] == str(len(b"mp4-binary-payload"))
    assert headers["Content-Type"] == "application/octet-stream"
    assert payload == b"mp4-binary-payload"


def test_upload_media_bytes_runs_full_resumable_flow(tmp_path, monkeypatch):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"video-bytes")
    service = _Recorder(
        [{"id": "c1", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/c1"}, {"id": "ig-post-99"}],
        binary_replies=[{"success": True}],
    )
    monkeypatch.setattr(service, "is_media_ready", lambda container_id: True)

    result = service.upload_media_bytes(video, "cap", thumb_offset=5000)

    assert result == {"id": "ig-post-99"}
    assert service.posts[0]["upload_type"] == "resumable"
    assert service.posts[0]["thumb_offset"] == 5000
    assert service.binary_posts[0][2] == b"video-bytes"
    assert service.posts[1]["creation_id"] == "c1"


def test_upload_media_bytes_raises_on_rejected_binary_or_timeout(tmp_path, monkeypatch):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"video-bytes")

    rejected = _Recorder(
        [{"id": "c1", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/c1"}],
        binary_replies=[{"success": False, "debug_info": {"message": "bad chunk"}}],
    )
    with pytest.raises(RuntimeError, match="Resumable upload rejected"):
        rejected.upload_media_bytes(video, "cap")

    timed_out = _Recorder(
        [{"id": "c2", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/c2"}],
        binary_replies=[{"success": True}],
    )
    monkeypatch.setattr(timed_out, "is_media_ready", lambda container_id: False)
    with pytest.raises(RuntimeError, match="Media still not ready"):
        timed_out.upload_media_bytes(video, "cap", max_wait_seconds=0)


def test_is_media_ready_raises_on_error_or_expired(monkeypatch):
    service = InstagramService("user-1", "token")
    monkeypatch.setattr(service, "_get", lambda url, params: {"status_code": "EXPIRED", "status": "Expired"})

    with pytest.raises(RuntimeError, match="Media upload failed"):
        service.is_media_ready("c1")
