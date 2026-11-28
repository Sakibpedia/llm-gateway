"""LLM Gateway — an integrated OpenAI-compatible router, analytics engine and dashboard."""

__version__ = "0.2.0"

from .analytics import Analytics
from .auth import ClientStore, hash_key
from .config import Provider, load_config
from .dashboard import render as render_dashboard
from .limits import Budget, SlidingWindow, TokenBucket
from .router import Router
from .server import Gateway, make_handler
from .storage import Storage

__all__ = [
    "Analytics",
    "Budget",
    "ClientStore",
    "Gateway",
    "Provider",
    "Router",
    "SlidingWindow",
    "Storage",
    "TokenBucket",
    "hash_key",
    "load_config",
    "make_handler",
    "render_dashboard",
    "__version__",
]
