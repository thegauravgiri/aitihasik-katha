from functools import lru_cache
import os
from pathlib import Path
import time

import requests
from requests.exceptions import ConnectionError, Timeout

from aitihasik_katha.core.settings import settings
from aitihasik_katha.core.logging import get_logger
from aitihasik_katha.utils.retry import retry


logger = get_logger(__name__)


def _raise_for_http_error(response: requests.Response, prefix: str = "Request failed") -> None:
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        try:
            details = response.json()
        except ValueError:
            details = {"raw": response.text}
        raise RuntimeError(f"{prefix}: {details}") from exc


class InstagramService:
    """Publishes pre-generated media to Instagram.

    Credentials (page access token, user id) are provisioned once via
    instagram_oauth.py, not by this class.
    """

    BASE_URL = "https://graph.facebook.com/v25.0"
    RUPLOAD_BASE_URL = "https://rupload.facebook.com/ig-api-upload/v25.0"

    def __init__(self, user_id: str, page_access_token: str):
        self.user_id = user_id
        self.page_access_token = page_access_token

    @retry(exceptions=(ConnectionError, Timeout), max_attempts=3, delay_seconds=5)
    def _get(self, url: str, params: dict) -> dict:
        """Helper: GET request with error handling."""
        response = requests.get(url, params=params, timeout=30)
        _raise_for_http_error(response)
        logger.debug("Instagram GET %s returned status %s", url, response.status_code)
        return response.json()

    @retry(exceptions=(ConnectionError, Timeout), max_attempts=3, delay_seconds=5)
    def _post(self, url: str, params: dict) -> dict:
        """Helper: POST request with error handling."""
        response = requests.post(url, params=params, timeout=30)
        _raise_for_http_error(response)
        return response.json()

    @retry(exceptions=(ConnectionError, Timeout), max_attempts=3, delay_seconds=5)
    def _post_binary(self, url: str, headers: dict, video_path: str | Path) -> dict:
        """Stream local video bytes to Meta's rupload endpoint with retry."""
        with open(video_path, "rb") as fh:
            response = requests.post(url, headers=headers, data=fh, timeout=300)
        _raise_for_http_error(response, prefix="Resumable upload failed")
        return response.json()

    def create_media_container(self, media_url, caption, media_type="REELS", cover_url=None):
        url = f"{self.BASE_URL}/{self.user_id}/media"
        media_type = media_type.strip().upper()
        reel = {"media_type": "REELS", "video_url": media_url, "caption": caption}
        # A cover image replaces the frame Instagram would otherwise pick from the video.
        reel.update({"cover_url": cover_url} if cover_url else {"thumb_offset": 0})
        media_configs = {
            "IMAGE": {
                "image_url": media_url,
                "caption": caption,
            },
            "REELS": reel,
        }

        if media_type not in media_configs:
            raise ValueError(f"Unsupported media_type: {media_type}")

        params = {
            **media_configs[media_type],
            "access_token": self.page_access_token
        }
        try:
            response = self._post(url, params)
            media_id = response.get("id")
            return media_id
        except RuntimeError as exc:
            logger.error("Failed creating media container: %s", exc)
            return ""

    def create_resumable_media_container(
        self,
        caption: str,
        media_type: str = "REELS",
        cover_url: str | None = None,
        thumb_offset: int | None = 0,
    ) -> tuple[str, str]:
        """Initialize an Instagram Reels container configured for direct binary upload."""
        normalized_type = media_type.strip().upper()
        if normalized_type != "REELS":
            raise ValueError(f"Unsupported resumable media_type: {media_type}")

        params: dict[str, object] = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption,
            "access_token": self.page_access_token,
        }
        if cover_url:
            params["cover_url"] = cover_url
        elif thumb_offset is not None:
            params["thumb_offset"] = int(thumb_offset)

        url = f"{self.BASE_URL}/{self.user_id}/media"
        response = self._post(url, params)
        media_id = response.get("id")
        if not media_id:
            raise RuntimeError(f"Failed creating resumable media container: {response}")
        upload_uri = response.get("uri") or f"{self.RUPLOAD_BASE_URL}/{media_id}"
        return media_id, upload_uri

    def upload_video_bytes(self, upload_uri: str, video_path: str | Path) -> dict:
        """Upload raw local video file bytes to Meta's resumable upload URI."""
        path = Path(video_path)
        if not path.is_file():
            raise FileNotFoundError(f"Video file not found for upload: {path}")
        file_size = os.path.getsize(path)
        if file_size <= 0:
            raise ValueError(f"Video file is empty: {path}")

        headers = {
            "Authorization": f"OAuth {self.page_access_token}",
            "offset": "0",
            "file_size": str(file_size),
            "Content-Type": "application/octet-stream",
        }
        data = self._post_binary(upload_uri, headers, path)
        if data.get("success") is False:
            raise RuntimeError(f"Resumable upload rejected: {data}")
        return data

    def _wait_and_publish(
        self,
        media_container_id: str,
        caption: str,
        max_wait_seconds: int,
        poll_interval_seconds: int,
        raise_on_error: bool = False,
    ) -> dict | None:
        publish_url = f"{self.BASE_URL}/{self.user_id}/media_publish"
        params = {
            "creation_id": media_container_id,
            "access_token": self.page_access_token,
        }

        waited_seconds = 0
        while not self.is_media_ready(media_container_id):
            if waited_seconds >= max_wait_seconds:
                msg = f"Media still not ready after {max_wait_seconds}s, giving up"
                logger.error(msg)
                if raise_on_error:
                    raise RuntimeError(msg)
                return None
            logger.info("Media not ready, retrying in %ss", poll_interval_seconds)
            time.sleep(poll_interval_seconds)
            waited_seconds += poll_interval_seconds

        try:
            response = self._post(publish_url, params)
        except RuntimeError as exc:
            logger.error("Error uploading to Instagram: %s", exc)
            if raise_on_error:
                raise
            return None

        if raise_on_error and (not response or not response.get("id")):
            raise RuntimeError(f"Instagram publish failed: {response}")

        if response:
            logger.info(
                "Post published (id=%s) for caption preview: %s...",
                response.get("id"),
                caption if len(caption) < 50 else caption[:50],
            )
        return response

    def upload_media(
        self,
        media_url,
        caption,
        media_type="REELS",
        max_wait_seconds: int = 900,
        poll_interval_seconds: int = 60,
        cover_url=None,
    ):
        media_container_id = self.create_media_container(
            media_url, caption, media_type, cover_url
        )
        if not media_container_id and cover_url:
            logger.warning("Instagram rejected the cover image; posting with an automatic cover instead")
            media_container_id = self.create_media_container(media_url, caption, media_type)

        if not media_container_id:
            logger.error("Failed to create media container")
            return

        self._wait_and_publish(
            media_container_id, caption, max_wait_seconds, poll_interval_seconds
        )

    def upload_media_bytes(
        self,
        video_path: str | Path,
        caption: str,
        media_type: str = "REELS",
        max_wait_seconds: int = 900,
        poll_interval_seconds: int = 15,
        cover_url: str | None = None,
        thumb_offset: int | None = 0,
    ) -> dict:
        """Publish a local video to Instagram Reels via direct resumable byte upload."""
        try:
            media_container_id, upload_uri = self.create_resumable_media_container(
                caption,
                media_type=media_type,
                cover_url=cover_url,
                thumb_offset=thumb_offset,
            )
        except RuntimeError as exc:
            if not cover_url:
                raise
            logger.warning(
                "Instagram rejected cover_url (%s); retrying with thumb_offset=%s",
                exc,
                thumb_offset,
            )
            media_container_id, upload_uri = self.create_resumable_media_container(
                caption,
                media_type=media_type,
                cover_url=None,
                thumb_offset=thumb_offset,
            )

        file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
        logger.info(
            "Streaming %.2f MB video bytes to %s (container=%s)",
            file_size_mb,
            upload_uri,
            media_container_id,
        )
        self.upload_video_bytes(upload_uri, video_path)
        return self._wait_and_publish(
            media_container_id,
            caption,
            max_wait_seconds=max_wait_seconds,
            poll_interval_seconds=poll_interval_seconds,
            raise_on_error=True,
        )

    def is_media_ready(self, media_container_id: str) -> bool:
        """Check Instagram media container processing status."""
        url = f"{self.BASE_URL}/{media_container_id}"
        params = {
            "access_token": self.page_access_token,
            "fields": "status_code,status",
        }
        data = self._get(url, params)
        if data.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Media upload failed: {data}")
        return data.get("status_code") == "FINISHED"


@lru_cache(maxsize=1)
def get_instagram_service() -> InstagramService:
    settings.require("INSTAGRAM_USER_ID", "INSTAGRAM_PAGE_ACCESS_TOKEN")
    return InstagramService(
        user_id=settings.INSTAGRAM_USER_ID,
        page_access_token=settings.INSTAGRAM_PAGE_ACCESS_TOKEN,
    )