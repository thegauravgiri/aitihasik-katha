from aitihasik_katha.utils.nepali import (
    bookish_words,
    expand_nepali_abbreviations,
    long_sentences,
    nepali_punctuation,
    stray_characters,
)


def test_full_stops_after_nepali_become_purna_biram():
    assert nepali_punctuation("यो राम्रो छ. अर्को वाक्य छ.") == "यो राम्रो छ। अर्को वाक्य छ।"
    assert nepali_punctuation("खान्छन्.") == "खान्छन्।"
    assert nepali_punctuation("बस्छन् .") == "बस्छन्।"
    assert nepali_punctuation("बस्छन्..") == "बस्छन्।"
    assert nepali_punctuation("४.५ प्रतिशत भयो.") == "४.५ प्रतिशत भयो।"
    assert nepali_punctuation("वि.सं. २०३० मा यस्तो भयो.") == "वि.सं. २०३० मा यस्तो भयो।"
    assert nepali_punctuation("डा. राम आए.") == "डा. राम आए।"


def test_full_stops_in_english_numbers_and_links_are_left_alone():
    text = "Photo by Mr. Shah. Read more at nepal.com. Price 4.5 rupees. यो नेपाली छ."

    assert nepali_punctuation(text) == "Photo by Mr. Shah. Read more at nepal.com. Price 4.5 rupees. यो नेपाली छ।"


def test_question_marks_and_existing_purna_biram_are_untouched():
    assert nepali_punctuation("के हो? यो हो।") == "के हो? यो हो।"


def test_bookish_words_are_reported_with_the_plain_word():
    found = bookish_words("किंवदन्ती अनुसार यो राजा दिवंगत भए")

    assert any(f.startswith("किंवदन्ती") and "भनिन्छ" in f for f in found)
    assert any(f.startswith("दिवंगत") and "मरिसकेका" in f for f in found)


def test_plain_spoken_nepali_has_no_bookish_words():
    assert bookish_words("मान्छेहरू भन्छन् राजाले चरा उडाउन रोक लगाए") == []


def test_long_sentences_are_found():
    text = "छोटो वाक्य छ। " + " ".join(["शब्द"] * 15) + "। फेरि छोटो।"

    assert long_sentences(text) == [" ".join(["शब्द"] * 15)]


def test_letters_from_other_scripts_are_found():
    assert stray_characters("चङ्गा र पिङबिनाको दसैँ त अधուրो नै हुन्छ") == ["ո", "ւ", "ր"]


def test_nepali_english_digits_and_punctuation_are_not_stray():
    assert stray_characters("दसैँ 2026 — Dashain! #Nepal @aitihasik_katha ? । 🪁") == []


def test_expand_nepali_abbreviations_converts_vi_sam_to_bikram_sambat():
    assert expand_nepali_abbreviations("वि.सं. २०३० जेठ २८ मा") == "विक्रम संवत् २०३० जेठ २८ मा"
    assert expand_nepali_abbreviations("वि.सं २०३० मा") == "विक्रम संवत् २०३० मा"
    assert expand_nepali_abbreviations("वि. सं. २००७ सालमा") == "विक्रम संवत् २००७ सालमा"
    assert expand_nepali_abbreviations("वि.सं। २०३०") == "विक्रम संवत् २०३०"
    assert expand_nepali_abbreviations("विसंगति र विकृति") == "विसंगति र विकृति"


def test_expand_nepali_abbreviations_converts_other_titles():
    assert expand_nepali_abbreviations("इ.सं. १९७३ मा") == "ईस्वी संवत् १९७३ मा"
    assert expand_nepali_abbreviations("डा. राम") == "डाक्टर राम"
    assert expand_nepali_abbreviations("प्लेन नं. ३") == "प्लेन नम्बर ३"
