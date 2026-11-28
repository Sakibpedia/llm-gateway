# LLM Gateway

**One OpenAI-compatible endpoint for the LLM providers you pay for — with routing, failover, client auth, persistent budgets, analytics and a built-in dashboard. Zero runtime dependencies.**

This is for keys and endpoints **you control**. It is not a scraper of free public endpoints; provider terms of service and key hygiene come first.

## Why

Putting a provider key directly in an application means no per-client limits, no usage history and no way to fail over. This gateway sits in front: clients get their own keys and budgets, requests are logged to SQLite, and a dead provider is skipped automatically.

## Install

```bash
pip install -e .          # from a clone
# or: pip install llm-gateway   once published
```

Python 3.10+. No third-party packages.

## Configure

Copy `config.example.json` to `gateway.json` and edit it. Secrets are never written there — only the *names* of environment variables:

```json
{
  "providers": [
    {"name": "primary", "base_url": "https://api.example.com/v1",
     "key_env": "PRIMARY_API_KEY", "models": ["gpt-4o-mini"], "priority": 10},
    {"name": "backup", "base_url": "https://backup.example.com/v1",
     "key_env": "BACKUP_API_KEY", "models": ["gpt-4o-mini"], "priority": 20}
  ]
}
```

Environment variables:

| Variable | Purpose |
|---|---|
| `PRIMARY_API_KEY`, … | Actual provider keys, named by `key_env` in the config |
| `GATEWAY_ADMIN_KEY` | Key for `/v1/clients` management endpoints |
| `GATEWAY_BOOTSTRAP_KEY` | First client key, installed automatically on startup |
| `GATEWAY_DEFAULT_BUDGET` | Daily token budget for new clients; `0` = unlimited |
| `GATEWAY_POLICY` | `priority` (default) or `latency` |
| `GATEWAY_KEY_PEPPER` | Change this to invalidate all stored client key hashes |

## Run

```bash
export GATEWAY_ADMIN_KEY='a-long-random-admin-key'
export GATEWAY_BOOTSTRAP_KEY='client-key-1234'
llm-gateway serve --config gateway.json --db gateway.db
```

Or with Docker:

```bash
cp config.example.json gateway.json
docker compose up --build
```

The server listens on `127.0.0.1:8000` by default; Docker publishes `0.0.0.0:8000`. `SIGTERM` and `Ctrl-C` shut it down cleanly.

## Client management

```bash
llm-gateway init-db --db gateway.db
llm-gateway add-client --key my-client-key --label alice --budget 100000
llm-gateway list-clients --db gateway.db
llm-gateway disable-client --key <key-hash-prefix>
```

Keys are stored only as salted-looking HMAC hashes; the clear key is never written to the database or the logs.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/v1/chat/completions` | `X-API-Key` or Bearer | OpenAI-compatible chat, routed with failover |
| GET | `/v1/models` | none | Models offered by configured providers |
| GET | `/health`, `/ready` | none | Liveness and readiness |
| GET | `/v1/analytics/summary` | none | Totals, per-provider/model/client counts, latency percentiles |
| GET | `/v1/requests?limit=50` | none | Recent request rows |
| GET | `/v1/clients` | `X-Admin-Key` | List clients (keys masked) |
| POST | `/v1/clients` | `X-Admin-Key` | Add a client with `{"key":…, "label":…, "budget":…}` |
| POST | `/v1/clients/disable` | `X-Admin-Key` | Disable a client by hash prefix |
| GET | `/dashboard` | none | Embedded HTML dashboard |

Example request:

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -H 'X-API-Key: client-key-1234' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Hello"}]}'
```

Open `http://127.0.0.1:8000/dashboard` for the UI, or generate a static copy with `llm-gateway dashboard --out dashboard.html`.

## What is persisted

`gateway.db` (SQLite) holds clients, request history and per-client daily token usage. Budgets are enforced against `daily_usage`, so they survive restarts. Logs are emitted to stderr as one JSON object per request.

## Tests

```bash
python -m unittest discover -s tests     # 23 tests, including end-to-end HTTP
```

CI runs unit and integration tests on Python 3.10, 3.11 and 3.12. No test makes a network call: upstream responses and HTTP are mocked.

## Limits

- Token counts are estimated (characters ÷ 4), not tokenizer-exact. Use a provider tokenizer for billing.
- The dashboard is intentionally static: no JavaScript and no CDN.
- This is a self-hosted gateway, not a hosted service; you run and secure it.

MIT licensed — see [LICENSE](LICENSE).
