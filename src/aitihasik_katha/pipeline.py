import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path
from urllib.parse import urljoin

from .core.logging import get_logger
from .core.settings import ensure_directories, settings
from .services.audio_service import (
    build_dialogue_subtitles,
    generate_audio,
    generate_dialogue_audio,
    get_audio_duration,
)
from .services.caption_service import generate_caption
from .services.character_service import (
    build_character_sheet,
    build_frame_prompt,
    build_scene_prompt,
    plan_scenes,
)
from .services.dialogue_service import DialogueScript, write_dialogue
from .services.director_3d_service import build_3d_scene_blueprint, resolve_3d_real_media
from .services.image_service import generate_scene_frame
from .services.real_media_service import find_real_media
from .services.instagram_service import get_instagram_service
from .services.lipsync_service import extract_lipsync_tracks, extract_single_speaker_lipsync
from .services.music_service import get_background_music
from .services.qa_3d_service import verify_3d_video_output
from .services.reference_service import resolve_reference
from .services.render_3d_service import render_3d_storyboard_video, render_3d_video
from .services.storyboard_3d_service import build_and_verify_3d_storyboard
from .services.video_generation_service import VideoBlockedError, clip_duration, generate_scene_clip
from .services.scene_timing import Subtitle, compute_scene_durations, split_into_scenes
from .services.story_service import write_story
from .services.subtitle_service import align_subtitles_to_script, generate_transcription, get_subtitle
from .services.thumbnail_service import plan_cover, render_cover
from .services.video_service import (
    MOTIONS,
    animate_still,
    fit_clip_to_duration,
    merge_video_clips,
    prepend_cover_frame,
    real_video_clip,
)
from .storage import run_store
from .utils.gcs import upload_file_to_gcs, upload_folder_to_gcs
from .utils.nepali import expand_nepali_abbreviations, nepali_punctuation
from .core.visual_styles import get_style


logger = get_logger(__name__)


def _run_path(run_id: str) -> str:
    return os.path.join(settings.RUNS_PATH, run_id)


def _generate_story_stage(
    run_path: str,
    topic: str | None,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    story_path = Path(run_path) / settings.OUTPUT_PATH / "story.txt"
    if story_path.exists():
        logger.info("Reusing existing story at %s", story_path)
        return story_path.read_text(encoding="utf-8")

    try:
        story = write_story(topic=topic, language=language, additional_prompt=additional_prompt)
    except TypeError:
        try:
            story = write_story(topic=topic, language=language)
        except TypeError:
            story = write_story(topic=topic)

    logger.info("Story written (%d words)", len(story.text.split()))
    story_path.write_text(story.text, encoding="utf-8")
    output_dir = story_path.parent
    if story.research_brief:
        (output_dir / "research.md").write_text(story.research_brief, encoding="utf-8")
    (output_dir / "sources.json").write_text(json.dumps(story.sources, ensure_ascii=False, indent=2), encoding="utf-8")
    if story.plan:
        (output_dir / "script_plan.json").write_text(json.dumps(story.plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return story.text


def _generate_audio_stage(
    story: str,
    run_path: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> tuple[str, timedelta, list[Subtitle]]:
    lang = (language or settings.LANGUAGE or "ne").lower()
    if lang in ("ne", "hi"):
        story = expand_nepali_abbreviations(story)
    audio_output_filepath = os.path.join(run_path, settings.AUDIO_PATH, "story.mp3")
    if os.path.exists(audio_output_filepath):
        logger.info("Reusing existing audio at %s", audio_output_filepath)
    else:
        try:
            generate_audio(story, audio_output_filepath, language=lang, additional_prompt=additional_prompt)
        except TypeError:
            try:
                generate_audio(story, audio_output_filepath, language=lang)
            except TypeError:
                generate_audio(story, audio_output_filepath)

    total_audio_duration = get_audio_duration(audio_output_filepath)
    subs_path = Path(run_path) / settings.OUTPUT_PATH / "subtitles.json"
    if subs_path.exists():
        logger.info("Reusing existing subtitles at %s", subs_path)
        raw_subs = json.loads(subs_path.read_text(encoding="utf-8"))
        subtitles = [
            ((float(item[0][0]), float(item[0][1])), nepali_punctuation(item[1]) if lang in ("ne", "hi") else item[1])
            for item in raw_subs
        ]
    else:
        phrase_hints = list(dict.fromkeys(w.strip("।?!,.;:\"'()") for w in story.split() if len(w.strip("।?!,.;:\"'()")) > 1))
        try:
            transcription = generate_transcription(audio_output_filepath, phrase_hints=phrase_hints, language=lang)
        except TypeError:
            try:
                transcription = generate_transcription(audio_output_filepath, phrase_hints=phrase_hints)
            except TypeError:
                transcription = generate_transcription(audio_output_filepath)
        subtitles = get_subtitle(transcription)
        if story and subtitles:
            subtitles = align_subtitles_to_script(subtitles, story, language=lang)
        subs_path.parent.mkdir(parents=True, exist_ok=True)
        subs_path.write_text(json.dumps(subtitles, ensure_ascii=False, indent=2), encoding="utf-8")
    return audio_output_filepath, total_audio_duration, subtitles


def _scene_worker_count(scene_count: int) -> int:
    return max(1, min(scene_count, settings.MAX_PARALLEL_SCENES))


def _tag_dialogue_subtitles(subtitles: list[Subtitle], turn_timings: list[dict]) -> list:
    """Attach each word's active speaker caption color based on stitched turn start/end windows."""
    if not subtitles or not turn_timings:
        return list(subtitles or [])
    tagged = []
    for (start, end), text in subtitles:
        mid = 0.5 * (float(start) + float(end))
        color = "#FFFFFF"
        for t in turn_timings:
            if float(t["start"]) - 0.08 <= mid <= float(t["end"]) + 0.08:
                color = t.get("caption_color") or "#FFFFFF"
                break
        tagged.append(((start, end), text, color))
    return tagged


def _generate_dialogue_stage(
    run_path: str,
    topic: str | None,
    story_format: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> tuple[str, DialogueScript]:
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    dialogue_path = output_dir / "dialogue.json"
    story_path = output_dir / "story.txt"
    if dialogue_path.exists():
        logger.info("Reusing existing dialogue script at %s", dialogue_path)
        script = DialogueScript.from_dict(json.loads(dialogue_path.read_text(encoding="utf-8")))
        plain = script.to_plain_text()
        if not story_path.exists():
            story_path.write_text(plain, encoding="utf-8")
        return plain, script

    script = write_dialogue(
        topic=topic,
        story_format=story_format,
        language=language,
        additional_prompt=additional_prompt,
    )
    plain = script.to_plain_text()
    story_path.write_text(plain, encoding="utf-8")
    dialogue_path.write_text(json.dumps(script.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    if script.research_brief:
        (output_dir / "research.md").write_text(script.research_brief, encoding="utf-8")
    (output_dir / "sources.json").write_text(json.dumps(script.sources, ensure_ascii=False, indent=2), encoding="utf-8")
    return plain, script


def _generate_dialogue_audio_stage(
    script: DialogueScript,
    run_path: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> tuple[str, timedelta, list, list[dict]]:
    lang = (language or settings.LANGUAGE or "ne").lower()
    audio_dir = Path(run_path) / settings.AUDIO_PATH
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    audio_output_filepath = str(audio_dir / "story.mp3")
    timings_path = output_dir / "turn_timings.json"

    if os.path.exists(audio_output_filepath) and timings_path.exists():
        logger.info("Reusing existing dialogue audio and timings at %s", audio_output_filepath)
        turn_timings = json.loads(timings_path.read_text(encoding="utf-8"))
    else:
        audio_output_filepath, turn_timings = generate_dialogue_audio(
            script.turns,
            script.speakers,
            audio_dir=audio_dir,
            output_path=audio_output_filepath,
            language=lang,
            additional_prompt=additional_prompt,
        )
        timings_path.write_text(json.dumps(turn_timings, ensure_ascii=False, indent=2), encoding="utf-8")

    total_audio_duration = get_audio_duration(audio_output_filepath)
    subs_path = output_dir / "subtitles.json"
    if subs_path.exists():
        logger.info("Reusing existing subtitles at %s", subs_path)
        raw_subs = json.loads(subs_path.read_text(encoding="utf-8"))
        subtitles = [
            (
                (float(item[0][0]), float(item[0][1])),
                nepali_punctuation(item[1]) if lang in ("ne", "hi") else item[1],
                *(item[2:3]),
            )
            for item in raw_subs
        ]
    else:
        subtitles = build_dialogue_subtitles(turn_timings, words_per_chunk=3, language=lang)
        subs_path.parent.mkdir(parents=True, exist_ok=True)
        subs_path.write_text(json.dumps(subtitles, ensure_ascii=False, indent=2), encoding="utf-8")

    return audio_output_filepath, total_audio_duration, subtitles, turn_timings


MAX_REFERENCE_IMAGES = 3
CLIP_MODES = ("image", "mixed", "video", "3d")
STORY_FORMATS = ("narrative", "banter", "dialogue")


MAX_REAL_SHARE = 0.4


def _find_real_media_stage(scenes: list[str], plan: list[dict], run_path: str) -> dict[int, dict]:
    """Real photos and footage for the scenes the planner marked as photographable, keyed by scene
    index. Nothing found, or any failure, simply leaves that scene to a generated shot."""
    path = Path(run_path) / settings.OUTPUT_PATH / "real_media.json"
    if path.exists():
        logger.info("Reusing existing %s", path)
        return {int(idx): item for idx, item in json.loads(path.read_text(encoding="utf-8")).items()}
    if not settings.USE_REAL_MEDIA:
        return {}

    wanted = [idx for idx, entry in enumerate(plan) if entry.get("real_search")]
    wanted = wanted[: max(1, round(len(scenes) * MAX_REAL_SHARE))]

    def _lookup(idx: int):
        try:
            return idx, find_real_media(plan[idx]["real_search"], scenes[idx])
        except Exception as exc:  # noqa: BLE001 - a missing photo must never fail the video
            logger.warning("Real media lookup failed for scene %d (%s): %s", idx, plan[idx]["real_search"], exc)
            return idx, None

    found: dict[int, dict] = {}
    taken: set[str] = set()
    if wanted:
        with ThreadPoolExecutor(max_workers=_scene_worker_count(len(wanted))) as executor:
            for idx, media in sorted(executor.map(_lookup, wanted)):
                if media and media.title not in taken:
                    taken.add(media.title)
                    found[idx] = {"path": media.path, "kind": media.kind, "credit": media.credit, "title": media.title}
    logger.info("Found real media for %d of %d scene(s)", len(found), len(scenes))
    path.write_text(json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
    return found


def _still_of_real_media(item: dict, idx: int, run_path: str) -> str:
    """An image to stand in for the scene (the cover may use it): a photo is itself, a video gives its first frame."""
    if item["kind"] == "image":
        return item["path"]
    from moviepy import VideoFileClip

    still = os.path.join(run_path, settings.IMAGE_PATH, f"real_{idx}.jpg")
    if not os.path.exists(still):
        clip = VideoFileClip(item["path"], audio=False)
        try:
            clip.save_frame(still, t=min(1.0, clip.duration / 2))
        finally:
            clip.close()
    return still


def _clip_kind(idx: int, scene_plan: dict, real: dict | None = None) -> str:
    """"real_image", "real_video", "video" or "image" for a scene under the current CLIP_MODE."""
    if real and idx in real:
        return f"real_{real[idx]['kind']}"
    if settings.CLIP_MODE == "mixed":
        return "video" if idx == 0 or scene_plan.get("clip") == "video" else "image"
    return settings.CLIP_MODE


def _load_or_create_json(path: Path, create):
    if path.exists():
        logger.info("Reusing existing %s", path)
        return json.loads(path.read_text(encoding="utf-8"))
    data = create()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def _generate_visuals_stage(
    story: str,
    scenes: list[str],
    run_path: str,
    visual_style: str | None = None,
    additional_prompt: str | None = None,
) -> tuple[dict, list[dict], list[str], dict[int, dict]]:
    """Decide how every character looks, get one reference image per character,
    plan each scene's shot, and draw each scene's opening frame from those references.

    Every clip is animated from a frame drawn from the same shared references and
    character descriptions, which is what keeps characters consistent across
    independently generated clips. Doesn't depend on audio, so it runs
    alongside `_generate_audio_stage`.
    """
    style_obj = get_style(visual_style or settings.VISUAL_STYLE)
    output_dir = Path(run_path) / settings.OUTPUT_PATH

    def _make_sheet():
        try:
            return build_character_sheet(story, visual_style=style_obj.name, additional_prompt=additional_prompt)
        except TypeError:
            return build_character_sheet(story, visual_style=style_obj.name)

    sheet = _load_or_create_json(output_dir / "characters.json", _make_sheet)
    logger.info(
        "Character sheet (%s): %s",
        style_obj.name,
        ", ".join(c["id"] for c in sheet["characters"]) or "(no recurring characters)",
    )

    def _reference_for(character: dict):
        image_path = os.path.join(run_path, settings.IMAGE_PATH, f"ref_{character['id']}.png")
        return resolve_reference(character, sheet["style"], image_path, visual_style=style_obj.name)

    references = {}
    characters = sheet["characters"]
    if characters:
        with ThreadPoolExecutor(max_workers=_scene_worker_count(len(characters))) as executor:
            futures = {executor.submit(_reference_for, c): c["id"] for c in characters}
            for future in as_completed(futures):
                references[futures[future]] = future.result()

    # A real portrait's appearance wins over the sheet's guess, so prompts and image agree.
    for character in characters:
        if references[character["id"]].description:
            character["description"] = references[character["id"]].description
    credits = [ref.credit for ref in references.values() if ref.credit]
    (output_dir / "references.json").write_text(json.dumps(credits, ensure_ascii=False, indent=2), encoding="utf-8")

    def _make_scene_plan():
        try:
            return plan_scenes(scenes, sheet, additional_prompt=additional_prompt)
        except TypeError:
            return plan_scenes(scenes, sheet)

    plan = _load_or_create_json(output_dir / "scene_plan.json", _make_scene_plan)
    real = _find_real_media_stage(scenes, plan, run_path) if style_obj.allow_real_media else {}
    if real:
        credits += [item["credit"] for item in real.values()]
        (output_dir / "references.json").write_text(json.dumps(credits, ensure_ascii=False, indent=2), encoding="utf-8")

    def _frame_for(idx: int) -> str:
        if idx in real:
            return _still_of_real_media(real[idx], idx, run_path)
        frame_path = os.path.join(run_path, settings.IMAGE_PATH, f"scene_{idx}.png")
        if os.path.exists(frame_path):
            logger.info("Reusing existing scene frame %s", frame_path)
            return frame_path
        reference_paths = [
            references[cid].image_path for cid in plan[idx]["characters"] if cid in references
        ][:MAX_REFERENCE_IMAGES]
        return generate_scene_frame(build_frame_prompt(sheet, plan[idx], visual_style=style_obj.name), reference_paths, frame_path)

    frame_paths: list[str] = [""] * len(scenes)
    with ThreadPoolExecutor(max_workers=_scene_worker_count(len(scenes))) as executor:
        futures = {executor.submit(_frame_for, idx): idx for idx in range(len(scenes))}
        for future in as_completed(futures):
            frame_paths[futures[future]] = future.result()

    return sheet, plan, frame_paths, real


def _generate_clips_stage(
    scenes: list[str],
    sheet: dict,
    plan: list[dict],
    frame_paths: list[str],
    run_path: str,
    subtitles: list[Subtitle],
    total_audio_seconds: float,
    real: dict[int, dict] | None = None,
    visual_style: str | None = None,
    scene_durations: list[float] | None = None,
) -> list[str]:
    """Turn each scene's opening frame into a clip of exactly that scene's narration time:
    animated by VIDEO_MODEL for "video" scenes, a slow camera move over the still for
    "image" scenes (see CLIP_MODE).

    Scenes are generated concurrently; each is independent because consistency
    comes from the shared references rather than from chaining clips together.
    """
    durations = scene_durations or compute_scene_durations(scenes, subtitles, total_audio_seconds)
    clip_paths: list[str] = [""] * len(scenes)
    fallbacks: dict[int, str] = {}

    def _create_one(idx: int) -> str:
        final_path = os.path.join(run_path, settings.VIDEO_PATH, f"video_clip_{idx}.mp4")
        if os.path.exists(final_path):
            logger.info("Reusing existing clip %s", final_path)
            return final_path

        kind = _clip_kind(idx, plan[idx], real)
        if kind == "real_video":
            return real_video_clip(real[idx]["path"], durations[idx], final_path)
        if kind == "real_image":
            return animate_still(real[idx]["path"], durations[idx], final_path, motion=MOTIONS[idx % len(MOTIONS)])
        if kind == "image":
            return animate_still(frame_paths[idx], durations[idx], final_path, motion=MOTIONS[idx % len(MOTIONS)])

        raw_path = os.path.join(run_path, settings.VIDEO_PATH, f"raw_clip_{idx}.mp4")
        if not os.path.exists(raw_path):
            seconds = clip_duration(durations[idx])
            try:
                generate_scene_clip(build_scene_prompt(sheet, plan[idx], seconds, visual_style=visual_style), frame_paths[idx], seconds, raw_path)
            except VideoBlockedError as exc:
                logger.warning("Scene %s was blocked by the video model (%s); using a camera move over the still", idx, exc)
                fallbacks[idx] = str(exc)[:300]
                return animate_still(frame_paths[idx], durations[idx], final_path, motion=MOTIONS[idx % len(MOTIONS)])
        return fit_clip_to_duration(raw_path, durations[idx], final_path)

    with ThreadPoolExecutor(max_workers=_scene_worker_count(len(scenes))) as executor:
        futures = {executor.submit(_create_one, idx): idx for idx in range(len(scenes))}
        for future in as_completed(futures):
            clip_paths[futures[future]] = future.result()

    if fallbacks:
        logger.warning("%d scene(s) used a camera move over the still because the video model blocked them: %s",
                       len(fallbacks), sorted(fallbacks))
        report = Path(run_path) / settings.OUTPUT_PATH / "clip_fallbacks.json"
        report.write_text(json.dumps({str(i): why for i, why in sorted(fallbacks.items())}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    return clip_paths


def _cover_plan_stage(run_path: str, scenes: list[str], additional_prompt: str | None = None) -> dict:
    """The cover's title, highlighted word and source scene (also shown over the video's first seconds)."""
    def _make_cover():
        try:
            return plan_cover(scenes, additional_prompt=additional_prompt)
        except TypeError:
            return plan_cover(scenes)

    return _load_or_create_json(Path(run_path) / settings.OUTPUT_PATH / "cover.json", _make_cover)


def _cover_stage(run_path: str, cover: dict, frame_paths: list[str]) -> str | None:
    """Render the cover image from the chosen scene's frame. A cover problem never fails the run:
    Instagram then picks a frame from the video itself."""
    cover_path = os.path.join(run_path, settings.OUTPUT_PATH, "cover.jpg")
    if os.path.exists(cover_path):
        logger.info("Reusing existing cover %s", cover_path)
        return cover_path
    try:
        return render_cover(frame_paths[cover["scene"]], cover["title"], cover.get("highlight"), cover_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not render the cover image: %s", exc)
        return None


def _assemble_video_stage(
    run_path: str,
    audio_filepath: str,
    subtitles: list[Subtitle],
    clip_filenames: list[str],
    cover: dict | None = None,
    topic: str | None = None,
    story: str | None = None,
    additional_prompt: str | None = None,
    visual_style: str | None = None,
    music: str | None = None,
    transition_style: str | None = None,
) -> str | None:
    final_video_output_filepath = os.path.join(run_path, settings.OUTPUT_PATH, "final_video.mp4")
    plan_path = Path(run_path) / settings.OUTPUT_PATH / "script_plan.json"
    plan = None
    if plan_path.exists():
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not read script_plan.json for music selection: %s", exc)

    bgm_output_path = os.path.join(run_path, settings.AUDIO_PATH, "bgm.mp3")
    try:
        bg_music = get_background_music(
            topic=topic,
            story=story,
            plan=plan,
            output_path=bgm_output_path,
            additional_prompt=additional_prompt,
            visual_style=visual_style,
            music_override=music,
        )
    except TypeError:
        bg_music = get_background_music(topic=topic, story=story, plan=plan)
    merge_kwargs = dict(
        voice_over=audio_filepath,
        subtitles=(subtitles if settings.SHOW_CAPTIONS else None),
        clip_filenames=clip_filenames,
        hook_title=cover,
        branding=True,
        background_music=bg_music,
    )
    if transition_style is not None:
        try:
            return merge_video_clips(
                final_video_output_filepath,
                transition_style=transition_style,
                **merge_kwargs,
            )
        except TypeError:
            pass
    return merge_video_clips(final_video_output_filepath, **merge_kwargs)


def _write_caption(
    run_path: str,
    story: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> str:
    caption_path = Path(run_path) / settings.OUTPUT_PATH / "caption.txt"
    if caption_path.exists():
        logger.info("Reusing existing caption at %s", caption_path)
        return caption_path.read_text(encoding="utf-8")
    logger.info("Generating caption for final video")
    try:
        caption = generate_caption(story, language=language, additional_prompt=additional_prompt)
    except TypeError:
        try:
            caption = generate_caption(story, language=language)
        except TypeError:
            caption = generate_caption(story)
    credits_path = Path(run_path) / settings.OUTPUT_PATH / "references.json"
    credits = json.loads(credits_path.read_text(encoding="utf-8")) if credits_path.exists() else []
    if credits:
        caption += "\n\nPhoto credits:\n" + "\n".join(credits)
    caption_path.write_text(caption, encoding="utf-8")
    return caption


def _upload_cover(run_path: str) -> str | None:
    cover_path = os.path.join(run_path, settings.OUTPUT_PATH, "cover.jpg")
    if not os.path.exists(cover_path):
        return None
    try:
        return upload_file_to_gcs(settings.BUCKET, cover_path, cover_path.replace("\\", "/"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not upload the cover image, posting without it: %s", exc)
        return None


def _resolve_thumb_offset_ms(run_path: str) -> int:
    """Return the midpoint timestamp (ms) of the scene chosen in cover.json, or 0."""
    out_dir = Path(run_path) / settings.OUTPUT_PATH
    cover_path = out_dir / "cover.json"
    timings_path = out_dir / "turn_timings.json"
    if not cover_path.exists() or not timings_path.exists():
        return 0
    try:
        cover = json.loads(cover_path.read_text(encoding="utf-8"))
        timings = json.loads(timings_path.read_text(encoding="utf-8"))
        scene_num = int(cover.get("scene"))
        if scene_num < 1 or scene_num > len(timings):
            return 0
        entry = timings[scene_num - 1]
        start = float(entry["start"])
        end = float(entry["end"])
        return max(0, int(round(((start + end) / 2.0) * 1000)))
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return 0


def _publish_stage(
    run_path: str,
    story: str,
    run_id: str,
    language: str | None = None,
    additional_prompt: str | None = None,
) -> None:
    caption = _write_caption(run_path, story, language=language, additional_prompt=additional_prompt)

    upload_mode = (settings.INSTAGRAM_UPLOAD_MODE or "resumable").strip().lower()
    if upload_mode == "resumable" or not settings.BUCKET:
        video_path = os.path.join(run_path, settings.OUTPUT_PATH, "final_video.mp4")
        cover_path = os.path.join(run_path, settings.OUTPUT_PATH, "cover.jpg")
        temp_cover_video: str | None = None
        upload_video_path = video_path
        thumb_offset: int | None = _resolve_thumb_offset_ms(run_path)

        if os.path.exists(cover_path):
            candidate_tmp = os.path.join(run_path, settings.OUTPUT_PATH, ".upload_with_cover.mp4")
            try:
                upload_video_path = prepend_cover_frame(video_path, cover_path, candidate_tmp)
                temp_cover_video = upload_video_path
                thumb_offset = None
                logger.info("Baked %s into opening frame of temporary upload video", cover_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Could not bake cover into video (%s); falling back to thumb_offset=%sms",
                    exc,
                    thumb_offset,
                )

        logger.info(
            "Uploading local video bytes directly to Instagram (resumable, thumb_offset=%s)",
            thumb_offset,
        )
        try:
            get_instagram_service().upload_media_bytes(
                upload_video_path, caption=caption, media_type="REELS", thumb_offset=thumb_offset
            )
        finally:
            if temp_cover_video and os.path.exists(temp_cover_video):
                os.remove(temp_cover_video)

        run_store.upsert_run(run_id, status="published", instagram_uploaded=True)
        logger.info("Instagram upload complete")
        return

    run_record = run_store.get_run(run_id)
    if run_record and run_record.media_uri:
        media_uri = run_record.media_uri
        logger.info("Reusing previously uploaded media at %s", media_uri)
    else:
        folder_uri = upload_folder_to_gcs(settings.BUCKET, run_path, run_path)
        logger.info("All artifacts uploaded to %s", folder_uri)
        media_uri = urljoin(folder_uri, "output/final_video.mp4")
        run_store.upsert_run(run_id, media_uri=media_uri)
        logger.info("Video uploaded to %s", media_uri)

    logger.info("Uploading media to Instagram")
    get_instagram_service().upload_media(
        media_uri, caption=caption, media_type="REELS", cover_url=_upload_cover(run_path)
    )
    run_store.upsert_run(run_id, status="published", instagram_uploaded=True)
    logger.info("Instagram upload complete")


def _build_narrative_turn_timings(
    scenes: list[str], subtitles: list, audio_filepath: str, total_audio_seconds: float
) -> list[dict]:
    durations = compute_scene_durations(scenes, subtitles, total_audio_seconds)
    timings = []
    cursor = 0.0
    for idx, (text, dur) in enumerate(zip(scenes, durations)):
        timings.append(
            {
                "index": idx,
                "speaker_id": "narrator",
                "speaker_name": "Katha Host",
                "caption_color": "#FFFFFF",
                "text": text,
                "start": round(cursor, 3),
                "end": round(cursor + dur, 3),
                "duration": round(dur, 3),
                "audio_path": audio_filepath,
            }
        )
        cursor += dur
    return timings


def _generate_3d_stage(
    run_path: str,
    story_or_dialogue,
    turn_timings: list[dict],
    audio_filepath: str,
    total_audio_seconds: float,
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> tuple[str, str]:
    """Generate lipsync curves, optional real photo cards, 3D blueprint, and render 3D MP4 + cover frame."""
    output_dir = Path(run_path) / settings.OUTPUT_PATH
    scene_3d_mp4 = os.path.join(run_path, settings.VIDEO_PATH, "scene_3d.mp4")
    cover_3d_png = os.path.join(run_path, settings.IMAGE_PATH, "cover_3d.png")

    if os.path.exists(scene_3d_mp4) and os.path.exists(cover_3d_png):
        logger.info("Reusing existing 3D render %s", scene_3d_mp4)
        return scene_3d_mp4, cover_3d_png

    lipsync_path = output_dir / "lipsync_3d.json"
    if lipsync_path.exists():
        lipsync_data = json.loads(lipsync_path.read_text(encoding="utf-8"))
    else:
        if hasattr(story_or_dialogue, "speakers"):
            lipsync_data = extract_lipsync_tracks(
                turn_timings, total_duration=total_audio_seconds, fps=settings.RENDER_3D_FPS
            )
        else:
            lipsync_data = extract_single_speaker_lipsync(
                audio_filepath, "narrator", total_duration=total_audio_seconds, fps=settings.RENDER_3D_FPS
            )
        lipsync_path.write_text(json.dumps(lipsync_data, ensure_ascii=False), encoding="utf-8")

    scene_cfg_path = output_dir / "scene_3d.json"
    if scene_cfg_path.exists():
        scene_config = json.loads(scene_cfg_path.read_text(encoding="utf-8"))
    else:
        real_media = {}
        if hasattr(story_or_dialogue, "turns"):
            real_media = resolve_3d_real_media(story_or_dialogue.turns, run_path)
            if real_media:
                credits_path = output_dir / "references.json"
                existing = json.loads(credits_path.read_text(encoding="utf-8")) if credits_path.exists() else []
                existing += [item["credit"] for item in real_media.values() if item.get("credit")]
                credits_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            scene_config = build_3d_scene_blueprint(
                story_or_dialogue,
                turn_timings,
                real_media=real_media,
                visual_style=visual_style,
                additional_prompt=additional_prompt,
                run_path=run_path,
            )
        except TypeError:
            scene_config = build_3d_scene_blueprint(
                story_or_dialogue,
                turn_timings,
                real_media=real_media,
                visual_style=visual_style,
                additional_prompt=additional_prompt,
            )
        if not real_media:
            real_3d_path = output_dir / "real_media_3d.json"
            if real_3d_path.exists():
                loaded_media = json.loads(real_3d_path.read_text(encoding="utf-8"))
                credits_path = output_dir / "references.json"
                existing = json.loads(credits_path.read_text(encoding="utf-8")) if credits_path.exists() else []
                for item in loaded_media.values():
                    credit = item.get("credit") if isinstance(item, dict) else None
                    if credit and credit not in existing:
                        existing.append(credit)
                if existing:
                    credits_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        scene_cfg_path.write_text(json.dumps(scene_config, ensure_ascii=False, indent=2), encoding="utf-8")

    render_3d_video(scene_config, lipsync_data, scene_3d_mp4, cover_frame_path=cover_3d_png)
    return scene_3d_mp4, cover_3d_png


def _generate_3d_storyboard_stage(
    run_path: str,
    topic: str | None,
    story: str,
    turn_timings: list[dict],
    total_audio_seconds: float,
    visual_style: str = "realistic",
    additional_prompt: str | None = None,
) -> tuple[str, str]:
    """Plan, generate per-scene 3D diorama code, probe in Chrome, Vision QA, and render storyboard MP4."""
    scene_3d_mp4 = os.path.join(run_path, settings.VIDEO_PATH, "scene_3d.mp4")
    cover_3d_png = os.path.join(run_path, settings.IMAGE_PATH, "cover_3d.png")
    if os.path.exists(scene_3d_mp4) and os.path.exists(cover_3d_png):
        logger.info("Reusing existing 3D storyboard render %s", scene_3d_mp4)
        return scene_3d_mp4, cover_3d_png

    storyboard_cfg, scenes_dir = build_and_verify_3d_storyboard(
        run_path=run_path,
        topic=topic,
        story=story,
        turn_timings=turn_timings,
        visual_style=visual_style,
        additional_prompt=additional_prompt,
    )
    if total_audio_seconds and float(storyboard_cfg.get("duration") or 0) < float(total_audio_seconds):
        storyboard_cfg["duration"] = round(float(total_audio_seconds), 3)
        if storyboard_cfg.get("scenes"):
            storyboard_cfg["scenes"][-1]["end"] = round(float(total_audio_seconds), 3)

    render_3d_storyboard_video(
        storyboard_cfg,
        scenes_dir,
        scene_3d_mp4,
        cover_frame_path=cover_3d_png,
    )
    return scene_3d_mp4, cover_3d_png


def run_pipeline_v1(
    topic: str | None = None,
    run_id: str | None = None,
    visual_style: str | None = None,
    language: str | None = None,
    additional_prompt: str | None = None,
    music: str | None = None,
    story_format: str | None = None,
) -> str | None:
    """Run the end-to-end story -> video -> publish pipeline.

    Pass `run_id` to resume a previous run: any stage whose output already
    exists on disk for that run is reused instead of regenerated. Progress
    and failures are recorded in the run registry (see storage/run_store.py)
    so incomplete or unpublished runs can be recovered later via
    `publish_run`/`publish_all_pending`, or by re-running with the same
    `run_id`.

    Audio generation (TTS + transcription) and the visuals stage (character
    sheet, scene plan, reference images) are independent, so they run
    concurrently; clip generation then fans out across scenes once both are
    done, since each clip's length comes from the narration timing. A scene
    that still fails after retries fails the run rather than publishing a
    video with a missing scene.
    """
    lang = (language or settings.LANGUAGE or "ne").lower()
    style_obj = get_style(visual_style or settings.VISUAL_STYLE, strict=True)
    if settings.CLIP_MODE not in CLIP_MODES:
        raise ValueError(f"CLIP_MODE must be one of {', '.join(CLIP_MODES)}, got {settings.CLIP_MODE!r}")
    current_run_id = run_id or str(uuid.uuid4())
    ensure_directories(current_run_id)
    run_path = _run_path(current_run_id)

    format_file = Path(run_path) / settings.OUTPUT_PATH / "format.txt"
    if story_format:
        fmt = story_format.strip().lower()
        format_file.write_text(fmt, encoding="utf-8")
    elif format_file.exists():
        fmt = format_file.read_text(encoding="utf-8").strip().lower() or settings.STORY_FORMAT
    else:
        fmt = (settings.STORY_FORMAT or "narrative").strip().lower()
    if fmt not in STORY_FORMATS:
        raise ValueError(f"STORY_FORMAT must be one of {', '.join(STORY_FORMATS)}, got {fmt!r}")

    logger.info(
        "Starting pipeline run_id=%s topic=%s style=%s mode=%s format=%s video_model=%s language=%s",
        current_run_id, topic or "auto", style_obj.name, settings.CLIP_MODE, fmt, settings.VIDEO_MODEL, lang,
    )

    prompt_file = Path(run_path) / settings.OUTPUT_PATH / "user_prompt.txt"
    if additional_prompt and additional_prompt.strip():
        additional_prompt = additional_prompt.strip()
        prompt_file.write_text(additional_prompt, encoding="utf-8")
    elif additional_prompt is None and prompt_file.exists():
        saved = prompt_file.read_text(encoding="utf-8").strip()
        additional_prompt = saved or None

    initial_fields = {"status": "running", "visual_style": style_obj.name}
    if topic is not None:
        initial_fields["topic"] = topic
    run_store.upsert_run(current_run_id, **initial_fields)

    try:
        dialogue_script: DialogueScript | None = None
        turn_timings: list[dict] = []

        if fmt in ("banter", "dialogue"):
            story, dialogue_script = _generate_dialogue_stage(
                run_path, topic, story_format=fmt, language=lang, additional_prompt=additional_prompt
            )
            scenes = [t.text for t in dialogue_script.turns] or split_into_scenes(story)
        else:
            try:
                story = _generate_story_stage(run_path, topic, language=lang, additional_prompt=additional_prompt)
            except TypeError:
                story = _generate_story_stage(run_path, topic, language=lang)
            scenes = split_into_scenes(story)

        run_store.upsert_run(current_run_id, status="story_ready")
        logger.info("Prepared %s scene(s)/turn(s) (mode=%s, format=%s)", len(scenes), settings.CLIP_MODE, fmt)
        cover = _cover_plan_stage(run_path, scenes, additional_prompt=additional_prompt)

        if settings.CLIP_MODE == "3d":
            if dialogue_script is not None:
                audio_filepath, total_audio_duration, subtitles, turn_timings = _generate_dialogue_audio_stage(
                    dialogue_script, run_path, language=lang, additional_prompt=additional_prompt
                )
            else:
                audio_filepath, total_audio_duration, subtitles = _generate_audio_stage(
                    story, run_path, language=lang, additional_prompt=additional_prompt
                )
                turn_timings = _build_narrative_turn_timings(
                    scenes, subtitles, audio_filepath, total_audio_duration.total_seconds()
                )
                timings_path = Path(run_path) / settings.OUTPUT_PATH / "turn_timings.json"
                timings_path.parent.mkdir(parents=True, exist_ok=True)
                timings_path.write_text(json.dumps(turn_timings, ensure_ascii=False, indent=2), encoding="utf-8")
            run_store.upsert_run(current_run_id, status="audio_ready")

            if dialogue_script is not None:
                scene_3d_mp4, cover_3d_png = _generate_3d_stage(
                    run_path,
                    dialogue_script,
                    turn_timings,
                    audio_filepath,
                    total_audio_duration.total_seconds(),
                    visual_style=style_obj.name,
                    additional_prompt=additional_prompt,
                )
            else:
                scene_3d_mp4, cover_3d_png = _generate_3d_storyboard_stage(
                    run_path,
                    topic,
                    story,
                    turn_timings,
                    total_audio_duration.total_seconds(),
                    visual_style=style_obj.name,
                    additional_prompt=additional_prompt,
                )
            _cover_stage(run_path, cover, [cover_3d_png] * len(scenes))
            run_store.upsert_run(current_run_id, status="media_ready")

            final_video_path = _assemble_video_stage(
                run_path,
                audio_filepath,
                subtitles,
                [scene_3d_mp4],
                cover,
                topic=topic,
                story=story,
                additional_prompt=additional_prompt,
                visual_style=style_obj.name,
                music=music,
                transition_style="none",
            )
            if final_video_path and os.path.exists(final_video_path) and os.path.getsize(final_video_path) > 10000:
                verify_3d_video_output(run_path, expected_fps=settings.RENDER_3D_FPS)
        else:
            if dialogue_script is not None:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    audio_future = executor.submit(
                        _generate_dialogue_audio_stage,
                        dialogue_script,
                        run_path,
                        language=lang,
                        additional_prompt=additional_prompt,
                    )
                    visuals_future = executor.submit(
                        _generate_visuals_stage,
                        story,
                        scenes,
                        run_path,
                        visual_style=style_obj.name,
                        additional_prompt=additional_prompt,
                    )
                    audio_filepath, total_audio_duration, subtitles, turn_timings = audio_future.result()
                    sheet, plan, frame_paths, real = visuals_future.result()
                scene_durations = [max(0.6, float(t["duration"])) for t in turn_timings] if turn_timings else None
            else:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    audio_future = executor.submit(
                        _generate_audio_stage, story, run_path, language=lang, additional_prompt=additional_prompt
                    )
                    visuals_future = executor.submit(
                        _generate_visuals_stage,
                        story,
                        scenes,
                        run_path,
                        visual_style=style_obj.name,
                        additional_prompt=additional_prompt,
                    )
                    audio_filepath, total_audio_duration, subtitles = audio_future.result()
                    sheet, plan, frame_paths, real = visuals_future.result()
                scene_durations = None

            run_store.upsert_run(current_run_id, status="audio_ready")
            _cover_stage(run_path, cover, frame_paths)

            generated_video_clips = _generate_clips_stage(
                scenes,
                sheet,
                plan,
                frame_paths,
                run_path,
                subtitles,
                total_audio_duration.total_seconds(),
                real,
                visual_style=style_obj.name,
                scene_durations=scene_durations,
            )
            run_store.upsert_run(current_run_id, status="media_ready")

            final_video_path = _assemble_video_stage(
                run_path,
                audio_filepath,
                subtitles,
                generated_video_clips,
                cover,
                topic=topic,
                story=story,
                additional_prompt=additional_prompt,
                visual_style=style_obj.name,
                music=music,
            )

        if not final_video_path:
            logger.warning("Pipeline completed without creating final video for run_id=%s", current_run_id)
            run_store.upsert_run(current_run_id, status="failed", error="Video assembly produced no output")
            return None

        logger.info("Final video ready at %s", final_video_path)
        run_store.upsert_run(
            current_run_id, status="video_ready", video_ready=True, final_video_path=final_video_path
        )

        run_record = run_store.get_run(current_run_id)
        if run_record and run_record.instagram_uploaded:
            logger.info(
                "Run %s was already published to Instagram; skipping re-publish "
                "(use `instagram upload --run-id %s` to force a republish).",
                current_run_id, current_run_id,
            )
            return final_video_path

        if not settings.AUTO_PUBLISH:
            _write_caption(run_path, story, language=lang, additional_prompt=additional_prompt)
            logger.info(
                "Ready for review in %s/ (final_video.mp4, cover.jpg, caption.txt). Post it with: "
                "python -m aitihasik_katha instagram upload --run-id %s",
                os.path.join(run_path, settings.OUTPUT_PATH), current_run_id,
            )
            return final_video_path

        _publish_stage(run_path, story, current_run_id, language=lang, additional_prompt=additional_prompt)
        return final_video_path
    except Exception as exc:
        run_store.upsert_run(current_run_id, status="failed", error=str(exc))
        raise


def publish_run(run_id: str) -> None:
    """(Re)publish a single run to Instagram.

    Requires that run's video already be assembled on disk. Safe to call
    repeatedly: an already-uploaded GCS folder or already-generated caption
    is reused rather than redone.
    """
    run_path = _run_path(run_id)
    final_video_path = Path(run_path) / settings.OUTPUT_PATH / "final_video.mp4"
    if not final_video_path.exists():
        raise RuntimeError(f"No final_video.mp4 found for run {run_id} at {final_video_path}; nothing to publish.")

    story_path = Path(run_path) / settings.OUTPUT_PATH / "story.txt"
    story = story_path.read_text(encoding="utf-8") if story_path.exists() else ""

    run_store.upsert_run(run_id, status="video_ready", video_ready=True, final_video_path=str(final_video_path))
    _publish_stage(run_path, story, run_id)


def publish_all_pending() -> list[str]:
    """Publish every tracked run whose video is ready but hasn't reached Instagram yet.

    Returns the run ids that were successfully published; failures are
    logged and skipped so one bad run doesn't block the rest of the batch.
    """
    published = []
    for record in run_store.list_pending_publish():
        try:
            publish_run(record.run_id)
            published.append(record.run_id)
        except Exception as exc:  # noqa: BLE001 - best-effort batch publish, keep going
            logger.error("Failed to publish run %s: %s", record.run_id, exc)
    return published


if __name__ == "__main__":
    run_pipeline_v1()
