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
curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/master/install.sh -o install.sh && sh install.sh
```

That downloads only `docker-compose.yml` into `./allgreen`, writes `.env`, pulls the images, and starts the stack. It does not clone the repository. Run it in a terminal: if Postgres, Redis, RabbitMQ, or GlitchTip is already running and its port is published, the script asks whether to use that container. A piped `curl | sh` has no terminal, so it starts its own Postgres, Redis, and GlitchTip and leaves RabbitMQ off. The script prints the admin PIN. Sign in at http://localhost:3000 as `admin`. A second run in that directory keeps the existing `.env`.

RabbitMQ carries the optional error queue. The API runs without it. The installer starts a broker only when you say yes, or points `RABBIT_HOST` at one that is already published (often port 5672).

Postgres and the GlitchTip database stay on the Compose network. They are not published on the host. To inspect them from the host, add a gitignored `docker-compose.override.yml` that publishes `5432` only on `127.0.0.1`.

| Port | Process |
| --- | --- |
| 3000 | Web UI |
| 8081 | serviceapi, deploys and health |
| 8082 | adminapi, catalog, users, PIN login |
| 8084 | alerts |
| 8000 | GlitchTip (pulled from Docker Hub, image `glitchtip/glitchtip:7`) |

GlitchTip is the error tracker. Open http://localhost:8000 and create the first organization there. Mail is printed to the GlitchTip logs (`EMAIL_URL=consolemail://`). Set `GLITCHTIP_SECRET_KEY` and `GLITCHTIP_DOMAIN` before exposing port 8000. The web UI links issues to `http://localhost:8000` unless `PUBLIC_SENTRY_URL` is set.

`.env` is the only place for passwords. Compose refuses to start when `ALLGREEN_PASSWORD`, `ALLGREEN_ADMIN_PIN`, `JWT_SECRET`, or `GLITCHTIP_SECRET_KEY` is missing. The same `ALLGREEN_PASSWORD` is the Postgres password, the GlitchTip database password, the service-to-service password, and the agent password. Put that agent password in `/etc/allgreen/agent.env` on each machine.

Telegram stays quiet until you set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.

Images, for Docker Hub:

- `monako9255/allgreen-serviceapi`
- `monako9255/allgreen-adminapi`
- `monako9255/allgreen-alerts`
- `monako9255/allgreen-web`

Build and push from a machine that has the framework checkout (see below). Log in once with `docker login`, then:

```bash
./dockerhub.publish.sh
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

On each Linux machine that runs deploys, install the agent from `agent/`:

```bash
sudo ./install.sh
```

It asks for the directory (default `/opt/allgreen-agent`) and the port (default `4001`, and it tells you if that port is taken). The password must match `ALLGREEN_PASSWORD` on the control plane. Details are in `agent/README.md`.

serviceapi calls `http://<machine ip>:<agent_port>/`. The port is the `machine.agent_port` column in the `allgreen` database and defaults to 4001. The installer prints the SQL that sets it when the machine uses another port. Units and containers the agent reports start with `allgreen__`.

## License

MIT. Copyright Anton Itskovich.
