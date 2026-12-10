import base64
import functools
import http.server
import math
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from ..core.logging import get_logger
from ..core.settings import settings


logger = get_logger(__name__)

RENDERER_DIR = Path(__file__).resolve().parent.parent / "renderer_3d"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".css": "text/css",
        ".html": "text/html",
    }

    def log_message(self, format, *args):  # noqa: A002
        return


class _LocalAssetServer:
    def __init__(self, directory: Path):
        self.directory = str(directory)
        self._server = None
        self._thread = None
        self.port = 0

    def __enter__(self):
        handler = functools.partial(_QuietHandler, directory=self.directory)
        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def _pick_cover_timestamp(scene_config: dict, duration: float) -> float:
    turns = scene_config.get("turns") or []
    for turn in turns:
        if turn.get("camera") in ("two_shot", "orbit_reveal"):
            start = float(turn.get("start", 0.0))
            end = float(turn.get("end", start + 1.0))
            return min(duration * 0.9, (start + end) * 0.5)
    return min(max(0.1, duration * 0.2), 1.2)


def _launch_chrome(playwright):
    args = ["--use-gl=angle", "--use-angle=metal", "--enable-webgl", "--ignore-gpu-blocklist"]
    try:
        return playwright.chromium.launch(channel="chrome", headless=True, args=args)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not launch system Chrome channel (%s); falling back to bundled Chromium", exc)
        return playwright.chromium.launch(headless=True, args=args)


def render_3d_video(
    scene_config: dict,
    lipsync_data: dict,
    output_mp4: str,
    cover_frame_path: str | None = None,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
) -> str:
    """Render Three.js 3D scene frame-by-frame via headless Metal Chrome and pipe directly to ffmpeg."""
    w = int(width or settings.RENDER_3D_WIDTH)
    h = int(height or settings.RENDER_3D_HEIGHT)
    target_fps = int(fps or lipsync_data.get("fps") or settings.RENDER_3D_FPS)
    duration = max(0.1, float(lipsync_data.get("duration") or 1.0))
    total_frames = max(1, int(math.ceil(duration * target_fps)))

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary is required for 3D video rendering but was not found in PATH")

    Path(output_mp4).parent.mkdir(parents=True, exist_ok=True)
    if cover_frame_path:
        Path(cover_frame_path).parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-r",
        str(target_fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-preset",
        "fast",
        "-movflags",
        "+faststart",
        output_mp4,
    ]

    cover_t = _pick_cover_timestamp(scene_config, duration)

    with _LocalAssetServer(RENDERER_DIR) as server, tempfile.TemporaryFile() as stderr_file:
        url = f"http://127.0.0.1:{server.port}/studio.html"
        with sync_playwright() as p:
            browser = _launch_chrome(p)
            proc = None
            try:
                page = browser.new_page(viewport={"width": w, "height": h})
                console_errors: list[str] = []
                page.on(
                    "pageerror",
                    lambda err: console_errors.append(str(err)),
                )
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_function("() => typeof window.initStudio === 'function'", timeout=15000)

                init_res = page.evaluate(
                    "([s, l, w, h]) => window.initStudio(s, l, w, h)",
                    [scene_config, lipsync_data, w, h],
                )
                if not init_res or not init_res.get("ready"):
                    raise RuntimeError(f"Three.js studio failed to initialize: {init_res!r} ({console_errors})")

                if cover_frame_path:
                    cover_data_url = page.evaluate(
                        """(t) => {
                            window.renderAtTime(t);
                            return document.getElementById('studio-canvas').toDataURL('image/png');
                        }""",
                        cover_t,
                    )
                    _, b64 = cover_data_url.split(",", 1)
                    Path(cover_frame_path).write_bytes(base64.b64decode(b64))

                proc = subprocess.Popen(
                    ffmpeg_cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                )
                assert proc.stdin is not None

                render_batch_js = """([startIdx, count, fps]) => {
                    const canvas = document.getElementById('studio-canvas');
                    const out = [];
                    for (let k = 0; k < count; k++) {
                        const t = (startIdx + k) / fps;
                        window.renderAtTime(t);
                        out.push(canvas.toDataURL('image/jpeg', 0.92).split(',')[1]);
                    }
                    return out;
                }"""

                batch_size = 15
                for start_idx in range(0, total_frames, batch_size):
                    count = min(batch_size, total_frames - start_idx)
                    frames_b64 = page.evaluate(render_batch_js, [start_idx, count, target_fps])
                    for frame_b64 in frames_b64:
                        proc.stdin.write(base64.b64decode(frame_b64))
                    done = min(total_frames, start_idx + count)
                    if done % 300 == 0 or done == total_frames:
                        logger.info("3D render progress: %d/%d frames", done, total_frames)

                proc.stdin.close()
                proc.stdin = None
                rc = proc.wait(timeout=120)
                if rc != 0:
                    stderr_file.seek(0)
                    stderr_out = stderr_file.read().decode("utf-8", errors="ignore")
                    raise RuntimeError(f"ffmpeg 3D encode exited with code {rc}: {stderr_out[-400:]}")
                if console_errors:
                    logger.warning("3D studio reported page warnings: %s", "; ".join(console_errors[:5]))
            finally:
                if proc is not None and proc.poll() is None:
                    if proc.stdin:
                        try:
                            proc.stdin.close()
                        except Exception:
                            pass
                    proc.kill()
                browser.close()

    if not os.path.exists(output_mp4) or os.path.getsize(output_mp4) == 0:
        raise RuntimeError(f"3D renderer did not produce a valid video at {output_mp4}")

    logger.info("Rendered 3D video %s (%d frames @ %dfps)", output_mp4, total_frames, target_fps)
    return output_mp4
