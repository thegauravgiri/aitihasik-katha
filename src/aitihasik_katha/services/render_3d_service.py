import base64
import functools
import http.server
import io
import math
import os
import posixpath
import shutil
import socketserver
import subprocess
import tempfile
import threading
import urllib.parse
from pathlib import Path

import numpy as np
from PIL import Image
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

    def __init__(self, *args, extra_mounts: dict[str, Path] | None = None, **kwargs):
        self._extra_mounts = extra_mounts or {}
        super().__init__(*args, **kwargs)

    def translate_path(self, path: str) -> str:
        clean_path = posixpath.normpath(urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0]))
        for prefix, target_dir in self._extra_mounts.items():
            norm_prefix = "/" + prefix.strip("/")
            if clean_path == norm_prefix or clean_path.startswith(norm_prefix + "/"):
                rel = clean_path[len(norm_prefix) :].lstrip("/")
                base = Path(target_dir).resolve()
                resolved = (base / rel).resolve()
                if resolved == base or base in resolved.parents:
                    return str(resolved)
                return str(base / "__forbidden__")
        return super().translate_path(path)

    def log_message(self, format, *args):  # noqa: A002
        return


class _LocalAssetServer:
    def __init__(self, directory: Path, extra_mounts: dict[str, str | Path] | None = None):
        self.directory = str(directory)
        self.extra_mounts = {k: Path(v) for k, v in (extra_mounts or {}).items()}
        self._server = None
        self._thread = None
        self.port = 0

    def __enter__(self):
        handler = functools.partial(_QuietHandler, directory=self.directory, extra_mounts=self.extra_mounts)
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


def _decode_jpeg_stats(frames_b64: list[str]) -> tuple[float, float, float, bytes | None]:
    """Compute (min_std, mean_luma, max_motion_diff, midpoint_jpeg_bytes) across probe frames."""
    arrays: list[np.ndarray] = []
    mid_bytes: bytes | None = None
    for idx, b64 in enumerate(frames_b64):
        raw = base64.b64decode(b64)
        if idx == len(frames_b64) // 2:
            mid_bytes = raw
        arr = np.array(Image.open(io.BytesIO(raw)).convert("RGB"), dtype=np.float32)
        arrays.append(arr)
    if not arrays:
        return 0.0, 0.0, 0.0, None
    stds = [float(np.std(a)) for a in arrays]
    means = [float(np.mean(a)) for a in arrays]
    diffs = [float(np.mean(np.abs(arrays[i] - arrays[i - 1]))) for i in range(1, len(arrays))]
    return min(stds), float(np.mean(means)), (max(diffs) if diffs else 0.0), mid_bytes


def probe_3d_storyboard_scenes(
    scene_entries: list[dict],
    scenes_dir: str | Path | None = None,
    palette: dict | None = None,
    width: int = 360,
    height: int = 640,
    style_bible: dict | None = None,
) -> dict[int, dict]:
    """Run each scene in headless Metal Chrome at 3 progress points and verify motion + zero collisions."""
    if not scene_entries:
        return {}

    results: dict[int, dict] = {}
    extra_mounts = {"/run_scenes/": Path(scenes_dir)} if scenes_dir else None
    with _LocalAssetServer(RENDERER_DIR, extra_mounts=extra_mounts) as server:
        url = f"http://127.0.0.1:{server.port}/storyboard.html"
        with sync_playwright() as p:
            browser = _launch_chrome(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height})
                console_errors: list[str] = []
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_function("() => typeof window.probeScene === 'function'", timeout=15000)

                for entry in scene_entries:
                    idx = int(entry["index"])
                    filename = entry.get("module_file") or f"scene_{idx:02d}.js"
                    mod_url = entry.get("module_url") or f"/run_scenes/{filename}"
                    dur = float(entry.get("duration") or max(0.5, float(entry.get("end", 4.0)) - float(entry.get("start", 0.0))))
                    meta = {
                        **entry,
                        "duration": dur,
                        "palette": palette or entry.get("palette") or {},
                        "style_bible": style_bible or entry.get("style_bible") or {},
                    }
                    console_errors.clear()
                    res = page.evaluate(
                        "([u, m, w, h]) => window.probeScene(u, m, w, h)",
                        [mod_url, meta, width, height],
                    )
                    if not res or not res.get("ok"):
                        err = (res or {}).get("error") or ("; ".join(console_errors) if console_errors else "unknown probe error")
                        results[idx] = {
                            "ok": False,
                            "error": str(err)[:500],
                            "collisions": list((res or {}).get("collisions") or []),
                            "std_min": 0.0,
                            "mean": 0.0,
                            "motion_diff": 0.0,
                            "mid_frame_bytes": None,
                        }
                        continue

                    std_min, mean_val, motion_diff, mid_bytes = _decode_jpeg_stats(res.get("frames_b64") or [])
                    issues: list[str] = []
                    if std_min <= 14.0:
                        issues.append(f"frame appears blank/flat (std={std_min:.1f})")
                    if mean_val < 12.0 or mean_val > 246.0:
                        issues.append(f"bad exposure (mean={mean_val:.1f})")
                    if motion_diff < 0.8:
                        issues.append(f"scene appears static/frozen across duration (diff={motion_diff:.2f})")

                    results[idx] = {
                        "ok": len(issues) == 0,
                        "error": "; ".join(issues) if issues else None,
                        "collisions": [],
                        "std_min": round(std_min, 2),
                        "mean": round(mean_val, 2),
                        "motion_diff": round(motion_diff, 2),
                        "mid_frame_bytes": mid_bytes,
                    }
            finally:
                browser.close()
    return results


def _pick_storyboard_cover_timestamp(storyboard_config: dict, duration: float) -> float:
    scenes = storyboard_config.get("scenes") or []
    for s in scenes:
        if s.get("hero_cover"):
            start = float(s.get("start", 0.0))
            end = float(s.get("end", start + 1.0))
            return min(duration * 0.9, (start + end) * 0.5)
    if len(scenes) > 1:
        s = scenes[1]
        return min(duration * 0.9, (float(s.get("start", 0.0)) + float(s.get("end", 2.0))) * 0.5)
    if scenes:
        s = scenes[0]
        return min(duration * 0.9, (float(s.get("start", 0.0)) + float(s.get("end", 2.0))) * 0.5)
    return min(max(0.2, duration * 0.2), 1.5)


def render_3d_storyboard_video(
    storyboard_config: dict,
    scenes_dir: str | Path,
    output_mp4: str,
    cover_frame_path: str | None = None,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
) -> str:
    """Render multi-scene Three.js 3D storyboard at 30fps via headless Metal Chrome + ffmpeg."""
    w = int(width or settings.RENDER_3D_WIDTH)
    h = int(height or settings.RENDER_3D_HEIGHT)
    target_fps = int(fps or storyboard_config.get("fps") or settings.RENDER_3D_FPS)
    duration = max(0.5, float(storyboard_config.get("duration") or 1.0))
    total_frames = max(1, int(math.ceil(duration * target_fps)))

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary is required for 3D storyboard rendering but was not found in PATH")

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

    cover_t = _pick_storyboard_cover_timestamp(storyboard_config, duration)
    extra_mounts = {"/run_scenes/": Path(scenes_dir)} if scenes_dir else None

    with _LocalAssetServer(RENDERER_DIR, extra_mounts=extra_mounts) as server, tempfile.TemporaryFile() as stderr_file:
        url = f"http://127.0.0.1:{server.port}/storyboard.html"
        with sync_playwright() as p:
            browser = _launch_chrome(p)
            proc = None
            try:
                page = browser.new_page(viewport={"width": w, "height": h})
                console_errors: list[str] = []
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_function("() => typeof window.initStoryboard === 'function'", timeout=15000)

                init_res = page.evaluate(
                    "([cfg, w, h]) => window.initStoryboard(cfg, w, h)",
                    [storyboard_config, w, h],
                )
                if not init_res or not init_res.get("ready"):
                    raise RuntimeError(f"Three.js storyboard failed to initialize: {init_res!r} ({console_errors})")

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
                        logger.info("3D storyboard render progress: %d/%d frames", done, total_frames)

                proc.stdin.close()
                proc.stdin = None
                rc = proc.wait(timeout=120)
                if rc != 0:
                    stderr_file.seek(0)
                    stderr_out = stderr_file.read().decode("utf-8", errors="ignore")
                    raise RuntimeError(f"ffmpeg 3D storyboard encode exited with code {rc}: {stderr_out[-400:]}")
                if console_errors:
                    logger.warning("3D storyboard page warnings: %s", "; ".join(console_errors[:5]))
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
        raise RuntimeError(f"3D storyboard renderer did not produce a valid video at {output_mp4}")

    logger.info("Rendered 3D storyboard video %s (%d frames @ %dfps)", output_mp4, total_frames, target_fps)
    return output_mp4
