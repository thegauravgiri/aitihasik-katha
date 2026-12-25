import io
import wave

import pytest

from aitihasik_katha.core.settings import settings
from aitihasik_katha.services import audio_service


def _make_wav_bytes(duration_sec: float = 0.6, sample_rate: int = 24000, pad_sec: float = 0.15) -> bytes:
    """Build valid 24 kHz mono PCM WAV bytes with leading/trailing silence around a 440Hz tone."""
    import numpy as np

    pad = np.zeros(int(pad_sec * sample_rate), dtype=np.int16)
    t = np.arange(int(duration_sec * sample_rate)) / float(sample_rate)
    tone = (12000.0 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.int16)
    pcm = np.concatenate([pad, tone, pad])
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_generate_audio_expands_abbreviations(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "google")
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
    monkeypatch.setattr(settings, "TTS_PROVIDER", "google")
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
    monkeypatch.setattr(settings, "TTS_PROVIDER", "google")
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


def test_split_tts_sentences_splits_devanagari_and_punctuation():
    sentences = audio_service._split_tts_sentences(
        "दिन बित्छ। हप्ता बित्छ? वर्ष बित्छ! तर सन् १९५३.५ को कुरा अलग छ।"
    )
    assert sentences == [
        "दिन बित्छ।",
        "हप्ता बित्छ?",
        "वर्ष बित्छ!",
        "तर सन् १९५३.५ को कुरा अलग छ।",
    ]

    long_line = (
        "पहिलो कुरा यो हो, दोस्रो कुरा त्यो हो, तेस्रो कुरा झन् रोचक छ, "
        "चौथो कुरा सुन्दा त छक्क परिन्छ, पाँचौं कुरा इतिहासमा लेखिएको छ।"
    )
    chunks = audio_service._split_tts_sentences(long_line, max_clause_chars=75)
    assert len(chunks) >= 2
    assert all(len(c) <= 75 for c in chunks)


def test_awaj_generate_audio_synthesizes_sentence_by_sentence_cleans_and_stitches(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "awaj")
    monkeypatch.setattr(settings, "AWAJ_TTS_USER", "u-test")
    monkeypatch.setattr(settings, "AWAJ_TTS_PASS", "p-test")

    wav_payload = _make_wav_bytes(duration_sec=0.55, pad_sec=0.25)
    calls = []

    def _fake_post(url, auth=None, data=None, timeout=None):
        calls.append({"url": url, "auth": auth, "data": data, "timeout": timeout})

        class _Resp:
            status_code = 200
            content = wav_payload

        return _Resp()

    monkeypatch.setattr(audio_service.requests, "post", _fake_post)

    out_mp3 = tmp_path / "awaj_story.mp3"
    result = audio_service.generate_audio(
        "वि.सं. २०३० को कथा। यो भिडियो हेर्नुहोस्।",
        str(out_mp3),
        language="ne",
    )

    assert result == str(out_mp3)
    assert out_mp3.exists() and out_mp3.stat().st_size > 1000
    assert len(calls) == 2
    assert calls[0]["url"] == "https://tts.batcave.awaj.ai/tts/generate-from-voice/28f1d397-a551-4107-aff9-0ce50454db05"
    assert calls[0]["auth"] == ("u-test", "p-test")
    assert calls[0]["data"]["num_step"] == "32"
    # Abbreviations are expanded BEFORE splitting so dots inside वि.सं. don't split the sentence.
    assert "विक्रम संवत् २०३०" in calls[0]["data"]["text"]
    assert calls[1]["data"]["text"] == "यो भिडियो हेर्नुहोस्।"

    # Cleaned clips (~0.55s speech each after trimming 0.25s pads + 0.16s gap -> ~1.3s total)
    dur = audio_service.get_audio_duration(str(out_mp3)).total_seconds()
    assert 0.9 < dur < 1.8


def test_awaj_tts_requires_credentials_and_retries_invalid_responses(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "awaj")
    monkeypatch.setattr(settings, "AWAJ_TTS_USER", "")
    monkeypatch.setattr(settings, "AWAJ_TTS_PASS", "")
    monkeypatch.setattr(settings, "TTS_USER", "")
    monkeypatch.setattr(settings, "TTS_PASS", "")
    monkeypatch.delenv("AWAJ_TTS_USER", raising=False)
    monkeypatch.delenv("AWAJ_TTS_PASS", raising=False)
    monkeypatch.delenv("TTS_USER", raising=False)
    monkeypatch.delenv("TTS_PASS", raising=False)

    with pytest.raises(RuntimeError, match="Missing Awaj TTS credentials"):
        audio_service.generate_audio("सगरमाथा।", str(tmp_path / "fail.mp3"))

    monkeypatch.setattr(settings, "AWAJ_TTS_USER", "u")
    monkeypatch.setattr(settings, "AWAJ_TTS_PASS", "p")
    monkeypatch.setattr(audio_service.time, "sleep", lambda _: None)

    wav_payload = _make_wav_bytes()
    replies = [
        (502, b"bad gateway"),
        (200, b"RIFFtiny"),
        (200, wav_payload),
    ]

    def _flaky_post(url, auth=None, data=None, timeout=None):
        code, body = replies.pop(0)

        class _Resp:
            status_code = code
            content = body

        return _Resp()

    monkeypatch.setattr(audio_service.requests, "post", _flaky_post)
    out = audio_service._synthesize_awaj_sentence("परीक्षण।", tmp_path / "retry.wav", max_attempts=4)
    assert open(out, "rb").read() == wav_payload


def test_awaj_synthesize_turn_audio_uses_awaj_voice_and_supports_uuid_override(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "awaj")
    monkeypatch.setattr(settings, "AWAJ_TTS_USER", "u")
    monkeypatch.setattr(settings, "AWAJ_TTS_PASS", "p")

    wav_payload = _make_wav_bytes(duration_sec=0.45, pad_sec=0.05)
    seen_urls = []

    def _fake_post(url, auth=None, data=None, timeout=None):
        seen_urls.append(url)

        class _Resp:
            status_code = 200
            content = wav_payload

        return _Resp()

    monkeypatch.setattr(audio_service.requests, "post", _fake_post)

    audio_service.synthesize_turn_audio("नमस्ते।", str(tmp_path / "t1.mp3"), voice_name="Puck", language="ne")
    custom_uuid = "11111111-2222-3333-4444-555555555555"
    audio_service.synthesize_turn_audio("नमस्ते।", str(tmp_path / "t2.mp3"), voice_name=custom_uuid, language="ne")

    assert seen_urls == [
        "https://tts.batcave.awaj.ai/tts/generate-from-voice/28f1d397-a551-4107-aff9-0ce50454db05",
        f"https://tts.batcave.awaj.ai/tts/generate-from-voice/{custom_uuid}",
    ]
