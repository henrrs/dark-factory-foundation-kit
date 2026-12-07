"""Python authoring surface for the language-independent StepDefinition."""

from importlib import import_module

__version__ = "0.1.0"

_EXPORTS = {
    "step": ("factory.builder", "step"),
    "agent": ("factory.builder", "agent"),
    "human": ("factory.builder", "human"),
    "gate": ("factory.builder", "gate"),
    "build": ("factory.builder", "build"),
    "StepDraft": ("factory.builder", "StepDraft"),
    "Input": ("factory.model", "Input"),
    "Output": ("factory.model", "Output"),
    "Artifact": ("factory.model", "Artifact"),
    "Parameter": ("factory.model", "Parameter"),
    "Result": ("factory.model", "Result"),
    "Rule": ("factory.model", "Rule"),
    "StepOutcome": ("factory.model", "StepOutcome"),
    "StepContext": ("factory.context", "StepContext"),
}

__all__ = sorted(_EXPORTS)


def __getattr__(name):
    try:
        module, attribute = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    return getattr(import_module(module), attribute)

