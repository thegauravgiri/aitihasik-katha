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
