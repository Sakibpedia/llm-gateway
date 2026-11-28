# LLM Gateway

**An OpenAI-compatible gateway for API keys you own — routing, budgets, failover and analytics. Zero dependencies.**

This is for keys and endpoints you control. It is deliberately not a scraper of free public LLM endpoints: those usually break provider terms of service and change without notice.

## What it does

- One `/v1/chat/completions` endpoint over any number of OpenAI-compatible providers.
- Routing by priority or observed latency; automatic failover with exponential cooldown.
- Per-client daily token budgets and token-bucket / sliding-window rate limits.
- Append-only JSONL request log with **masked keys** and a `/v1/analytics/summary` endpoint.

## Config

```json
{
  "providers": [
    {"name": "primary", "base_url": "https://api.example.com/v1", "key_env": "PRIMARY_KEY", "models": ["gpt-4o-mini"], "priority": 10},
    {"name": "backup", "base_url": "https://backup.example.com/v1", "key_env": "BACKUP_KEY", "models": ["gpt-4o-mini"], "priority": 20}
  ],
  "budgets": {"my-client": 100000}
}
```

Secrets are read from environment variables named in `key_env`; they never appear in the config or the analytics log.

## Run

```bash
export PRIMARY_KEY=...   # or set the environment variable on Windows
python -m llm_gateway serve --config gateway.json --log gateway.jsonl
python -m llm_gateway check --config gateway.json
python -m llm_gateway summary --log gateway.jsonl
```

Clients identify themselves with `X-API-Key` (or a Bearer token); that value is used for budget/limit accounting and is masked before it is logged.

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -H 'X-API-Key: my-client' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Hello"}]}'
```

## Tests

```bash
python -m unittest discover -s tests
```

No network calls in tests; HTTP and clocks are injected. MIT licensed.
