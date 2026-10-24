from datetime import timedelta

from aitihasik_katha.services.subtitle_service import get_subtitle


class _FakeWord:
    def __init__(self, word: str, start: float, end: float):
        self.word = word
        self.start_offset = timedelta(seconds=start)
        self.end_offset = timedelta(seconds=end)


class _FakeAlternative:
    def __init__(self, words: list[_FakeWord]):
        self.words = words


class _FakeResult:
    def __init__(self, words: list[_FakeWord]):
        self.alternatives = [_FakeAlternative(words)]


class _FakeResponse:
    def __init__(self, results: list[_FakeResult]):
        self.results = results


def test_get_subtitle_flattens_word_level_timings_across_results():
    response = _FakeResponse(
        [
            _FakeResult([_FakeWord("hello", 0.0, 0.5), _FakeWord("world", 0.5, 1.2)]),
            _FakeResult([_FakeWord("again", 1.2, 1.8)]),
        ]
    )

    assert get_subtitle(response) == [
        ((0.0, 0.5), "hello"),
        ((0.5, 1.2), "world"),
        ((1.2, 1.8), "again"),
    ]


def test_get_subtitle_returns_empty_list_for_no_results():
    assert get_subtitle(_FakeResponse([])) == []


def test_get_subtitle_converts_full_stops_after_nepali_to_purna_biram():
    response = _FakeResponse(
        [
            _FakeResult([_FakeWord("खान्छन्.", 3.8, 4.1), _FakeWord("बस्छन् .", 15.6, 16.3)]),
        ]
    )

    assert get_subtitle(response) == [
        ((3.8, 4.1), "खान्छन्।"),
        ((15.6, 16.3), "बस्छन्।"),
    ]


def test_generate_transcription_configures_language_codes(monkeypatch):
    from aitihasik_katha.services import subtitle_service

    captured = []

    class _FakeOp:
        def result(self, timeout=None):
            res = _FakeResponse([])
            return type("_R", (), {"results": {"gs://fake/audio.mp3": type("_T", (), {"transcript": res})()}})()

    class _FakeClient:
        def batch_recognize(self, request):
            captured.append(list(request.config.language_codes))
            return _FakeOp()

    monkeypatch.setattr(subtitle_service, "_get_client", lambda: _FakeClient())

    subtitle_service._generate_transcription("gs://fake/audio.mp3", language="en")
    subtitle_service._generate_transcription("gs://fake/audio.mp3", language="hi")
    subtitle_service._generate_transcription("gs://fake/audio.mp3", language="ne")

    assert captured == [["en-US"], ["hi-IN"], ["ne-NP"]]
