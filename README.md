<p align="center">
  <img src="assets/logo/logo-horizontal-reversed.png" alt="Aitihasik Katha logo" width="520">
</p>

<p align="center">
  <b>Short history videos about Nepal, made with AI.</b>
</p>

<p align="center">
  <a href="https://instagram.com/aitihasik_katha">Instagram</a> ·
  <a href="#demo">Demo</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#cli-commands">CLI Commands</a>
</p>

# Aitihasik Katha: AI History Video Generator for Nepal

**Aitihasik Katha** (ऐतिहासिक कथा, "historical story") is an open-source Python app that turns the history of Nepal into short vertical videos for **Instagram Reels, YouTube Shorts, and TikTok**.

Give it a topic, or let it pick one. It researches the history, writes a gripping script in Nepali (or English/Hindi), generates consistent characters and scenes (2D/AI stills, AI video, or a local HTML/Three.js 3D studio), synthesizes voice-over with synced captions and AI background music, and publishes the finished reel to Instagram.

> **Project status:** This release wraps up the **deterministic pipeline mode** of `aitihasik-katha` with all multi-style, 3D studio, Awaj TTS, direct-bytes Instagram upload, and viral storytelling features consolidated. Future production experiments will continue separately in full agentic mode.

## Demo

https://github.com/user-attachments/assets/bed1955f-2072-4d4e-b453-8095a51eb50d

See more on Instagram: [@aitihasik_katha](https://instagram.com/aitihasik_katha)

## Features

- **Live web & historical research**: multi-angle research with Google Search grounding and date/claim verification.
- **Plain, spoken Nepali + multilingual support (`ne`, `en`, `hi`)**: conversational delivery with automatic abbreviation expansion (e.g. `वि.सं.` → `विक्रम संवत्`) for natural TTS pronunciation and Devanagari purna biram (`।`) punctuation in captions.
- **Three storytelling formats (`--format`)**:
  - `narrative`: single narrator documentary/explainer.
  - `banter`: two friends reacting and discussing the story in multi-voice dialogue.
  - `dialogue`: in-scene historical characters speaking to each other.
- **Viral storytelling & evaluator guardrail**: plans optimal 30–90s pacing, scores hooks/retention, and rewrites scripts that drift, have weak hooks, or contain unverified claims.
- **10 visual art styles (`--style`)**: `realistic`, `animated`, `disney`, `anime`, `dark_fantasy`, `oil_painting`, `graphic_novel`, `claymation`, `vintage_documentary`, and `3d_explainer`.
- **Four rendering modes (`--mode`)**:
  - `image`: generated stills with smooth camera moves.
  - `mixed`: AI video for action/hook scenes and stills for the rest.
  - `video`: every scene animated via Google Veo / Gemini Omni.
  - `3d`: local HTML/Three.js 3D diorama studio (30fps, collision-verified scenes, Vision QA) with zero video-generation API cost.
- **Real media & historical portraits**: finds freely licensed Wikimedia Commons photos/footage (cached in `data/media_library/`) and real Wikipedia portraits when available.
- **Flexible TTS providers (`--tts-provider`)**:
  - `awaj` (default): custom cloned Nepali voice via Awaj TTS.
  - `google`: Google Cloud Text-to-Speech fallback.
- **AI & custom background music (`--music`)**: generates mood-matched instrumental tracks via Google Lyria (`USE_AI_MUSIC=true`), or accepts a local audio file, custom style prompt, or `none` — mixed with broadcast EQ and speech ducking.
- **Optical transitions & optional captions**: `dissolve`, `film_flash`, `dip_to_black`, or `none`, plus `--captions` / `--no-captions` toggle.
- **Direct-bytes Instagram Reels publishing (`--upload-mode`)**: uploads local video bytes directly to Meta's resumable `rupload` endpoint (`resumable`, no GCS bucket required) or via Google Cloud Storage (`gcs`).
- **Review-before-publish & resumable runs**: runs stop with `final_video.mp4`, `cover.jpg`, and `caption.txt` ready for inspection; failed or interrupted runs resume cleanly from cached stages.

## How it works

1. **Research** the topic from live web search and historical references.
2. **Write & Review** a short script in the chosen language (`ne`/`en`/`hi`) and format (`narrative`/`banter`/`dialogue`), validated by the viral/fact evaluator.
3. **Design & Plan** consistent characters, real-media lookups, and scene shots in your chosen visual style.
4. **Render** each scene via still images, Veo/Omni video clips, or the local Three.js 3D studio.
5. **Synthesize Audio & Mix** voice-over (Awaj or Google TTS), word-timed captions, and Lyria/local background music with speech ducking.
6. **Assemble** all clips with optical transitions, film look, and cover art into a vertical 9:16 MP4.
7. **Review & Publish** to Instagram Reels directly via resumable byte upload (or GCS).

## Quick start

**You need:** Python 3.10+, FFmpeg, Poppler, Tesseract, a Gemini API key, and credentials for either Awaj TTS (default) or Google Cloud TTS/STT.

Install system tools on macOS:

```bash
brew install ffmpeg poppler tesseract tesseract-lang
```

On Ubuntu:

```bash
sudo apt install ffmpeg poppler-utils tesseract-ocr tesseract-ocr-nep
```

Set up the project:

```bash
git clone https://github.com/thegauravgiri/aitihasik-katha.git
cd aitihasik-katha
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
cp .env.example .env
```

Fill in `.env` and generate your first video:

```bash
python -m aitihasik_katha run --topic "Battle of Kirtipur"
```

Inspect `runs/<run-id>/output/` (`final_video.mp4`, `cover.jpg`, `caption.txt`), then publish to Instagram:

```bash
python -m aitihasik_katha instagram upload --run-id <run-id>
```

Add `--publish` to `run` (or set `AUTO_PUBLISH=true`) to publish automatically upon completion.

## CLI Commands

### `run` — Generate or resume a video

```bash
python -m aitihasik_katha run [OPTIONS]
```

| Flag | Values / Default | Description |
|---|---|---|
| `--topic` | `str` (optional) | Seed topic for story research and generation (picks a topic automatically if omitted) |
| `--run-id` | `str` (optional) | Resume an existing run, reusing already-generated stages |
| `--mode` | `image`, `mixed`, `video`, `3d` (`CLIP_MODE`) | Scene rendering mode (`3d` uses the local HTML/Three.js 3D studio) |
| `--format` | `narrative`, `banter`, `dialogue` (`STORY_FORMAT`) | Storytelling format (single narrator, 2-friend banter, or in-scene character dialogue) |
| `--style` | Any style from `styles` (`VISUAL_STYLE`) | Visual art style (default: `realistic`) |
| `--language`, `-l` | `ne`, `en`, `hi` (`LANGUAGE`) | Language for narration, captions, and audio (default: `ne`) |
| `--prompt`, `-p` | `str` (optional) | Extra creative direction, tone, or viral steering instructions |
| `--music` | path, `none`, or prompt (optional) | Background music override: local audio file, `none` to disable BGM, or custom AI music prompt |
| `--captions` / `--no-captions` | boolean (`SHOW_CAPTIONS`) | Enable or disable burned-in on-screen captions |
| `--tts-provider` | `awaj`, `google` (`TTS_PROVIDER`) | Text-to-speech provider (`awaj` cloned Nepali voice or `google` Cloud TTS) |
| `--video-model` | `str` (`VIDEO_MODEL`) | Override video generation model (e.g. `veo-3.1-lite-generate-preview`, `gemini-omni-1.1-flash`) |
| `--publish` | flag (`AUTO_PUBLISH`) | Automatically upload to Instagram after rendering finishes |

### `styles` — List available visual art styles

```bash
python -m aitihasik_katha styles
```

Prints all 10 built-in visual styles (`realistic`, `animated`, `disney`, `anime`, `dark_fantasy`, `oil_painting`, `graphic_novel`, `claymation`, `vintage_documentary`, `3d_explainer`).

### `list` — List tracked runs and upload status

```bash
python -m aitihasik_katha list
```

Displays every tracked run ID, status, visual style, whether `final_video.mp4` is ready, Instagram upload status, and topic.

### `instagram upload` — Publish completed runs to Instagram Reels

```bash
python -m aitihasik_katha instagram upload --run-id <run-id>
python -m aitihasik_katha instagram upload --all
python -m aitihasik_katha instagram upload --run-id <run-id> --upload-mode resumable
python -m aitihasik_katha instagram upload --run-id <run-id> --upload-mode gcs
```

- `--run-id <id>` and `--all` are mutually exclusive (one is required).
- `--upload-mode` selects `resumable` (direct byte upload to Meta, no GCS bucket needed; default) or `gcs` (uploads via Google Cloud Storage bucket).
- Already-published runs are never uploaded twice.

### Helper scripts

```bash
python scripts/instagram_insights.py
```

Generates an Instagram Reels insights and engagement performance report for the connected account.

## Usage examples

```bash
# Random topic with default settings
python -m aitihasik_katha run

# Specific topic in 3D Explainer style (images + camera moves)
python -m aitihasik_katha run --topic "Unification of Nepal" --mode image --style 3d_explainer

# Local HTML/Three.js 3D studio with dialogue format, no captions, no background music
python -m aitihasik_katha run --topic "First Car in Nepal" --mode 3d --format dialogue --no-captions --music none

# Two-friend banter in Nepali with custom creative steering
python -m aitihasik_katha run --topic "Conquest of Mount Everest" --format banter --prompt "fast-paced Gen-Z hook"

# Use Google Cloud TTS instead of Awaj TTS
python -m aitihasik_katha run --topic "Battle of Nalapani" --tts-provider google

# Resume an interrupted run and publish via direct byte upload
python -m aitihasik_katha run --run-id <run-id>
python -m aitihasik_katha instagram upload --run-id <run-id> --upload-mode resumable
```

### Video modes

| Mode | Looks like | Relative cost* |
|---|---|---|
| `3d` | Local HTML/Three.js 3D diorama studio (no video/image model calls) | Lowest (LLM + TTS only) |
| `image` | Generated still frames with slow camera moves | ~$1.50 |
| `mixed` | AI video for action/hook scenes, still images for the rest | ~$3 |
| `video` | Every scene animated by `VIDEO_MODEL` | ~$5 |

\*Rough estimate for a 55-second video with Veo 3.1 Lite. Omni and Veo Fast cost more.

## Configuration

All settings live in `.env` (see `.env.example`):

| Setting | Default / Example | What it does |
|---|---|---|
| `GEMINI_API_KEY` | — | Gemini API key |
| `CHAT_MODEL` | — | Model for research, scripts, review, and captions |
| `IMAGE_MODEL` | `gemini-3.1-flash-image` | Image model for characters and scenes |
| `IMAGE_SIZE` | `2K` | Frame resolution: `1K`, `2K`, or `4K` |
| `VIDEO_MODEL` | `veo-3.1-lite-generate-preview` | Video model (e.g. Veo or `gemini-omni-1.1-flash`) |
| `VIDEO_FALLBACK_MODEL` | `veo-3.1-lite-generate-preview` | Fallback video model if safety filters block a clip |
| `TTS_PROVIDER` | `awaj` | TTS engine: `awaj` (cloned Nepali voice) or `google` |
| `AWAJ_TTS_BASE_URL` | `https://tts.batcave.awaj.ai/tts/generate-from-voice` | Awaj TTS endpoint URL |
| `AWAJ_TTS_VOICE_ID` | — | Voice UUID for Awaj TTS |
| `AWAJ_TTS_USER`, `AWAJ_TTS_PASS` | — | Awaj TTS basic-auth credentials (`TTS_USER`/`TTS_PASS` also accepted) |
| `AWAJ_TTS_NUM_STEP` | `32` | Awaj TTS diffusion inference steps |
| `CLIP_MODE` | `mixed` | `image`, `mixed`, `video`, or `3d` |
| `STORY_FORMAT` | `narrative` | `narrative`, `banter`, or `dialogue` |
| `VISUAL_STYLE` | `realistic` | Visual art style slug (see `styles` command) |
| `LANGUAGE` | `ne` | Narration and caption language: `ne`, `en`, or `hi` |
| `SHOW_CAPTIONS` | `true` | Burn word-by-word captions onto video |
| `SHOW_HOOK_TITLE` | `false` | Show opening hook title card over first seconds |
| `TRANSITION_STYLE` | `dissolve` | Scene transitions: `dissolve`, `film_flash`, `dip_to_black`, or `none` |
| `USE_AI_MUSIC`, `MUSIC_MODEL` | `true`, `lyria-3.5` | Generate bespoke instrumental background music via Lyria |
| `BACKGROUND_MUSIC_DIR` | `data/music` | Folder for local royalty-free `.mp3`/`.wav`/`.m4a` tracks |
| `USE_WEB_RESEARCH` | `true` | Search the web for historical facts |
| `USE_STORY_REVIEW` | `true` | Review and rewrite drafts against topic and research |
| `USE_REAL_MEDIA` | `true` | Use freely licensed Wikimedia Commons media where appropriate |
| `REAL_MEDIA_ALLOW_SHAREALIKE` | `false` | Allow CC BY-SA media |
| `USE_HISTORICAL_PORTRAITS` | `true` | Use real Wikipedia portraits as character references |
| `INSTAGRAM_UPLOAD_MODE` | `resumable` | `resumable` (direct bytes to Meta) or `gcs` (GCS bucket URL) |
| `INSTAGRAM_USER_ID`, `INSTAGRAM_PAGE_ACCESS_TOKEN` | — | Required for Instagram Reels publishing |
| `AUTO_PUBLISH` | `false` | Auto-publish immediately after video generation |
| `PROJECT_ID`, `BUCKET`, `GOOGLE_APPLICATION_CREDENTIALS` | — | Needed only for Google Cloud TTS/STT or `gcs` upload mode |

## Project structure

```text
src/aitihasik_katha/
├── cli.py          # command-line interface (run, styles, list, instagram upload)
├── pipeline.py     # end-to-end deterministic pipeline orchestration
├── core/           # settings, logging, visual art styles
├── services/       # research, story, characters, images, 3D studio, video, audio/TTS, music, Instagram
├── storage/        # run history & media library
└── utils/          # shared helpers & Nepali text/punctuation utilities
scripts/            # utility scripts (e.g. instagram_insights.py)
assets/logo/        # logo files
tests/              # automated unit & integration tests
```

Run the test suite with:

```bash
python -m pytest
```

## Disclaimer

The videos are made with AI and may contain mistakes. Please verify historical facts before publishing. This project is for educational purposes.
