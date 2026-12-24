"""Public SDK exports.

Keep the client dependency lazy so dependency-free SDK seams (for example the
PF3 execution-event journal) can be imported by static tooling and tests.
"""

from typing import Any


def __getattr__(name: str) -> Any:
    if name == "NautilusUIClient":
        from .client import NautilusUIClient

        return NautilusUIClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["NautilusUIClient"]
