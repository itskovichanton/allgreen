# agent

A small HTTP agent for one machine. [shell2http](https://github.com/msoap/shell2http) (MIT) maps a path to a shell script. serviceapi calls those paths with HTTP basic auth.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

The agent runs on each machine that hosts deploys. It is not part of the Docker Compose control plane. Reported systemd units and Docker containers are those whose names start with `allgreen__`.

## Install

On the Linux machine, from this directory:

```bash
sudo ./install.sh
```

The installer walks through these steps:

1. Checks that you are root and that systemd is available.
2. Downloads [shell2http](https://github.com/msoap/shell2http/releases) for this CPU and installs it to `/usr/local/bin` when it is not already on `PATH`. Checks the published SHA-256 first. Installs `curl` and `python3` with apt, dnf, or yum when they are missing.
3. Asks where to copy the files. Press Enter for `/opt/allgreen-agent`.
4. Asks for the HTTP port. Press Enter for `4001`. If that port is already taken, it says so and asks for another.
5. Sets the login to user `agent` and the control plane `ALLGREEN_PASSWORD`. serviceapi already signs in with that pair (`AGENT_USER` and `AGENT_PASSWORD` in Compose). On the control plane machine the password is read from `/root/allgreen/.env`. On another machine pass it as `sudo ALLGREEN_PASSWORD=... ./install.sh`, or type it when asked. The installer does not invent a password and does not print it.
6. Copies `start.sh` and `scripts/`, writes `/etc/allgreen/agent.env` (mode 600), writes the systemd unit with the directory you chose, and starts `allgreen-agent`.

The unit runs as root. The scripts stop and restart systemd units and Docker containers, and they read other processes' ports. A normal user cannot do that.

At the end the installer prints SQL for the control-plane database `allgreen`. The control plane calls `http://<machine.ip>:<machine.agent_port>/`. `agent_port` defaults to 4001. If this machine uses another port, run the printed statement so the row stores that port.

Check the service:

```bash
systemctl status allgreen-agent
```

Change the port later by editing `ALLGREEN_AGENT_PORT` in `/etc/allgreen/agent.env`, restarting the unit, and updating `machine.agent_port` for this machine's IP.
