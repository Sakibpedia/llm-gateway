"""Command-line entry point for the gateway."""

from __future__ import annotations

import argparse
import json
from http.server import ThreadingHTTPServer
from pathlib import Path

from .analytics import Analytics
from .config import load_config
from .limits import Budget, SlidingWindow
from .router import Router
from .server import make_handler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llm-gateway", description="OpenAI-compatible LLM gateway")
    parser.add_argument("command", choices=["serve", "check", "summary"])
    parser.add_argument("--config", type=Path, default=Path("gateway.json"))
    parser.add_argument("--log", type=Path, default=Path("gateway.jsonl"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        providers, limits = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"llm-gateway: {exc}")
        return 2
    if args.command == "check":
        for provider in providers:
            print(f"{provider.name}: key={'set' if provider.key else 'MISSING'} models={','.join(provider.models) or 'any'}")
        return 0
    if args.command == "summary":
        print(json.dumps(Analytics(args.log).summary(), indent=2))
        return 0
    router = Router(providers)
    handler = make_handler(router, Analytics(args.log), Budget(limits), SlidingWindow(limit=60))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"serving on http://{args.host}:{args.port}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
