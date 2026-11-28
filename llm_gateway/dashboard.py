"""Embedded, self-contained HTML dashboard. No JavaScript, no CDN, no dependencies."""

from __future__ import annotations

import html
from pathlib import Path

_STYLE = (
    "body{font-family:system-ui,sans-serif;max-width:64rem;margin:2rem auto;color:#1b1b1b;"
    "h1{border-bottom:2px solid #eee;padding-bottom:.5rem}"
    "table{border-collapse:collapse;width:100%;margin-bottom:1.5rem}"
    "td,th{border:1px solid #ddd;padding:.35rem .6rem;text-align:left}"
    "th{background:#f6f6f6}code{background:#f6f6f6;padding:.1rem .3rem}"
    ".cards{display:flex;gap:1rem;flex-wrap:wrap;margin-bottom:1.5rem}"
    ".card{border:1px solid #ddd;border-radius:6px;padding:.8rem 1.2rem;min-width:8rem}"
    ".card b{display:block;font-size:1.6rem}</style>"
)


def _table(title: str, rows: dict, first: str = "Name") -> str:
    body = "".join(
        f"<tr><td>{html.escape(str(name))}</td><td>{html.escape(str(value))}</td></tr>"
        for name, value in rows.items()
    )
    return f"<h2>{html.escape(title)}</h2><table><tr><th>{first}</th><th>Count</th></tr>{body}</table>"


def _recent(rows: list[dict]) -> str:
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(row.get(key, '')))}</td>" for key in
                         ("ts", "key_hash", "provider", "model", "prompt_tokens", "completion_tokens", "latency", "ok"))
        + "</tr>"
        for row in rows
    )
    return (
        "<h2>Recent requests</h2><table><tr><th>Time</th><th>Client</th><th>Provider</th><th>Model</th>"
        "<th>Prompt</th><th>Completion</th><th>Latency</th><th>OK</th></tr>" + body + "</table>"
    )


def render(summary: dict, recent: list[dict] | None = None) -> str:
    latency = summary.get("latency", {})
    stats = "".join(
        f"<li>{html.escape(str(key))}: {html.escape(str(value))}s</li>" for key, value in latency.items()
    )
    cards = "".join(
        f"<div class='card'>{label}<b>{html.escape(str(summary.get(field, 0)))}</b></div>"
        for label, field in (("Requests", "requests"), ("Errors", "errors"), ("Tokens", "tokens"))
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>LLM Gateway</title><style>" + _STYLE + "</head><body>"
        "<h1>LLM Gateway analytics</h1><div class='cards'>" + cards + "</div>"
        "<h2>Latency</h2><ul>" + stats + "</ul>"
        + _table("By provider", summary.get("by_provider", {}))
        + _table("By model", summary.get("by_model", {}))
        + _table("By client", summary.get("by_key", {}), "Client")
        + _recent(recent or [])
        + "<p><small>Keys are shown as hashes or prefixes only. No secrets are rendered.</small></p>"
        "</body></html>"
    )


def write(summary: dict, path: str | Path, recent: list[dict] | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(summary, recent), encoding="utf-8")
    return target
