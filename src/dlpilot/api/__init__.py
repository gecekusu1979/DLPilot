from .server import create_app

__all__ = ["app", "create_app"]


def __getattr__(name: str):
    # Lazy: `from dlpilot.api import app` builds the app only when asked for.
    if name == "app":
        from . import server
        return server.app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
