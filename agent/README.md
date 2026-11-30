# agent

A small HTTP agent for one machine. [shell2http](https://github.com/msoap/shell2http) (MIT) maps a path to a shell script. serviceapi calls those paths with HTTP basic auth.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

The binary is not in this repository. Install it from the upstream releases, then:

```bash
sudo mkdir -p /opt/allgreen-agent /etc/allgreen
sudo cp -R scripts start.sh /opt/allgreen-agent/
sudo chmod +x /opt/allgreen-agent/start.sh /opt/allgreen-agent/scripts/*
```

`/etc/allgreen/agent.env`:

```bash
ALLGREEN_AGENT_USER=agent
ALLGREEN_AGENT_PASSWORD=<the ALLGREEN_PASSWORD from the control-plane .env>
ALLGREEN_AGENT_PORT=4001
```

```bash
sudo cp allgreen-agent.service /etc/systemd/system/
sudo systemctl enable --now allgreen-agent
```

Reported systemd units and Docker containers are those whose names start with `allgreen__`. serviceapi must use the same user, password, and port in its `agent` settings.
