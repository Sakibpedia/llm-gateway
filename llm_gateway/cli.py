"""Command-line entry point for the integrated gateway."""

from __future__ import annotations

import argparse
import json
import os
import signal
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from .auth import ClientStore
from .config import load_config
from .dashboard import write as write_dashboard
from .server import Gateway, make_handler
from .storage import Storage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llm-gateway", description="OpenAI-compatible LLM gateway with analytics")
    parser.add_argument("command", choices=[
        "serve", "check", "summary", "dashboard", "init-db", "add-client", "list-clients", "disable-client",
    ])
    parser.add_argument("--config", type=Path, default=Path("gateway.json"))
    parser.add_argument("--db", type=Path, default=Path("gateway.db"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--key", default=None, help="client key to add or disable")
    parser.add_argument("--label", default="client")
    parser.add_argument("--budget", type=int, default=0, help="daily token budget; 0 = unlimited")
    parser.add_argument("--out", type=Path, default=Path("dashboard.html"))
    return parser


def _gateway(args: argparse.Namespace) -> Gateway:
    providers, budgets = load_config(args.config)
    storage = Storage(args.db)
    clients = ClientStore(storage)
    return Gateway(
        providers, storage, clients,
        policy=os.environ.get("GATEWAY_POLICY", "priority"),
        admin_key=os.environ.get("GATEWAY_ADMIN_KEY", ""),
        budget_default=int(os.environ.get("GATEWAY_DEFAULT_BUDGET", "0")),
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "init-db":
        Storage(args.db).close()
        print(f"initialised {args.db}")
        return 0

    if args.command in ("add-client", "list-clients", "disable-client"):
        clients = ClientStore(Storage(args.db))
        if args.command == "add-client":
            if not args.key:
                print("add-client needs --key")
                return 2
            print(json.dumps(clients.add(args.key, args.label, args.budget)))
        elif args.command == "list-clients":
            print(json.dumps(clients.list(), indent=2))
        else:
            if not args.key:
                print("disable-client needs --key")
                return 2
            print(json.dumps({"disabled": clients.disable(args.key)}))
        return 0

    if args.command == "dashboard":
        gateway = _gateway(args)
        path = write_dashboard(gateway.summary(), args.out, gateway.storage.requests(50))
        print(f"wrote {path}")
        return 0

    if args.command == "summary":
        print(json.dumps(_gateway(args).summary(), indent=2))
        return 0

    if args.command == "check":
        providers, budgets = load_config(args.config)
        for provider in providers:
            print(f"{provider.name}: key={'set' if provider.key else 'MISSING'} models={','.join(provider.models) or 'any'}")
        return 0

    try:
        gateway = _gateway(args)
    except (OSError, ValueError) as exc:
        print(f"llm-gateway: {exc}")
        return 2

    bootstrap = ClientStore(gateway.storage).bootstrap(
        os.environ.get("GATEWAY_BOOTSTRAP_KEY", ""), int(os.environ.get("GATEWAY_DEFAULT_BUDGET", "0"))
    )
    if bootstrap:
        print("bootstrap client installed")
    if not gateway.clients.list():
        print("no clients configured: set GATEWAY_BOOTSTRAP_KEY or run add-client")
        return 2

    server = ThreadingHTTPServer((args.host, args.port), make_handler(gateway))

    def stop(*_: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"serving on http://{args.host}:{args.port}; dashboard at /dashboard", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        gateway.storage.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
