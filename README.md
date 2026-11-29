<p align="center">
  <img src="docs/logo.png" width="128" alt="Allgreen">
</p>

<h1 align="center">Allgreen</h1>

<p align="center">
  A small control panel for services that run on your own machines.<br>
  Author: <a href="https://github.com/itskovichanton/">Anton Itskovich</a><br>
  <a href="#">Donate</a>
</p>

Allgreen keeps a catalog of services, talks to an agent on each machine, checks health, restarts a failed deploy with backoff, and can send the result to Telegram. The web UI is the operator screen: health, a service card, and a call graph.

It is not Kubernetes. A deploy is a systemd unit or a Docker container whose name starts with `allgreen__`.

## Install with Docker

Docker Compose starts Postgres, Redis, the two APIs, the alert service, and the web UI.

```bash
docker compose pull
docker compose up -d
```

Open http://localhost:3000

| Port | Process |
| --- | --- |
| 3000 | Web UI |
| 8081 | serviceapi, deploys and health |
| 8082 | adminapi, catalog, users, PIN login |
| 8084 | alerts |
| 8000 | GlitchTip (pulled from Docker Hub, image `glitchtip/glitchtip:7`) |

Postgres, Redis, and the GlitchTip database stay on the Compose network. They are not published on the host.

GlitchTip is the error tracker. Open http://localhost:8000 and create the first organization there. Mail is printed to the GlitchTip logs (`EMAIL_URL=consolemail://`). Set `GLITCHTIP_SECRET_KEY` and `GLITCHTIP_DOMAIN` before exposing port 8000. The web UI links issues to `http://localhost:8000` unless `PUBLIC_SENTRY_URL` is set.

The published images use the demo password `allgreen` for Postgres and for the service-to-service accounts. Change `PGPASSWORD`, `SERVICEAPI_AUTH_PASSWORD`, `ADMINAPI_AUTH_PASSWORD`, `JWT_SECRET`, and `AGENT_PASSWORD` before the ports are reachable from anywhere but your machine.

Telegram stays quiet until you set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.

Images, for Docker Hub:

- `itskovichanton/allgreen-serviceapi`
- `itskovichanton/allgreen-adminapi`
- `itskovichanton/allgreen-alerts`
- `itskovichanton/allgreen-web`

Build and push from a machine that has the framework checkout (see below):

```bash
make images
docker login
docker compose push
```

## Layout

| Path | What it is |
| --- | --- |
| `serviceapi/` | Control plane. Agents, health, restarts, internal URLs, call graph. |
| `adminapi/` | Catalog, permissions, PIN login. Deploy actions are forwarded to serviceapi. |
| `alerts/` | `POST /telegram/post`. Message state is in Redis. |
| `web/` | Nuxt UI. |
| `agent/` | shell2http plus bash, installed on each machine. |
| `adminui/` | Flet admin shell a Python service can mount: login, logs, files, users. |
| `sdk/` | Shared library: health endpoint, JWT, SQL log, alert client. |

## Run it on the host

Python 3.12 and the five `mybootstrap_*` packages are required to run the services from source. They are imported, not copied into this repository. The Docker images built by `make images` contain them, so `docker compose up` does not need them on the target machine.

```bash
make dev-db
make config
make web
```

IDEA run configurations live in `.idea/runConfigurations/`. They use `/Library/Frameworks/Python.framework/Versions/3.12/bin/python3`. Point the SDK at your own interpreter if that path is not yours. Each `main.py` adds the service directory and `sdk` to `sys.path`, so `src.allgreen` resolves.

```bash
cd serviceapi && python main.py
cd adminapi && python main.py
cd alerts && python main.py
cd adminui && python main.py
```

`config.yml` is gitignored. `config.template.yml` in each service lists every setting. `make config` writes a local `config.yml` with host `localhost` and password `allgreen`.

## Agent

Install [shell2http](https://github.com/msoap/shell2http) (MIT, not vendored here), copy `agent/` to `/opt/allgreen-agent`, and put the basic-auth user in `/etc/allgreen/agent.env`:

```bash
ALLGREEN_AGENT_USER=agent
ALLGREEN_AGENT_PASSWORD=allgreen
ALLGREEN_AGENT_PORT=4001
```

`agent/allgreen-agent.service` is a systemd unit for that directory. The same user and password go in serviceapi `agent.username` and `agent.password`.

Units and containers the agent reports start with `allgreen__`.

## License

MIT. Copyright Anton Itskovich.
