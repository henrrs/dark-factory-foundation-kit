from factory import step

from .helpers import normalize_text


@step(id="example.multimodule-normalize", version="1.0.0")
def normalize_nested(value: str) -> str:
    return normalize_text(value)
