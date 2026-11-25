from quipkey.config import DEFAULT_CONFIG
from quipkey.text import clean_text, finish, short_mic_name, style_of

CFG = dict(DEFAULT_CONFIG)


def typed(text, cfg=CFG):
    return finish(clean_text(text, cfg), cfg)


def test_fillers_removed_and_capitalized():
    assert typed("um so I think, uh, we should go") == "So I think, we should go "


def test_no_trailing_space_option():
    assert typed("hello", {**CFG, "trailing_space": False}) == "Hello"


def test_verbatim_keeps_everything():
    cfg = {**CFG, "style": "verbatim", "trailing_space": False}
    assert typed("um hello I I think", cfg) == "um hello I I think"


def test_stutters_removed():
    assert clean_text("I I think the, the plan works", CFG) == "I think the plan works"
    assert clean_text("we we we should go", CFG) == "We should go"


def test_deliberate_doubles_kept():
    assert clean_text("I know that that is true", CFG) == "I know that that is true"
    assert clean_text("it is very very good", CFG) == "It is very very good"


def test_words_containing_fillers_survive():
    assert typed("The umbrella and the hummingbird") == "The umbrella and the hummingbird "
    assert clean_text("Ahmed erred here", CFG) == "Ahmed erred here"


def test_empty_stays_empty():
    assert typed("  ") == ""
    assert typed("um") == ""


def test_unknown_style_means_clean():
    assert style_of({"style": "fancy"}) == "clean"
    assert style_of({"style": "Polished"}) == "polished"


def test_short_mic_name():
    assert short_mic_name("Microphone (6- Antlion Wireless Microphone)") == "Antlion Wireless Microphone"
    assert short_mic_name("Built-in mic") == "Built-in mic"
    assert short_mic_name("Microphone (C922 Pro Stream Web") == "C922 Pro Stream Web"
