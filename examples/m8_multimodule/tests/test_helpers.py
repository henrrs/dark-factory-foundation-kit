from examples.m8_multimodule.helpers import normalize_text


def test_normalize_text():
    assert normalize_text("  HELLO ") == "hello"
