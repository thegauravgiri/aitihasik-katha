from types import SimpleNamespace

from aitihasik_katha.core.settings import settings
from aitihasik_katha.services import dialogue_service


def test_dialogue_script_roundtrip_and_plain_text():
    script = dialogue_service.DialogueScript(
        topic="Bikram Sambat",
        story_format="banter",
        language="ne",
        setting_hint="chiya_pasal",
        speakers=[
            dialogue_service.DialogueSpeaker(id="a", name="Aarav", role="Host"),
            dialogue_service.DialogueSpeaker(id="b", name="Kiran", role="Friend"),
        ],
        turns=[
            dialogue_service.DialogueTurn(speaker_id="a", text="हामी ५७ वर्ष अगाडि छौँ!", card_title="२०८३ B.S."),
            dialogue_service.DialogueTurn(speaker_id="b", text="साँच्चै हो र?", interrupt=True),
        ],
    )
    reloaded = dialogue_service.DialogueScript.from_dict(script.to_dict())
    assert reloaded.setting_hint == "chiya_pasal"
    assert len(reloaded.speakers) == 2
    assert reloaded.turns[1].interrupt is True
    assert "हामी ५७ वर्ष अगाडि छौँ!" in reloaded.to_plain_text()


def test_write_dialogue_banter_and_revision(monkeypatch):
    monkeypatch.setattr(settings, "USE_WEB_RESEARCH", True)
    monkeypatch.setattr(settings, "USE_STORY_REVIEW", True)

    monkeypatch.setattr(
        dialogue_service,
        "research",
        lambda topic=None: SimpleNamespace(brief="Nepal uses Bikram Sambat 2083 in 2026.", sources=[]),
    )

    good_turns = [
        {"speaker_id": "a", "text": f"यो इतिहासको अचम्मको कुरा सुन्नुस् न नम्बर {i}।", "camera": "two_shot"}
        if i % 2 == 0
        else {"speaker_id": "b", "text": f"पख पख साँच्चै यस्तो भएको थियो र {i}?", "interrupt": True, "expression": "shocked"}
        for i in range(14)
    ]
    # Add Bikram Sambat abbreviation in one turn to check expansion
    good_turns[2]["text"] = "वि.सं. २०८३ को क्यालेन्डर सुन्नुस् न ब्रो।"

    calls = {"gen": 0, "rev": 0}

    def _fake_ask_json(prompt):
        calls["gen"] += 1
        return {
            "setting_hint": "chiya_pasal",
            "speakers": [
                {"id": "a", "name": "Aarav", "role": "Insider", "gender": "male", "voice_archetype": "energetic_male"},
                {"id": "b", "name": "Kiran", "role": "Skeptic", "gender": "male", "voice_archetype": "calm_male"},
            ],
            "turns": good_turns,
        }

    def _fake_review(*args, **kwargs):
        calls["rev"] += 1
        return SimpleNamespace(
            answers_topic=True,
            unsupported_claims=[],
            audience_perspective_fault="",
            weak_hook=False,
            hook_issue="",
            too_educational=False,
            boring_or_lecture_parts=[],
            cringe_or_preachy_parts=[],
            confusing_parts=[],
            missing_cta=False,
            is_too_damn_good=calls["rev"] >= 2,
            actionable_rewrite_notes=["Make turn 2 punchier"] if calls["rev"] == 1 else [],
        )

    monkeypatch.setattr(dialogue_service, "ask_json", _fake_ask_json)
    monkeypatch.setattr(dialogue_service, "review_dialogue", _fake_review)

    script = dialogue_service.write_dialogue(
        topic="Bikram Sambat",
        story_format="banter",
        language="ne",
        additional_prompt="two friends at chiya pasal",
    )

    assert calls["gen"] == 2
    assert calls["rev"] == 2
    assert script.story_format == "banter"
    assert script.speakers[0].caption_color != script.speakers[1].caption_color
    assert "विक्रम संवत् २०८३" in script.turns[2].text
    assert "वि.सं" not in script.turns[2].text
