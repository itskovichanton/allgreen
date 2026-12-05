<p align="center">
  <img src="docs/logo.png" width="128" alt="Allgreen">
</p>

<h1 align="center">Allgreen</h1>
xx
<p align="center">
  A small control panel for services that run on your own machines.<br>
  Author: <a href="https://github.com/itskovichanton/">Anton Itskovich</a><br>
  <a href="#">Donate</a>
</p>

Allgreen keeps a catalog of services, talks to an agent on each machine, checks health, restarts a failed deploy with backoff, and can send the result to Telegram. The web UI is the operator screen: health, a service card, and a call graph.

It is not Kubernetes. A deploy is a systemd unit or a Docker container whose name starts with `allgreen__`.

## Install on a machine that has nothing

Two different installs:

1. The control plane (this section, steps 1–3) is one Docker stack: the web UI, the APIs, Postgres, Redis, and GlitchTip. It does not need a git clone.
2. The agent (step 4) goes on every Linux machine whose units and containers you want to see. It is not a container in that stack.

Run the control-plane installer in a terminal. `curl | sh` has no terminal, so it cannot ask questions.

### 1. Install Docker

The installer calls `docker compose` (with a space). That is the Compose plugin. The older `docker-compose` program cannot start this stack: it tries to build the UI from a `web/` directory you do not have.

On Debian or Ubuntu, as root:

```bash
apt-get update
apt-get install -y ca-certificates curl openssl
curl -fsSL https://get.docker.com | sh
docker compose version
```

`docker compose version` must print a version. If the shell says `docker: unknown command` or `docker: 'compose' is not a docker command`, install the plugin and check again:

```bash
apt-get install -y docker-compose-plugin
docker compose version
```

Other systems: [Install Docker Engine](https://docs.docker.com/engine/install/) and the Compose plugin, then the same `docker compose version` check. `curl` and `openssl` must be on `PATH`.

### 2. Start the control plane

From any directory:

```bash
curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/master/install.sh -o install.sh
sh install.sh
```

The script then:

1. Checks Docker, the Compose plugin, `curl`, and `openssl`.
2. Downloads `docker-compose.yml` into `./allgreen` and writes `.env` there. The password and the admin PIN are generated. They are not in the repository.
3. Looks at containers that are already running. When Postgres, Redis, RabbitMQ, or GlitchTip has a published port, it asks whether to use that container. Press Enter to take the suggestion in brackets. A container whose port is not published is skipped.
4. Asks whether to start RabbitMQ. It is only the error queue. Allgreen runs with the answer No.
5. Pulls the images and starts the containers. The first run can take a few minutes.

If port 8000 is already taken and you did not reuse an existing GlitchTip, the new one listens on 8001.

Open the address the script prints. On this machine that is http://localhost:3000. Sign in as `admin`. The PIN is the one printed at the end of the script. A second run in the same directory keeps `.env`.

The browser has to reach the APIs at the addresses baked into the web UI. Those default to `localhost`. If you open the UI from another computer, set the server address before `sh install.sh` (use the host people will type in the browser):

```bash
export PUBLIC_SERVICE_API_URL=http://SERVER:8081
export PUBLIC_ADMIN_API_URL=http://SERVER:8082
export PUBLIC_SENTRY_URL=http://SERVER:8000
export GLITCHTIP_DOMAIN=http://SERVER:8000
```

| Port | What answers there |
| --- | --- |
| 3000 | Web UI |
| 8081 | serviceapi, deploys and health |
| 8082 | adminapi, catalog, users, PIN login |
| 8084 | alerts |
| 8090 | example service, the demo deploy on the board |
| 8000 | GlitchTip, unless the installer moved it |

Postgres and the GlitchTip database stay on the Compose network. They are not published on the host. The installer also starts the example deploy `allgreen__name_example__env_prod__author_itskovich__version_1.service` so the board has a service to show.

`.env` in `./allgreen` holds the secrets. Compose will not start when `ALLGREEN_PASSWORD`, `ALLGREEN_ADMIN_PIN`, `JWT_SECRET`, or `GLITCHTIP_SECRET_KEY` is empty. The same `ALLGREEN_PASSWORD` is the Postgres password, the GlitchTip database password, the service-to-service password, and the agent password. Copy it from `.env` for step 4. The script does not print it.

GlitchTip is the error tracker. Open http://localhost:8000 (or the port the script named) and create the first organization. Mail is printed to the GlitchTip logs. Telegram stays quiet until a bot token is saved under Settings → Telegram. The group is not a setting in `.env`.

### 3. Stop and start it again

```bash
cd allgreen
docker compose stop
docker compose start
```

To be asked about existing containers again, delete the line `INSTALL_CHOICES_DONE` from `.env` and run `sh install.sh` from the `allgreen` directory.

### 4. Install the agent on each machine

Do this on every Linux machine with systemd that will run deploys. The control-plane machine does not get an agent unless you also want to manage units there. macOS is not supported.

The agent files are not inside the Docker images. On that machine:

```bash
git clone --depth 1 https://github.com/itskovichanton/allgreen.git
cd allgreen/agent
sudo ./install.sh
```

The installer downloads [shell2http](https://github.com/msoap/shell2http/releases) for this machine and puts it in `/usr/local/bin`. It also installs `curl` and `python3` when they are missing and apt, dnf, or yum is available.

The installer asks four things. Press Enter to accept the suggestion.

1. Directory for the files. The default is `/opt/allgreen-agent`.
2. HTTP port. The default is `4001`. If the port is taken, it says so.
3. The login is not a new password. serviceapi signs in as user `agent` with `ALLGREEN_PASSWORD`. On the control plane machine the installer reads that value from `/root/allgreen/.env`. On another machine pass the same value: `sudo ALLGREEN_PASSWORD=... ./install.sh`. An empty password stops the installer. A password invented here would make every agent call return 401.
4. A yes/no summary. Nothing is written before you confirm.

It copies the scripts, writes `/etc/allgreen/agent.env` (mode 600), installs the systemd unit, and starts `allgreen-agent`. The unit runs as root because it restarts units and containers.

If the port is not 4001, run the SQL the installer prints against the `allgreen` database. The control plane calls `http://<machine ip>:<agent_port>/`. Port 4001 is already the default, so a machine that kept 4001 needs no SQL. Check the unit with `systemctl status allgreen-agent`.

Reported units and containers are those whose names start with `allgreen__`.

## Publish images

The images a new install pulls are:

- `monako9255/allgreen-serviceapi`
- `monako9255/allgreen-adminapi`
- `monako9255/allgreen-alerts`
- `monako9255/allgreen-web`

Postgres, Redis, RabbitMQ, and GlitchTip are upstream images and are not pushed. The publish script builds linux/amd64 and linux/arm64. An image built only on a Mac fails on a typical server before migrations can run. Build and push from a checkout that can see the framework (see below). Log in once with `docker login`, then:

```bash
./dockerhub.publish.sh
```

## Telegram group

The control panel is posted into a forum group. Nothing about that group is fixed in config.

1. Settings → Telegram: save the bot token from BotFather. Within half a minute the bot starts polling.
2. Add the bot to the forum group and make it an admin so it can post in topics and delete the claim message. Turn on topics.
3. Each person who should press the buttons needs a Telegram username on their Allgreen user. They open a private chat with the bot and send any message. The bot answers with a PIN.
4. In Settings → Telegram, generate a pairing code. It is shown once, works once, and expires in 10 minutes. The page shows the exact line to send, including this bot’s @username. In the group, a group admin who has already done step 3 sends that line, for example `/claim@mbulakpaasbot ab12cd34ef`. A bare `/claim` is not enough when several Allgreen bots share the group: each install only accepts `/claim@ItsOwnBot`.
5. Create a topic, or rename one, so its title is exactly the category code. That is the same text stored on the machine (`kg`, not a longer name and not a prefix). The bot binds the topic when Telegram reports the new title and posts the service buttons there. A title that is not exactly a category code is ignored. Renaming the topic away from the code removes the binding. If two topics are given the same code, the latest create or rename is the one that receives the panel.

One group may hold several Allgreen bots (for example one stack per country). Each stack binds with its own `/claim@bot`. Unbind from Settings → Telegram on that stack. Buttons work only for the bot that claimed, only in the topic bound to that category, and only for a user who has written to that bot in private. A topic that already existed before the claim does not announce its name again: rename it once after the claim.

## Layout

| Path | What it is |
| --- | --- |
| `serviceapi/` | Control plane. Agents, health, restarts, internal URLs, call graph. |
| `adminapi/` | Catalog, permissions, PIN login. Deploy actions are forwarded to serviceapi. |
| `alerts/` | `POST /telegram/post`. Message state is in Redis. |
| `web/` | Nuxt UI. |
| `agent/` | shell2http plus bash, installed on each machine. |

## Run it on the host

Python 3.12, the five `mybootstrap_*` packages, and `allgreen-sdk-beans` are required to run the services from source. The SDK and its examples live in the sibling project `allgreen-sdk`. Install it with `python3.12 -m pip install -e ../allgreen-sdk`. The Docker images built by `make images` contain the framework and that package, so `docker compose up` does not need them on the target machine.

```bash
make dev-db
make config
make web
```

IDEA run configurations live in `.idea/runConfigurations/`. They use `/Library/Frameworks/Python.framework/Versions/3.12/bin/python3`. Point the SDK at your own interpreter if that path is not yours. Each `main.py` adds the service directory to `sys.path`. `src.allgreen` comes from the installed `allgreen-sdk-beans` package.

```bash
cd serviceapi && python main.py
cd adminapi && python main.py
cd alerts && python main.py
```

`config.yml` is gitignored. `config.template.yml` in each service lists every setting. `make config` writes a local `config.yml` with host `localhost` and password `allgreen`.

## License

MIT. Copyright Anton Itskovich.
