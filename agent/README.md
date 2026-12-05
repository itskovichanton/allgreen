# Allgreen agent

Install the agent on a Linux machine that will run services. Do not install the platform (Docker Compose, Postgres, web) on that machine. macOS is not supported: the installer needs systemd.

The agent is [shell2http](https://github.com/msoap/shell2http) plus a set of scripts. The control plane calls it over HTTP as user `agent`. It reports only systemd units and containers whose names start with `allgreen__`.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Download and run

On the target machine, as root. The password is the same `ALLGREEN_PASSWORD` as in `.env` on the platform machine (usually `/root/allgreen/.env`). Do not invent a new one. serviceapi signs in with that password, and a different one makes every call return 401.

```bash
sudo ALLGREEN_PASSWORD='control-plane-password' \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/master/agent/install-agent.sh)"
```

For another branch, set `ALLGREEN_AGENT_REF` to that branch and use the same name in the URL:

```bash
sudo ALLGREEN_PASSWORD='control-plane-password' ALLGREEN_AGENT_REF=release_0.0.1 \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/release_0.0.1/agent/install-agent.sh)"
```

`bash -c "$(curl …)"` keeps the installer's questions on the keyboard. `curl | sh` cannot: stdin is the script itself.

What gets downloaded:

1. `install-agent.sh`, a short bootstrap.
2. The agent archive from the latest GitHub Release (`allgreen-agent.tar.gz`), checked with SHA-256. The archive contains `install.sh`, `start.sh`, and `scripts/` only, not the rest of the repository.
3. If that release does not exist yet, the bootstrap fetches only the `agent/` directory from git (`git clone --filter=blob:none --sparse`). The machine needs git. `ALLGREEN_AGENT_REF` must be the same branch as the URL.

The bootstrap then runs `install.sh`. The steps are below. Enter accepts the value in brackets. Nothing is written until the confirmation at the end.

## Installer steps

1. **Check the machine.** Root and systemd are required. Without systemd the installer stops.

2. **shell2http.** If the binary is not on `PATH`, the latest release for this CPU (`amd64`, `arm64`, `armv6`, `386`) is downloaded to `/usr/local/bin`. The SHA-256 is checked first. The download needs `curl` and access to GitHub. `curl` is installed with apt, dnf, or yum when it is missing and that package manager exists. `python3` is installed the same way. Without it the agent still starts, but log analysis does not work.

3. **Directory.** Where to copy the scripts. The default is `/opt/allgreen-agent`.

4. **Port.** The HTTP port the control plane calls. The default is `4001`. If the port is taken, the installer says so and asks for another. A different port must be saved on the machine in the catalog after installation.

5. **Control-plane password.** The login is always `agent`. The password comes from `ALLGREEN_PASSWORD`. If that variable was not passed, the installer looks in `/root/allgreen/.env` and `/opt/allgreen/.env`. A separate machine has neither file, so the password is asked in the terminal. An empty password stops the installer and writes nothing.

6. **Confirmation.** Shows the directory, port, and login. `n` cancels and writes nothing. Any other answer, including Enter, continues.

7. **Write and start.** Copies `start.sh` and `scripts/`, writes `/etc/allgreen/agent.env` mode 600 (root only), installs the `allgreen-agent` unit, and starts it. The unit runs as root because the scripts restart units and containers and read other processes' ports.

At the end it prints `systemctl status allgreen-agent` and SQL for the `allgreen` database. Port 4001 is already the default, so that SQL is for a different port, or for adding the machine row directly in the database.

## After installation

The control plane must be able to open `http://<this machine's ip>:4001`. Open that port only for the platform machine.

In the web UI: **Settings → Machines**, add a machine. The IP is the address the platform can use to reach the agent. Set environment to `prod` when this machine should be checked. Agent port is `4001`, or the port chosen in step 4. Leave the agent password empty so the shared control-plane password is used.

Check the unit on the machine:

```bash
systemctl status allgreen-agent
```

To change the port later, edit `ALLGREEN_AGENT_PORT` in `/etc/allgreen/agent.env`, run `systemctl restart allgreen-agent`, and save the same number as this machine's Agent port in Settings.

## Build the release archive

From a checkout of this repository:

```bash
./agent/pack.sh
```

This writes `dist/agent/allgreen-agent.tar.gz` and `dist/agent/checksums.txt`. Upload both, plus `agent/install-agent.sh`, to a GitHub Release. After that, the target machine downloads the archive instead of the git directory.
