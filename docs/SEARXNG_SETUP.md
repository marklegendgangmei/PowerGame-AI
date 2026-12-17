# SearXNG integration and deployment

POWERGAME AI uses a self-hosted SearXNG instance for web discovery.

## Application connection

Defaults:
- Base URL: `http://127.0.0.1:8080`
- API: `POST /search`
- Request encoding: `application/x-www-form-urlencoded`
- Response: `format=json`
- Category: `general`
- Language: `en`

Environment overrides:

| Variable | Default |
|---|---|
| `SEARXNG_URL` | `http://127.0.0.1:8080` |
| `SEARXNG_TIMEOUT` | `20` seconds |
| `SEARXNG_CATEGORIES` | `general` |
| `SEARXNG_LANGUAGE` | `en` |
| `MAX_SEARXNG_RESPONSE_SIZE` | `2000000` bytes |

Search snippets are discovery metadata only. The research layer must retrieve
the linked webpage before treating its contents as evidence. There is no
automatic fallback to another search provider.

## Enable the JSON API

SearXNG rejects formats that are not enabled in `search.formats`.
Merge `searxng/core-config/settings.yml` into the settings file mounted in
the SearXNG container at `/etc/searxng/settings.yml`.

Do not replace the complete settings file with this small overlay. Retain the
existing secret key, Valkey URL, limiter settings and engine configuration.

The current official Compose layout mounts host configuration from
`searxng/core-config/`. Older deployments may use a different host path;
edit the file actually mounted at `/etc/searxng/settings.yml`.

Restart the existing SearXNG service after changing settings. In the current
official Compose template the core service is named `core`:

```powershell
cd D:\PowerGame-AI\searxng
docker compose restart core
```

If the existing Compose project uses another service name, restart that
service. Do not create a second instance just to enable JSON.

## Official deployment recommendation

For a new container deployment, SearXNG recommends Compose instancing.
Follow its official guide and use the upstream Compose template and
environment example rather than maintaining a hand-built container stack:

- https://docs.searxng.org/admin/installation-docker.html
- https://github.com/searxng/searxng/tree/master/container

This project does not vendor or fork the upstream Compose deployment.

## Direct API request

```powershell
curl.exe -X POST "http://127.0.0.1:8080/search" -H "Accept: application/json" --data-urlencode "q=India China relations" --data-urlencode "format=json" --data-urlencode "categories=general" --data-urlencode "language=en"
```

A successful response is JSON with a top-level `results` array. HTTP 403
usually means JSON is missing from `search.formats`; HTTP 429 indicates
rate limiting. Application diagnostics record request-start, failures and
response-received events without storing the full search query.
