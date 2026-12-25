import pytest
from moviepy import ColorClip, VideoFileClip
from PIL import Image

from aitihasik_katha.services.video_service import animate_still, fit_clip_to_duration, format_text


def test_format_text_wraps_after_five_words():
    result = format_text("one two three four five six seven")
    assert result == " one two three four five \n six seven "


def test_format_text_normalizes_whitespace_and_newlines():
    result = format_text(" hello   world \n")
    assert result == " hello world "


def test_format_text_short_text_is_not_wrapped():
    result = format_text("a b c")
    assert result == " a b c "


def test_format_text_converts_full_stops_after_nepali_to_purna_biram():
    result = format_text("खान्छन्.")
    assert result == " खान्छन्। "
    result = format_text("यो राम्रो छ. अर्को वाक्य छ.")
    assert result == " यो राम्रो छ। अर्को वाक्य \n छ। "


@pytest.fixture
def landscape_clip(tmp_path):
    """A 2s 16:9 clip, like the model sometimes returns."""
    path = str(tmp_path / "raw.mp4")
    ColorClip(size=(320, 180), color=(200, 30, 30), duration=2).write_videofile(
        path, fps=24, codec="libx264", logger=None
    )
    return path


@pytest.mark.parametrize("target", [1.0, 3.5])
def test_fit_clip_to_duration_trims_or_stretches_to_exact_reel_clip(landscape_clip, tmp_path, target):
    output = str(tmp_path / "fitted.mp4")

    fit_clip_to_duration(landscape_clip, target, output)

    clip = VideoFileClip(output)
    try:
        assert clip.duration == pytest.approx(target, abs=0.1)
        assert tuple(clip.size) == (720, 1280)
        assert clip.audio is None
    finally:
        clip.close()


@pytest.mark.parametrize("zoom_in", [True, False])
def test_animate_still_makes_an_exact_length_silent_reel_clip(tmp_path, zoom_in):
    image = str(tmp_path / "frame.png")
    Image.new("RGB", (400, 700), (40, 90, 160)).save(image)
    output = str(tmp_path / "still.mp4")

    animate_still(image, 2.5, output, zoom_in=zoom_in)

    clip = VideoFileClip(output)
    try:
        assert clip.duration == pytest.approx(2.5, abs=0.1)
        assert tuple(clip.size) == (720, 1280)
        assert clip.audio is None
    finally:
        clip.close()


def test_merge_omits_hook_title_by_default(tmp_path):
    from aitihasik_katha.services.video_service import merge_video_clips

    clips = []
    for idx in range(2):
        path = str(tmp_path / f"video_clip_{idx}.mp4")
        ColorClip(size=(720, 1280), color=(20, 30, 60), duration=2).write_videofile(
            path, fps=24, codec="libx264", logger=None
        )
        clips.append(path)
    output = str(tmp_path / "final_clean.mp4")

    merge_video_clips(output, clip_filenames=clips, hook_title={"title": "राजा मर्छन् भने", "highlight": "मर्छन्"})

    video = VideoFileClip(output)
    try:
        assert video.duration == pytest.approx(4, abs=0.2)
        # By default, hook title is omitted for a clean cinematic look
        title_frame = video.get_frame(0.5)[100:420].astype(int)
        assert title_frame.max() < 100
    finally:
        video.close()


def test_merge_shows_the_hook_title_when_enabled(tmp_path):
    from aitihasik_katha.services.video_service import HOOK_TITLE_SECONDS, merge_video_clips

    clips = []
    for idx in range(2):
        path = str(tmp_path / f"video_clip_{idx}.mp4")
        ColorClip(size=(720, 1280), color=(20, 30, 60), duration=2).write_videofile(
            path, fps=24, codec="libx264", logger=None
        )
        clips.append(path)
    output = str(tmp_path / "final_with_title.mp4")

    merge_video_clips(output, clip_filenames=clips, hook_title={"title": "राजा मर्छन् भने", "highlight": "मर्छन्"}, show_hook_title=True)

    video = VideoFileClip(output)
    try:
        assert video.duration == pytest.approx(4, abs=0.2)
        title_frame = video.get_frame(0.5)[100:420].astype(int)  # the title sits in the top fifth
        later_frame = video.get_frame(HOOK_TITLE_SECONDS + 0.8)[100:420].astype(int)
        assert title_frame.max() > 200  # white title text over a dark clip
        assert later_frame.max() < 100  # gone again after the opening seconds
    finally:
        video.close()


def _pixel_spread(frame):
    return int(frame.astype(int).max() - frame.astype(int).min())


def test_a_wide_photo_is_panned_across_so_its_subject_is_not_cropped_away(tmp_path):
    from aitihasik_katha.services.video_service import animate_still

    # Red on the left, blue on the right: a centre crop would show neither end.
    image = Image.new("RGB", (1800, 1000), (0, 0, 0))
    image.paste((230, 20, 20), (0, 0, 300, 1000))
    image.paste((20, 20, 230), (1500, 0, 1800, 1000))
    path = str(tmp_path / "wide.png")
    image.save(path)
    output = str(tmp_path / "pan.mp4")

    animate_still(path, 2.0, output, motion="pan_right")

    clip = VideoFileClip(output)
    try:
        assert tuple(clip.size) == (720, 1280)
        first, last = clip.get_frame(0.05).astype(int), clip.get_frame(1.9).astype(int)
        assert first[..., 0].max() > 150 > first[..., 2].max()  # starts on the red end
        assert last[..., 2].max() > 150 > last[..., 0].max()  # ends on the blue end
    finally:
        clip.close()


def test_every_motion_makes_a_valid_reel_clip(tmp_path):
    from aitihasik_katha.services.video_service import MOTIONS, animate_still

    image = str(tmp_path / "tall.png")
    Image.new("RGB", (576, 1024), (60, 80, 120)).save(image)
    for motion in MOTIONS:
        output = str(tmp_path / f"{motion}.mp4")
        animate_still(image, 1.0, output, motion=motion)
        clip = VideoFileClip(output)
        try:
            assert tuple(clip.size) == (720, 1280) and clip.duration == pytest.approx(1.0, abs=0.1)
        finally:
            clip.close()


def test_real_wide_footage_is_shown_whole_over_a_blurred_copy(tmp_path):
    from aitihasik_katha.services.video_service import real_video_clip

    source = str(tmp_path / "wide.mp4")
    ColorClip(size=(640, 360), color=(240, 240, 240), duration=2).write_videofile(source, fps=24, codec="libx264", logger=None)
    output = str(tmp_path / "real.mp4")

    real_video_clip(source, 1.5, output)

    clip = VideoFileClip(output)
    try:
        assert tuple(clip.size) == (720, 1280) and clip.duration == pytest.approx(1.5, abs=0.1)
        frame = clip.get_frame(0.5).astype(int)
        assert frame[640, 360].min() > 200  # the footage fills the middle
        assert frame[40, 360].max() < 160  # the blurred, darkened copy above it
    finally:
        clip.close()


def test_the_film_look_can_be_switched_off(tmp_path, monkeypatch):
    from aitihasik_katha.core.settings import settings
    from aitihasik_katha.services.video_service import animate_still

    image = str(tmp_path / "flat.png")
    Image.new("RGB", (576, 1024), (120, 120, 120)).save(image)
    monkeypatch.setattr(settings, "FILM_LOOK", False)
    plain = str(tmp_path / "plain.mp4")
    animate_still(image, 1.0, plain, motion="zoom_in")
    monkeypatch.setattr(settings, "FILM_LOOK", True)
    graded = str(tmp_path / "graded.mp4")
    animate_still(image, 1.0, graded, motion="zoom_in")

    plain_clip, graded_clip = VideoFileClip(plain), VideoFileClip(graded)
    try:
        flat_frame, look_frame = plain_clip.get_frame(0.5), graded_clip.get_frame(0.5)
        assert _pixel_spread(flat_frame[400:880, 100:620]) < 6  # flat grey
        assert _pixel_spread(look_frame[400:880, 100:620]) > 6  # grain
        assert look_frame[10, 10].mean() < look_frame[640, 360].mean()  # darker corners (vignette)
    finally:
        plain_clip.close()
        graded_clip.close()


def test_merge_adds_the_channel_mark_and_the_follow_tag(tmp_path, monkeypatch):
    from aitihasik_katha.core.settings import settings
    from aitihasik_katha.services.video_service import FOLLOW_TAG_SECONDS, merge_video_clips

    monkeypatch.setattr(settings, "CHANNEL_HANDLE", "@aitihasik_katha")
    monkeypatch.setattr(settings, "FOLLOW_TAG", "फलो गर्नुस् — हरेक हप्ता नेपालको एउटा अनसुनेको इतिहास")

    clips = []
    for idx in range(2):
        path = str(tmp_path / f"video_clip_{idx}.mp4")
        ColorClip(size=(720, 1280), color=(10, 10, 10), duration=4).write_videofile(path, fps=24, codec="libx264", logger=None)
        clips.append(path)
    output = str(tmp_path / "branded.mp4")

    merge_video_clips(output, clip_filenames=clips, branding=True)

    video = VideoFileClip(output)
    try:
        mark_area = video.get_frame(4.0)[130:200, 20:380].astype(int)  # top left, after the opening seconds
        tag_area = video.get_frame(video.duration - 0.8)[1000:1100, 60:660].astype(int)
        before_tag = video.get_frame(video.duration - FOLLOW_TAG_SECONDS - 1)[1000:1100, 60:660].astype(int)
        assert mark_area.max() > 120
        assert tag_area.max() > 150
        assert before_tag.max() < 60
    finally:
        video.close()


def test_background_music_is_mixed_under_the_voice_not_instead_of_it(tmp_path):
    import numpy as np
    from moviepy import AudioArrayClip, AudioFileClip

    from aitihasik_katha.services.video_service import merge_video_clips

    clip = str(tmp_path / "video_clip_0.mp4")
    ColorClip(size=(720, 1280), color=(10, 10, 10), duration=2).write_videofile(clip, fps=24, codec="libx264", logger=None)
    rate = 44100
    tone = lambda hz: np.sin(2 * np.pi * hz * np.arange(rate * 2) / rate)[:, None].repeat(2, 1) * 0.5  # noqa: E731
    voice, music = str(tmp_path / "voice.wav"), str(tmp_path / "music.wav")
    AudioArrayClip(tone(440), fps=rate).write_audiofile(voice, logger=None)
    AudioArrayClip(tone(880), fps=rate).write_audiofile(music, logger=None)
    output = str(tmp_path / "mixed.mp4")

    merge_video_clips(output, voice_over=voice, clip_filenames=[clip], background_music=music)

    mixed = AudioFileClip(output).to_soundarray(fps=rate)[:, 0]
    spectrum = np.abs(np.fft.rfft(mixed))
    freqs = np.fft.rfftfreq(len(mixed), 1 / rate)
    voice_power, music_power = spectrum[np.argmin(abs(freqs - 440))], spectrum[np.argmin(abs(freqs - 880))]
    assert voice_power > 0 and music_power > 0  # both are there
    assert music_power < voice_power * 0.3  # the music stays quiet


def test_there_is_no_corner_mark_and_no_follow_tag_by_default(tmp_path):
    from aitihasik_katha.core.settings import settings
    from aitihasik_katha.services.video_service import merge_video_clips

    assert settings.CHANNEL_HANDLE == ""
    assert settings.FOLLOW_TAG == ""
    clips = []
    for idx in range(2):
        path = str(tmp_path / f"video_clip_{idx}.mp4")
        ColorClip(size=(720, 1280), color=(10, 10, 10), duration=4).write_videofile(path, fps=24, codec="libx264", logger=None)
        clips.append(path)
    output = str(tmp_path / "plain.mp4")

    merge_video_clips(output, clip_filenames=clips, branding=True)

    video = VideoFileClip(output)
    try:
        assert video.get_frame(4.0)[130:200, 20:380].max() < 60  # nothing in the corner
        assert video.get_frame(video.duration - 0.8)[1000:1100, 60:660].max() < 60  # no follow line at the end
    finally:
        video.close()


def test_apply_cinematic_transitions_preserves_total_duration(tmp_path):
    from aitihasik_katha.services.video_service import apply_cinematic_transitions, concatenate_videoclips

    c1 = ColorClip(size=(100, 100), color=(200, 20, 20), duration=2.0)
    c2 = ColorClip(size=(100, 100), color=(20, 200, 20), duration=2.0)
    c3 = ColorClip(size=(100, 100), color=(20, 20, 200), duration=2.0)

    transitioned = apply_cinematic_transitions([c1, c2, c3], style="dip_to_black", duration=0.25)
    assert len(transitioned) == 3

    final = concatenate_videoclips(transitioned)
    try:
        assert final.duration == pytest.approx(6.0, abs=0.01)
        # Verify boundary transition: c1 fades at t=1.95, c2 fades in at t=2.05
        mid_before = final.get_frame(1.95)
        assert mid_before[50, 50, 0] < 200  # faded down
        mid_after = final.get_frame(2.05)
        assert mid_after[50, 50, 1] < 200  # fading in
    finally:
        final.close()
        for c in (c1, c2, c3):
            c.close()


def test_build_transition_overlays_optical_dissolve():
    from aitihasik_katha.services.video_service import build_transition_overlays, concatenate_videoclips
    from moviepy import CompositeVideoClip

    c1 = ColorClip(size=(100, 100), color=(255, 0, 0), duration=2.0)
    c2 = ColorClip(size=(100, 100), color=(0, 255, 0), duration=2.0)

    overlays = build_transition_overlays([c1, c2], style="dissolve", duration=0.25)
    assert len(overlays) == 1
    assert overlays[0].duration == pytest.approx(0.25, abs=0.01)

    base = concatenate_videoclips([c1, c2])
    final = CompositeVideoClip([base, *overlays])
    try:
        assert final.duration == pytest.approx(4.0, abs=0.01)
        # Before cut: pure red
        assert final.get_frame(1.9)[50, 50, 0] > 200
        # Mid-dissolve at t=2.125: genuine color blend (both red and green active, not dipped to black!)
        mid = final.get_frame(2.125)[50, 50]
        assert mid[0] > 50  # red fading out
        assert mid[1] > 50  # green showing underneath
        # After dissolve: pure green
        assert final.get_frame(2.3)[50, 50, 1] > 200
    finally:
        final.close()
        base.close()
        for ov in overlays:
            ov.close()
        c1.close()
        c2.close()


def test_build_transition_overlays_film_flash():
    from aitihasik_katha.services.video_service import build_transition_overlays

    c1 = ColorClip(size=(100, 100), color=(50, 50, 50), duration=2.0)
    c2 = ColorClip(size=(100, 100), color=(50, 50, 50), duration=2.0)

    overlays = build_transition_overlays([c1, c2], style="film_flash", duration=0.16)
    assert len(overlays) == 1
    assert overlays[0].duration == pytest.approx(0.16, abs=0.01)
    for ov in overlays:
        ov.close()
    c1.close()
    c2.close()


def test_apply_cinematic_transitions_disabled_when_style_is_none():
    from aitihasik_katha.services.video_service import apply_cinematic_transitions

    c1 = ColorClip(size=(100, 100), color=(200, 20, 20), duration=2.0)
    c2 = ColorClip(size=(100, 100), color=(20, 200, 20), duration=2.0)

    result = apply_cinematic_transitions([c1, c2], style="none")
    assert result == [c1, c2]
    c1.close()
    c2.close()


def test_build_reels_caption_clip_produces_clean_subtitle():
    from aitihasik_katha.services.video_service import _build_reels_caption_clip

    caption = _build_reels_caption_clip("गोरखा दरबार", start_time=0.5, end_time=2.0, video_w=720, video_h=1280)
    try:
        assert caption.duration == pytest.approx(1.5, abs=0.05)
        assert tuple(caption.size) == (720, 1280)
    finally:
        caption.close()


def test_mix_background_music_ducks_under_active_speech(tmp_path):
    import numpy as np
    from moviepy import AudioArrayClip
    from aitihasik_katha.services.video_service import _mix_background_music

    fps = 44100
    # Voice: 1.5s silence + 1.5s active 440Hz speech + 1.5s silence
    silence = np.zeros((int(1.5 * fps), 2), dtype=np.float64)
    speech_t = np.arange(int(1.5 * fps)) / fps
    speech = (0.4 * np.sin(2 * np.pi * 440 * speech_t))[:, None].repeat(2, 1)
    voice_arr = np.concatenate([silence, speech, silence], axis=0)
    voice_clip = AudioArrayClip(voice_arr, fps=fps)

    # Constant 300Hz BGM clip (kept below the 2.4kHz vocal pocket)
    bgm_t = np.arange(int(2.0 * fps)) / fps
    bgm_arr = (0.3 * np.sin(2 * np.pi * 300 * bgm_t))[:, None].repeat(2, 1)
    bgm_path = str(tmp_path / "bgm.wav")
    AudioArrayClip(bgm_arr, fps=fps).write_audiofile(bgm_path, logger=None)

    mixed = _mix_background_music(bgm_path, duration=4.5, voice_clip=voice_clip, fps=fps)
    try:
        out = mixed.to_soundarray(fps=fps)
        # Middle speech window [2.0s..2.5s] should be noticeably quieter than pause window [1.1s..1.35s]
        pause_rms = float(np.sqrt(np.mean(out[int(1.1 * fps):int(1.35 * fps)] ** 2)))
        speech_rms = float(np.sqrt(np.mean(out[int(2.0 * fps):int(2.5 * fps)] ** 2)))
        assert pause_rms > speech_rms * 1.3
    finally:
        mixed.close()
        voice_clip.close()


def test_build_reels_caption_clip_supports_custom_speaker_color():
    from aitihasik_katha.services.video_service import _build_reels_caption_clip

    caption = _build_reels_caption_clip("साँच्चै?", start_time=0.0, end_time=1.0, video_w=720, video_h=1280, color="#FFD166")
    try:
        frame = caption.get_frame(0.5)
        # Non-empty RGBA/RGB mask where yellow tint (R > B) is present
        assert frame.shape[:2] == (1280, 720)
        assert int(frame[:, :, 0].max()) > 200
        assert int(frame[:, :, 0].sum()) > int(frame[:, :, 2].sum())
    finally:
        caption.close()


def test_prepend_cover_frame_places_cover_at_t0_and_preserves_audio(tmp_path):
    import numpy as np
    from PIL import Image
    from moviepy import AudioArrayClip, ColorClip, VideoFileClip
    from aitihasik_katha.services.video_service import prepend_cover_frame

    src_video = str(tmp_path / "src.mp4")
    cover_img = str(tmp_path / "cover.jpg")
    out_video = str(tmp_path / "out.mp4")

    # Blue 360x640 main video with 44.1kHz stereo audio
    audio_samples = np.zeros((44100, 2), dtype=np.float64)
    clip = ColorClip(size=(360, 640), color=(20, 40, 220), duration=1.0).with_audio(
        AudioArrayClip(audio_samples, fps=44100)
    )
    clip.write_videofile(src_video, fps=30, codec="libx264", audio_codec="aac", logger=None)
    clip.close()

    # Solid red 1080x1920 JPEG cover image (different resolution + pixel format)
    Image.new("RGB", (1080, 1920), (230, 30, 30)).save(cover_img, format="JPEG")

    result = prepend_cover_frame(src_video, cover_img, out_video, duration_seconds=0.15)
    assert result == out_video

    verified = VideoFileClip(out_video)
    try:
        assert tuple(verified.size) == (360, 640)
        assert verified.audio is not None
        assert verified.duration == pytest.approx(1.15, abs=0.1)
        frame0 = verified.get_frame(0.0)
        later = verified.get_frame(0.6)
        # Frame 0 is red cover (R >> B); later frame is blue video (B >> R)
        assert float(frame0[:, :, 0].mean()) > 180 and float(frame0[:, :, 2].mean()) < 80
        assert float(later[:, :, 2].mean()) > 180 and float(later[:, :, 0].mean()) < 80
    finally:
        verified.close()
