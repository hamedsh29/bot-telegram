from datetime import date

from app.bot.language_tools import (WORDS, QUIZZES, PHRASEBOOK, WORD_RELATIONS, SCENARIOS, READING_TASKS, WRITING_PROMPTS, lookup_word, word_of_day, _normalise, assess_scenario_reply, review_writing)


def test_dictionary_searches_both_directions_and_examples():
    english = lookup_word("teacher")
    persian = lookup_word("معلم")
    assert english and persian
    assert english[0][0] == "teacher"
    assert persian[0][1] == "معلم"
    assert english[0][2] == "Our teacher is kind."


def test_dictionary_normalizes_persian_arabic_characters_and_spaces():
    assert _normalise("  كتاب  ") == "کتاب"
    assert _normalise("  GOOD   BYE ") == "good bye"


def test_word_of_day_is_deterministic_for_a_date():
    assert word_of_day(date(2026, 12, 30)) == word_of_day(date(2026, 12, 30))
    assert len(WORDS) >= 45


def test_quiz_questions_have_valid_answer_indexes():
    for questions in QUIZZES.values():
        assert len(questions) >= 5
        for _question, options, answer, _explanation in questions:
            assert len(options) >= 2
            assert 0 <= answer < len(options)



def test_sentence_building_quiz_has_valid_questions():
    assert len(QUIZZES["sentence"]) >= 5
    for _question, options, answer, _explanation in QUIZZES["sentence"]:
        assert len(options) == 4
        assert 0 <= answer < len(options)


def test_phrasebook_has_five_practical_categories_and_translations():
    assert {"daily", "travel", "restaurant", "shopping", "work"} == set(PHRASEBOOK)
    for phrases in PHRASEBOOK.values():
        assert len(phrases) >= 5
        for english, persian, context in phrases:
            assert english and persian and context


def test_synonym_and_antonym_data_is_curated_and_nonempty():
    assert WORD_RELATIONS
    for word, (synonyms, antonyms) in WORD_RELATIONS.items():
        assert word in {row[0] for row in WORDS}
        assert synonyms.strip() and antonyms.strip()


def test_dictionary_relation_lookup_is_case_insensitive():
    match = lookup_word("RELIABLE")
    assert match and WORD_RELATIONS[match[0][0]][0] == "trustworthy, dependable"


def test_scenario_practice_covers_four_real_life_contexts():
    assert {"cafe", "shop", "travel", "interview"} == set(SCENARIOS)
    for scenario in SCENARIOS.values():
        assert len(scenario["turns"]) == 3
        for prompt, keywords, hint in scenario["turns"]:
            assert prompt and keywords and hint


def test_scenario_feedback_is_rule_based_and_nonempty():
    assert "مرتبط" in assess_scenario_reply("I'd like a coffee, please", ("coffee",))
    assert "کوتاه" in assess_scenario_reply("yes", ("yes",))


def test_reading_comprehension_has_multiple_passages_and_valid_answers():
    assert len(READING_TASKS) >= 3
    for task in READING_TASKS:
        assert task["passage"] and task["question"]
        assert 0 <= task["answer"] < len(task["options"])


def test_writing_practice_has_prompts_and_basic_feedback():
    assert len(WRITING_PROMPTS) >= 3
    feedback = review_writing("i am student and he go to school")
    assert any("بزرگ" in item for item in feedback)
    assert any("goes" in item for item in feedback)
