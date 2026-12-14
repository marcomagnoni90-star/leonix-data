from data_engine.news_sentiment import score_title


def test_war_is_not_inside_warning():
    assert score_title("Fed warning on rates") == 0
    assert score_title("war in the region") < 0


def test_phrase_still_matches_and_case_is_ignored():
    assert score_title("guerra e sanzioni") < 0
    assert score_title("GROWTH surprise") > 0
