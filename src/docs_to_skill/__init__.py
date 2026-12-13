"""Compile a documentation folder into an agent skill, without a model."""

__version__ = "0.1.0"


class UserError(Exception):
    """Wrong use or unreadable input. The CLI prints the message and exits with 2."""


def estimate_tokens(text: str) -> int:
    """An estimate, not a tokenizer: characters divided by four, rounded up."""
    return (len(text) + 3) // 4
