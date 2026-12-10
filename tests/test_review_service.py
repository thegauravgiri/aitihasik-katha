import pytest

from aitihasik_katha.services import review_service


def test_reply_is_turned_into_a_review(monkeypatch):
    prompts = []

    def _ask(prompt):
        prompts.append(prompt)
        return {
            "answers_topic": False,
            "unsupported_claims": ["built in 1832", " "],
            "weak_hook": True,
            "hook_issue": "it opens with scenery",
        }

    monkeypatch.setattr(review_service, "ask_json", _ask)

    review = review_service.review_story("Why kites?", "a story", "a brief")

    assert review.answers_topic is False
    assert review.unsupported_claims == ["built in 1832"]
    assert review.weak_hook is True
    assert review.hook_issue == "it opens with scenery"
    assert "Why kites?" in prompts[0] and "a story" in prompts[0] and "a brief" in prompts[0]


def test_missing_fields_default_to_a_passing_review(monkeypatch):
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: {})

    review = review_service.review_story(None, "a story", "")

    assert review.answers_topic is True
    assert review.unsupported_claims == []
    assert review.weak_hook is False
    assert review.missing_cta is False
    assert review.too_educational is False


def test_missing_cta_is_flagged(monkeypatch):
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: {"missing_cta": True})
    review = review_service.review_story("t", "s", "b")
    assert review.missing_cta is True


def test_too_educational_is_flagged(monkeypatch):
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: {"too_educational": True})
    review = review_service.review_story("t", "s", "b")
    assert review.too_educational is True



def test_an_unexpected_reply_is_an_error(monkeypatch):
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: ["not", "an", "object"])
    monkeypatch.setattr("aitihasik_katha.utils.retry.time.sleep", lambda seconds: None)

    with pytest.raises(ValueError, match="unexpected shape"):
        review_service.review_story("t", "s", "b")


def test_confusing_parts_are_read_from_the_reply(monkeypatch):
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: {"confusing_parts": ["वाक्य एक", " ", "वाक्य दुई"]})

    assert review_service.review_story("t", "s", "b").confusing_parts == ["वाक्य एक", "वाक्य दुई"]


def test_the_reviewer_judges_from_the_view_of_a_viewer_who_knows_no_history(monkeypatch):
    prompts = []
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: prompts.append(prompt) or {})

    review_service.review_story("t", "s", "b")

    assert "knows no history" in prompts[0]


def test_audience_perspective_fault_is_flagged(monkeypatch):
    monkeypatch.setattr(
        review_service,
        "ask_json",
        lambda prompt: {
            "audience_perspective_fault": "Treats viewers as tourists entering Nepal",
            "virality_score": 6.0,
            "is_too_damn_good": True,
        },
    )
    review = review_service.review_story("t", "s", "b", language="ne")
    assert review.audience_perspective_fault == "Treats viewers as tourists entering Nepal"
    assert review.is_too_damn_good is False  # Guardrail prevents flawed script from being too damn good
    assert review.virality_score == 6.0


def test_is_too_damn_good_requires_clean_record_and_high_score(monkeypatch):
    monkeypatch.setattr(
        review_service,
        "ask_json",
        lambda prompt: {
            "answers_topic": True,
            "weak_hook": False,
            "audience_perspective_fault": "",
            "too_educational": False,
            "boring_or_lecture_parts": [],
            "cringe_or_preachy_parts": [],
            "unsupported_claims": [],
            "confusing_parts": [],
            "missing_cta": False,
            "virality_score": 9.2,
            "is_too_damn_good": True,
            "actionable_rewrite_notes": [],
        },
    )
    review = review_service.review_story("t", "s", "b", language="ne")
    assert review.is_too_damn_good is True
    assert review.virality_score == 9.2


def test_boring_and_cringe_parts_are_extracted(monkeypatch):
    monkeypatch.setattr(
        review_service,
        "ask_json",
        lambda prompt: {
            "boring_or_lecture_parts": ["lecture paragraph 1"],
            "cringe_or_preachy_parts": ["moralizing sentence"],
            "actionable_rewrite_notes": ["make it thrilling"],
        },
    )
    review = review_service.review_story("t", "s", "b")
    assert review.boring_or_lecture_parts == ["lecture paragraph 1"]
    assert review.cringe_or_preachy_parts == ["moralizing sentence"]
    assert review.actionable_rewrite_notes == ["make it thrilling"]
    assert review.is_too_damn_good is False


def test_additional_prompt_is_injected_into_review_prompt(monkeypatch):
    prompts = []
    monkeypatch.setattr(review_service, "ask_json", lambda prompt: prompts.append(prompt) or {})

    review_service.review_story("t", "s", "b", additional_prompt="make a brain rot content that will go viral")

    assert "make a brain rot content that will go viral" in prompts[0]
    assert "USER DIRECTION COMPLIANCE" in prompts[0]
