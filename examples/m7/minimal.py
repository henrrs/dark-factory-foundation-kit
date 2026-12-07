from factory import step

@step(id="text.normalize", version="1.0.0")
def normalize(text: str) -> str:
    return text.strip().lower()
