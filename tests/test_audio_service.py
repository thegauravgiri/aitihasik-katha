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
