import argparse

from .core.logging import configure_logging
from .core.settings import settings
from .core.visual_styles import list_styles, style_names
from .pipeline import publish_all_pending, publish_run, run_pipeline_v1
from .storage import run_store


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Aitihasik Katha workflow CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    pipeline_cmd = subparsers.add_parser("run", help="Run end-to-end generation pipeline")
    pipeline_cmd.add_argument("--topic", default=None, help="Optional seed topic for story generation")
    pipeline_cmd.add_argument(
        "--run-id",
        default=None,
        help="Resume an existing run id, reusing any already-generated stage output",
    )
    pipeline_cmd.add_argument(
        "--mode",
        choices=["image", "mixed", "video", "3d"],
        default=None,
        help="How scenes are shown: still images with camera moves, a mix, all video, "
        "or 3d (local HTML/Three.js 3D studio) (default: CLIP_MODE)",
    )
    pipeline_cmd.add_argument(
        "--format",
        choices=["narrative", "banter", "dialogue"],
        default=None,
        help="Storytelling format: narrative (single narrator), banter (2 friends reacting), "
        "or dialogue (in-scene historical characters speaking) (default: STORY_FORMAT)",
    )
    pipeline_cmd.add_argument(
        "--video-model",
        default=None,
        help="Video model for this run, e.g. veo-3.1-lite-generate-preview or gemini-omni-1.1-flash "
        "(default: VIDEO_MODEL)",
    )

    pipeline_cmd.add_argument(
        "--style",
        choices=style_names(),
        default=None,
        help=f"Visual art style: {', '.join(style_names())} (default: VISUAL_STYLE)",
    )
    pipeline_cmd.add_argument(
        "--language",
        "-l",
        choices=["ne", "en", "hi"],
        default=None,
        help="Language for narration, captions, and audio: ne (Nepali), en (English), hi (Hindi) (default: LANGUAGE)",
    )
    pipeline_cmd.add_argument(
        "--prompt",
        "-p",
        default=None,
        help="Additional creative direction, style rules, or tone instructions passed to the AI "
        "(e.g. 'make a brain rot content that will go viral')",
    )
    pipeline_cmd.add_argument(
        "--music",
        default=None,
        help="Background music override: audio file path, 'none' to disable, or custom style prompt",
    )
    pipeline_cmd.add_argument(
        "--captions",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Burn on-screen captions into the video (use --no-captions to disable; default: SHOW_CAPTIONS)",
    )
    pipeline_cmd.add_argument(
        "--tts-provider",
        choices=["awaj", "google"],
        default=None,
        help="TTS provider: awaj (LifeMeter Nepali cloned voice) or google (default: TTS_PROVIDER)",
    )
    pipeline_cmd.add_argument(
        "--publish",
        action="store_true",
        help="Post to Instagram as soon as the video is made (default: stop for review, then use "
        "`instagram upload --run-id`; AUTO_PUBLISH=true in .env does the same)",
    )

    subparsers.add_parser("styles", help="List available visual generation styles")
    subparsers.add_parser("list", help="List tracked runs and their status")

    instagram_cmd = subparsers.add_parser("instagram", help="Instagram publishing commands")
    instagram_subparsers = instagram_cmd.add_subparsers(dest="instagram_command", required=True)
    upload_cmd = instagram_subparsers.add_parser(
        "upload", help="Publish a completed run's video to Instagram"
    )
    upload_group = upload_cmd.add_mutually_exclusive_group(required=True)
    upload_group.add_argument("--run-id", default=None, help="Publish a specific run id")
    upload_group.add_argument(
        "--all",
        action="store_true",
        help="Publish every tracked run with a ready video that hasn't been uploaded yet",
    )
    upload_cmd.add_argument(
        "--upload-mode",
        choices=["resumable", "gcs"],
        default=None,
        help="How to send the video: resumable (direct bytes upload to Meta, no bucket) or gcs "
        "(default: INSTAGRAM_UPLOAD_MODE)",
    )

    return parser


def _print_styles() -> None:
    styles = list_styles()
    print(f"\n{'STYLE':<22} {'LABEL':<34} {'DESCRIPTION'}")
    print("-" * 110)
    for s in styles:
        default_tag = " (default)" if s.name == "realistic" else ""
        print(f"{s.name + default_tag:<22} {s.label:<34} {s.description}")
    print()


def _print_runs() -> None:
    records = run_store.list_runs()
    if not records:
        print("No tracked runs yet.")
        return

    header = f"{'run_id':<38} {'status':<12} {'style':<14} {'video':<6} {'uploaded':<9} {'topic'}"
    print(header)
    print("-" * len(header))
    for record in records:
        print(
            f"{record.run_id:<38} {record.status:<12} "
            f"{record.visual_style or 'realistic':<14} "
            f"{'yes' if record.video_ready else 'no':<6} "
            f"{'yes' if record.instagram_uploaded else 'no':<9} "
            f"{record.topic or ''}"
        )


def main() -> None:
    configure_logging()
    args = build_parser().parse_args()

    if args.command == "styles":
        _print_styles()
        return

    if args.command == "run":
        if args.language:
            settings.LANGUAGE = args.language
        if args.style:
            settings.VISUAL_STYLE = args.style
        if args.mode:
            settings.CLIP_MODE = args.mode
        if args.format:
            settings.STORY_FORMAT = args.format
        if args.captions is not None:
            settings.SHOW_CAPTIONS = args.captions
        if args.video_model:
            settings.VIDEO_MODEL = args.video_model
        if args.tts_provider:
            settings.TTS_PROVIDER = args.tts_provider
        if args.publish:
            settings.AUTO_PUBLISH = True
        try:
            run_pipeline_v1(
                topic=args.topic,
                run_id=args.run_id,
                visual_style=args.style,
                language=args.language,
                additional_prompt=args.prompt,
                music=args.music,
                story_format=args.format,
            )
        except TypeError:
            run_pipeline_v1(
                topic=args.topic,
                run_id=args.run_id,
                visual_style=args.style,
                language=args.language,
                additional_prompt=args.prompt,
                music=args.music,
            )
        return

    if args.command == "list":
        _print_runs()
        return

    if args.command == "instagram":
        if args.upload_mode:
            settings.INSTAGRAM_UPLOAD_MODE = args.upload_mode
        if args.all:
            published = publish_all_pending()
            print(f"Published {len(published)} run(s): {', '.join(published) or '(none pending)'}")
        else:
            publish_run(args.run_id)
            print(f"Published run {args.run_id}")
        return


if __name__ == "__main__":
    main()
