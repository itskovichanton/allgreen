#!/bin/sh
# Install the Allgreen agent on this Linux machine and start its systemd unit.
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this as root: sudo ./install.sh" >&2
  exit 1
fi
if [ ! -t 0 ]; then
  echo "Run this from a terminal so it can ask for the directory, port, and password." >&2
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1; then
  echo "This installer needs systemd. It does not install the agent on macOS." >&2
  exit 1
fi

SRC="$(cd "$(dirname "$0")" && pwd)"

ask() {
  prompt=$1
  default=$2
  printf '%s [%s]: ' "$prompt" "$default"
  read -r answer
  if [ -z "$answer" ]; then
    printf '%s' "$default"
  else
    printf '%s' "$answer"
  fi
}

echo "Allgreen agent"
echo
echo "This installs the agent on this machine. The control plane (docker compose)"
echo "is a separate install. The agent lets that control plane list, stop, and"
echo "restart units and containers whose names start with allgreen__."
echo

while ! command -v shell2http >/dev/null 2>&1; do
  echo "shell2http is not on PATH."
  echo "Download a release from https://github.com/msoap/shell2http/releases"
  echo "and install the binary (for example to /usr/local/bin/shell2http)."
  printf 'Press Enter after it is installed, or Ctrl-C to stop. '
  read -r _
done
echo "Found shell2http: $(command -v shell2http)"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 is not installed. Log analysis will fail until you install it."
  echo "The agent itself can still start."
  echo
fi

prefix=$(ask "Directory for the agent files" "/opt/allgreen-agent")
prefix=${prefix%/}
if [ -z "$prefix" ] || [ "$prefix" = "/" ]; then
  echo "Refusing to install into $prefix" >&2
  exit 1
fi

port=""
while [ -z "$port" ]; do
  candidate=$(ask "HTTP port for the agent" "4001")
  case $candidate in
    ''|*[!0-9]*)
      echo "Enter a number from 1 to 65535."
      continue
      ;;
  esac
  if [ "$candidate" -lt 1 ] || [ "$candidate" -gt 65535 ]; then
    echo "Enter a number from 1 to 65535."
    continue
  fi
  if command -v ss >/dev/null 2>&1 && ss -lnt | awk '{print $4}' | grep -Eq "(^|:)${candidate}$"; then
    echo "Port $candidate is already in use."
    printf 'Pick a different port? [Y/n]: '
    read -r again
    case $again in
      n|N)
        echo "Free port $candidate, or rerun and choose another." >&2
        exit 1
        ;;
    esac
    continue
  fi
  port=$candidate
done

user=$(ask "Basic-auth username" "agent")
printf 'Basic-auth password. It must match ALLGREEN_PASSWORD on the control plane.\n'
printf 'Leave empty to generate one: '
read -r password
generated=0
if [ -z "$password" ]; then
  if ! command -v openssl >/dev/null 2>&1; then
    echo "openssl is required to generate a password. Type one instead." >&2
    exit 1
  fi
  password=$(openssl rand -hex 24)
  generated=1
fi

echo
echo "Files:    $prefix"
echo "Port:     $port"
echo "Username: $user"
printf 'Install and start the agent? [Y/n]: '
read -r go
case $go in
  n|N) echo "Cancelled."; exit 0 ;;
esac

mkdir -p "$prefix/scripts" /etc/allgreen
cp "$SRC/start.sh" "$prefix/start.sh"
cp "$SRC/scripts/." "$prefix/scripts/"
chmod 755 "$prefix/start.sh"
chmod 755 "$prefix/scripts/"*.sh

umask 077
{
  printf 'ALLGREEN_AGENT_USER=%s\n' "$user"
  printf 'ALLGREEN_AGENT_PASSWORD=%s\n' "$password"
  printf 'ALLGREEN_AGENT_PORT=%s\n' "$port"
} > /etc/allgreen/agent.env
chmod 600 /etc/allgreen/agent.env

cat > /etc/systemd/system/allgreen-agent.service <<EOF
[Unit]
Description=Allgreen machine agent
After=network.target

[Service]
EnvironmentFile=/etc/allgreen/agent.env
ExecStart=${prefix}/start.sh
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now allgreen-agent
systemctl --no-pager --full status allgreen-agent || true

host_ip=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -n "$host_ip" ] || host_ip="THIS_MACHINE_IP"

echo
echo "The agent is installed."
if [ "$generated" -eq 1 ]; then
  echo "Generated password: $password"
  echo "Use this same value as ALLGREEN_PASSWORD on the control plane, or edit /etc/allgreen/agent.env and run: systemctl restart allgreen-agent"
fi
echo
echo "In the control-plane database allgreen, store this port on the machine row:"
echo "  INSERT INTO machine (ip, name, agent_port)"
echo "  VALUES ('$host_ip', 'name', $port)"
echo "  ON CONFLICT (ip) DO UPDATE SET agent_port = EXCLUDED.agent_port;"
echo "agent_port defaults to 4001. Set it when this machine listens on another port."
