# Example service

A small Python service that shows how an Allgreen service is put together. It lives in this repository and uses the SDK in `sdk/`.

## What to look at

- `main.py` puts this directory and `sdk/` on `sys.path`, then asks the IoC container for `ExampleApp`.
- `app.py` is the `@bean` application. The `counter` field is why the background thread exists: the container creates every field.
- `frontend/server.py` builds a FastAPI app and calls `InfraFastAPISupport.mount`. That one call adds `/healthcheck`, error handling, request logging, and, because `infra.webui_on` is true, the admin UI.
- `frontend/home.py` is the product body of that admin. It is a `MainContent` bean registered after `adminui` bootstrap, so the home page shows Start and Stop instead of the default gallery. The buttons call the same `Counter` the HTTP routes use.
- `backend/counter.py` is a `@threaded` loop. While the counter is started it moves from 1 to 100 and back to 1, once every 10 seconds, and records a moment. Moments live in Redis. `/healthcheck` warns when the moment is older than 10 seconds. The warning text is `Counter has not been updated for 10 seconds`.

## HTTP

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/counter/start` | Start the counter and record the moment |
| POST | `/counter/stop` | Stop the counter. After 10 seconds `/healthcheck` shows the warning |
| GET | `/healthcheck` | Readiness, including overdue moments |
| GET | `/` | Admin UI. Sign in with an Allgreen username and PIN (permission `service_adminui`), or with a local account added on the Users page. Home has Start and Stop for the counter |

## Run

The service is the Compose service `example` (profile `example`, port 8090). From the repository root, with the stack already up:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml --profile example up -d --build example
```

It is registered in `service` as `example`. The user `admin` has the role `admin` on it and every permission.
