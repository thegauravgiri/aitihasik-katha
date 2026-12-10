from aitihasik_katha.services import audio_service


def test_generate_audio_expands_abbreviations(monkeypatch, tmp_path):
    captured = {}

    def _fake_synthesize(synthesis_input, voice, audio_config):
        captured["input_text"] = synthesis_input.text

        class _Resp:
            audio_content = b"fake-audio-bytes"

        return _Resp()

    monkeypatch.setattr(audio_service, "_synthesize_speech", _fake_synthesize)
    out_path = str(tmp_path / "out.mp3")

    audio_service.generate_audio("वि.सं. २०३० जेठ २८ मा", out_path)

    assert "विक्रम संवत् २०३०" in captured["input_text"]
    assert "वि.सं" not in captured["input_text"]


def test_generate_audio_selects_multilingual_voices(monkeypatch, tmp_path):
    voices = []

    def _fake_synthesize(synthesis_input, voice, audio_config):
        voices.append((voice.language_code, voice.name))

        class _Resp:
            audio_content = b"fake-audio-bytes"

        return _Resp()

    monkeypatch.setattr(audio_service, "_synthesize_speech", _fake_synthesize)
    out_path = str(tmp_path / "out.mp3")

    audio_service.generate_audio("Hello world", out_path, language="en")
    audio_service.generate_audio("Namaste", out_path, language="hi")
    audio_service.generate_audio("Katha", out_path, language="ne")

    assert voices == [
        ("en-US", "Puck"),
        ("hi-IN", "Kore"),
        ("ne-NP", "Charon"),
    ]


def test_generate_dialogue_audio_assigns_distinct_voices_and_stitches(monkeypatch, tmp_path):
    import numpy as np
    from moviepy import AudioArrayClip
    from aitihasik_katha.services.dialogue_service import DialogueSpeaker, DialogueTurn

    seen_voices = []

    def _fake_synthesize_turn(text, output_path, voice_name, language=None, delivery_prompt=None, additional_prompt=None):
        seen_voices.append(voice_name)
        fps = 44100
        t = np.arange(int(0.7 * fps)) / fps
        arr = (0.3 * np.sin(2 * np.pi * 440 * t))[:, None].repeat(2, 1)
        clip = AudioArrayClip(arr, fps=fps)
        clip.write_audiofile(output_path, codec="libmp3lame", logger=None)
        clip.close()
        return output_path

    monkeypatch.setattr(audio_service, "synthesize_turn_audio", _fake_synthesize_turn)

    speakers = [
        DialogueSpeaker(id="a", name="Aarav", role="Host", voice_archetype="energetic_male", caption_color="#FFFFFF"),
        DialogueSpeaker(id="b", name="Kiran", role="Friend", voice_archetype="energetic_male", caption_color="#FFD166"),
    ]
    turns = [
        DialogueTurn(speaker_id="a", text="यो सुन न"),
        DialogueTurn(speaker_id="b", text="के भयो?", interrupt=True),
    ]
    out_mp3 = tmp_path / "story.mp3"
    result_path, timings = audio_service.generate_dialogue_audio(turns, speakers, tmp_path, out_mp3, language="ne")

    assert result_path == str(out_mp3)
    assert out_mp3.exists()
    assert len(set(seen_voices)) == 2
    assert len(timings) == 2
    # Interrupt overlaps previous turn by ~45ms
    assert timings[1]["start"] < timings[0]["end"]


def test_compress_internal_silences_shortens_long_mid_pause():
    import numpy as np

    fps = 16000
    tone = (0.3 * np.sin(2 * np.pi * 440 * np.arange(int(0.4 * fps)) / fps))[:, None].repeat(2, axis=1)
    gap = np.zeros((int(1.2 * fps), 2), dtype=np.float64)
    raw = np.concatenate([tone, gap, tone], axis=0)

    compressed = audio_service._compress_internal_silences(raw, fps)
    # 0.4 + 1.2 + 0.4 = 2.0s should shrink cleanly to ~1.04s
    assert len(compressed) / fps < 1.25


def test_generate_dialogue_audio_retries_bloated_turn_and_builds_subtitles(monkeypatch, tmp_path):
    import numpy as np
    from moviepy import AudioArrayClip
    from aitihasik_katha.services.dialogue_service import DialogueSpeaker, DialogueTurn

    attempts = []

    def _fake_synthesize_turn(text, output_path, voice_name, language=None, delivery_prompt=None, additional_prompt=None):
        attempts.append((text, delivery_prompt))
        fps = 44100
        # First attempt returns bloated 8.0s clip for a 3-word line -> must trigger retry!
        dur = 8.0 if len(attempts) == 1 else 0.9
        t = np.arange(int(dur * fps)) / fps
        arr = (0.25 * np.sin(2 * np.pi * 440 * t))[:, None].repeat(2, 1)
        clip = AudioArrayClip(arr, fps=fps)
        clip.write_audiofile(output_path, codec="libmp3lame", logger=None)
        clip.close()
        return output_path

    monkeypatch.setattr(audio_service, "synthesize_turn_audio", _fake_synthesize_turn)

    speakers = [DialogueSpeaker(id="a", name="A", role="Host", caption_color="#FFFFFF")]
    turns = [DialogueTurn(speaker_id="a", text="यो के भयो र")]
    out_mp3 = tmp_path / "story.mp3"

    _, timings = audio_service.generate_dialogue_audio(turns, speakers, tmp_path, out_mp3, language="ne")
    assert len(attempts) == 2
    assert timings[0]["duration"] < 2.0

    subs = audio_service.build_dialogue_subtitles(timings, words_per_chunk=3, language="ne")
    assert len(subs) >= 1
    assert subs[0][2] == "#FFFFFF"
    joined = " ".join(s[1] for s in subs)
    assert "यो" in joined and "भयो" in joined


def test_build_dialogue_subtitles_aligns_via_acoustic_energy_cdf(tmp_path):
    import numpy as np
    from moviepy import AudioArrayClip

    # 0.5s active speech + 1.5s silence + 0.5s active speech (total 2.5s)
    fps = 16000
    speech1 = (0.3 * np.sin(2 * np.pi * 440 * np.arange(int(0.5 * fps)) / fps))[:, None].repeat(2, axis=1)
    silence = np.zeros((int(1.5 * fps), 2), dtype=np.float64)
    speech2 = (0.3 * np.sin(2 * np.pi * 440 * np.arange(int(0.5 * fps)) / fps))[:, None].repeat(2, axis=1)
    wav_path = tmp_path / "split.mp3"
    clip = AudioArrayClip(np.concatenate([speech1, silence, speech2], axis=0), fps=fps)
    clip.write_audiofile(str(wav_path), codec="libmp3lame", logger=None)
    clip.close()

    timings = [
        {
            "index": 0,
            "speaker_id": "a",
            "caption_color": "#FFFFFF",
            "text": "कख गघ चछ जझ टठ डढ",
            "start": 0.0,
            "end": 2.5,
            "duration": 2.5,
            "audio_path": str(wav_path),
        }
    ]
    subs = audio_service.build_dialogue_subtitles(timings, words_per_chunk=3, language="ne")
    assert len(subs) == 2
    # Chunk 1 sits in the first burst (~0.0..0.55s); Chunk 2 jumps past the 1.5s pause (~1.95..2.5s)!
    assert subs[0][0][1] < 0.85
    assert subs[1][0][0] > 1.75


def test_synthesize_turn_audio_maps_additional_prompt_safely(monkeypatch, tmp_path):
    captured_prompts = []

    def _fake_synthesize(synthesis_input, voice, audio_config):
        captured_prompts.append(synthesis_input.prompt)

        class _Resp:
            audio_content = b"fake-audio-bytes"

        return _Resp()

    monkeypatch.setattr(audio_service, "_synthesize_speech", _fake_synthesize)

    brainrot_directive = "make a brain rot content with skibidi no cap sigma aura slang"
    audio_service.synthesize_turn_audio(
        text="ब्रो क्या भयो!",
        output_path=str(tmp_path / "turn.mp3"),
        voice_name="Puck",
        language="ne",
        delivery_prompt="excited",
        additional_prompt=brainrot_directive,
    )
    audio_service.generate_audio(
        text="नेपालको इतिहास",
        output_path=str(tmp_path / "narration.mp3"),
        language="ne",
        additional_prompt=brainrot_directive,
    )

    assert len(captured_prompts) == 2
    turn_prompt, narr_prompt = captured_prompts
    for prompt in (turn_prompt, narr_prompt):
        assert "skibidi" not in prompt.lower()
        assert "brain rot" not in prompt.lower()
        assert "overall vibe" not in prompt.lower()
        assert "Fast, punchy, high-energy vocal pace." in prompt
    assert len(turn_prompt) < 200
