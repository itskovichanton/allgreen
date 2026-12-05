#!/bin/sh
# Install the Allgreen agent on this Linux machine and start its systemd unit.
set -eu

if [ -t 1 ]; then
  bold=$(printf '\033[1m')
  green=$(printf '\033[32m')
  dim=$(printf '\033[2m')
  reset=$(printf '\033[0m')
else
  bold=""
  green=""
  dim=""
  reset=""
fi

step_n=0
step() {
  step_n=$((step_n + 1))
  printf '\n%sStep %s%s  %s\n' "$bold" "$step_n" "$reset" "$1"
}
note() {
  printf '  %s\n' "$1"
}
good() {
  printf '  %s%s%s\n' "$green" "$1" "$reset"
}

printf '\n%sAllgreen%s\n' "$bold" "$reset"
printf '%sMachine agent installer%s\n' "$dim" "$reset"
printf '\n'
printf 'Welcome. This installs the agent on this Linux machine.\n'
printf '\n'
printf 'The agent is how the control plane sees this server. It can list,\n'
printf 'stop, and restart units and containers whose names start with allgreen__.\n'
printf 'The control plane itself is a separate install and is not started here.\n'
printf '\n'
printf 'Press Enter to accept a suggestion in brackets.\n'
printf 'Nothing is written until you confirm the summary.\n'

# curl | sh leaves stdin at EOF. Questions still come from the keyboard.
if [ ! -t 0 ] && [ -r /dev/tty ]; then
  exec < /dev/tty
fi

step "Check this machine"
if [ "$(id -u)" -ne 0 ]; then
  note "This step needs root, so systemd can be installed."
  note "Run it again as: sudo ./install.sh"
  exit 1
fi
good "Running as root."
if [ ! -t 0 ]; then
  note "Run this from a terminal so it can ask for the directory, port, and password."
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1; then
  note "This installer needs systemd."
  note "It does not install the agent on macOS."
  exit 1
fi
good "systemd is available."

SRC="$(cd "$(dirname "$0")" && pwd)"

ask() {
  prompt=$1
  default=$2
  printf '  %s [%s] ' "$prompt" "$default" >&2
  read -r answer
  if [ -z "$answer" ]; then
    printf '%s' "$default"
  else
    printf '%s' "$answer"
  fi
}

env_password() {
  file=$1
  [ -f "$file" ] || return 1
  awk -F= '$1=="ALLGREEN_PASSWORD" && length($2)>0 { print substr($0, index($0, "=")+1); found=1; exit } END { exit !found }' "$file"
}

# serviceapi's AGENT_PASSWORD is ALLGREEN_PASSWORD. A password invented here
# is unknown to the control plane, and the agent then answers 401.
control_plane_password() {
  if [ -n "${ALLGREEN_PASSWORD:-}" ]; then
    printf '%s' "$ALLGREEN_PASSWORD"
    return 0
  fi
  file=""
  for file in ${ALLGREEN_ENV:+"$ALLGREEN_ENV"} ${ALLGREEN_DIR:+"$ALLGREEN_DIR/.env"} \
    /root/allgreen/.env /opt/allgreen/.env "$PWD/allgreen/.env" "$PWD/.env"; do
    if env_password "$file" >/dev/null; then
      env_password "$file"
      return 0
    fi
  done
  return 1
}

ensure_pkg() {
  if command -v "$1" >/dev/null 2>&1; then
    return 0
  fi
  note "Installing $1."
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update
    apt-get install -y "$1"
  elif command -v dnf >/dev/null 2>&1; then
    dnf install -y "$1"
  elif command -v yum >/dev/null 2>&1; then
    yum install -y "$1"
  else
    return 1
  fi
}

step "Install shell2http"
note "The agent is a small HTTP wrapper around its shell scripts."
if command -v shell2http >/dev/null 2>&1; then
  good "Found shell2http: $(command -v shell2http)"
else
  case "$(uname -m)" in
    x86_64|amd64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    armv6l|armv7l) arch=armv6 ;;
    i386|i686) arch=386 ;;
    *)
      note "No shell2http build for this CPU: $(uname -m)"
      exit 1
      ;;
  esac
  if ! ensure_pkg curl; then
    note "curl is required to download shell2http, and this system has no apt, dnf, or yum."
    exit 1
  fi
  note "Downloading the latest shell2http release for linux/$arch."
  tag_url=$(curl -fsSL -o /dev/null -w '%{url_effective}' https://github.com/msoap/shell2http/releases/latest)
  tag=${tag_url##*/}
  ver=${tag#v}
  name="shell2http_${ver}_linux_${arch}.tar.gz"
  base="https://github.com/msoap/shell2http/releases/download/${tag}"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL "$base/$name" -o "$tmp/$name"
  curl -fsSL "$base/checksums.txt" -o "$tmp/checksums.txt"
  expected=$(awk -v n="$name" '$2 == n { print $1 }' "$tmp/checksums.txt")
  if [ -z "$expected" ]; then
    note "The release has no checksum for $name."
    exit 1
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$tmp/$name" | awk '{ print $1 }')
  elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$tmp/$name" | awk '{ print $1 }')
  else
    note "sha256sum is required to check the download."
    exit 1
  fi
  if [ "$actual" != "$expected" ]; then
    note "The download checksum did not match. shell2http was not installed."
    exit 1
  fi
  tar -xzf "$tmp/$name" -C "$tmp"
  install -m 755 "$tmp/shell2http" /usr/local/bin/shell2http
  rm -rf "$tmp"
  trap - EXIT
  good "Installed /usr/local/bin/shell2http ($tag)."
fi
if ! command -v python3 >/dev/null 2>&1; then
  if ! ensure_pkg python3; then
    note "python3 is not installed. Log analysis will fail until it is."
    note "The agent itself can still start."
  else
    good "python3 is installed, so log analysis can run."
  fi
else
  good "python3 is installed, so log analysis can run."
fi

step "Choose a directory"
note "The scripts and start.sh are copied here. The default is fine on a server."
prefix=$(ask "Directory for the agent files" "/opt/allgreen-agent")
prefix=${prefix%/}
if [ -z "$prefix" ] || [ "$prefix" = "/" ]; then
  note "Refusing to install into $prefix"
  exit 1
fi
good "Files will live in $prefix"

step "Choose a port"
note "The control plane calls this port. 4001 is the default stored for a machine."
note "Pick another number when 4001 is already taken, and save that number later."
port=""
while [ -z "$port" ]; do
  candidate=$(ask "HTTP port" "4001")
  case $candidate in
    ''|*[!0-9]*)
      note "Enter a number from 1 to 65535."
      continue
      ;;
  esac
  if [ "$candidate" -lt 1 ] || [ "$candidate" -gt 65535 ]; then
    note "Enter a number from 1 to 65535."
    continue
  fi
  if command -v ss >/dev/null 2>&1 && ss -lnt | awk '{print $4}' | grep -Eq "(^|:)${candidate}$"; then
    if [ "$(systemctl is-active allgreen-agent 2>/dev/null || true)" = "active" ] \
      && [ -f /etc/allgreen/agent.env ] \
      && awk -F= -v p="$candidate" '$1=="ALLGREEN_AGENT_PORT" && $2==p { found=1 } END { exit !found }' /etc/allgreen/agent.env; then
      port=$candidate
      break
    fi
    note "Port $candidate is already in use."
    printf '  Pick a different port? [Y/n] '
    read -r again
    case $again in
      n|N)
        note "Free port $candidate, or rerun and choose another."
        exit 1
        ;;
    esac
    continue
  fi
  port=$candidate
done
good "The agent will listen on port $port."

step "Use the control plane login"
note "serviceapi signs in as user agent with ALLGREEN_PASSWORD."
note "The agent must use that same password, or every call ends with 401."
user=agent
password=$(control_plane_password || true)
if [ -n "$password" ]; then
  good "Found ALLGREEN_PASSWORD. serviceapi already signs in with it."
else
  note "This machine has no control plane .env."
  note "Paste ALLGREEN_PASSWORD from the control plane. A new password would not match."
  printf '  Control plane password: ' >&2
  read -r password || password=""
  if [ -z "$password" ]; then
    note "No password entered. Nothing was written."
    note "On the control plane machine, rerun this installer: it reads /root/allgreen/.env."
    note "On another machine, pass it without printing it:"
    note "  sudo ALLGREEN_PASSWORD=... ./install.sh"
    exit 1
  fi
  good "Using the control plane password you typed."
fi

step "Confirm"
printf '\n'
printf '  Directory  %s\n' "$prefix"
printf '  Port       %s\n' "$port"
printf '  Username   %s\n' "$user"
printf '  Password   the control plane ALLGREEN_PASSWORD\n'
printf '\n'
printf '  Install the files and start the agent? [Y/n] '
read -r go
case $go in
  n|N)
    printf '\n'
    note "Cancelled. Nothing was written."
    exit 0
    ;;
esac

step "Install and start"
note "Copying scripts to $prefix"
mkdir -p "$prefix/scripts" /etc/allgreen
cp "$SRC/start.sh" "$prefix/start.sh"
for file in "$SRC/scripts/"*; do
  if [ -f "$file" ]; then
    cp "$file" "$prefix/scripts/"
  fi
done
chmod 755 "$prefix/start.sh"
chmod 755 "$prefix/scripts/"*.sh

umask 077
{
  printf 'ALLGREEN_AGENT_USER=%s\n' "$user"
  printf 'ALLGREEN_AGENT_PASSWORD=%s\n' "$password"
  printf 'ALLGREEN_AGENT_PORT=%s\n' "$port"
} > /etc/allgreen/agent.env
chmod 600 /etc/allgreen/agent.env
good "Saved /etc/allgreen/agent.env (readable only by root)."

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

note "Starting allgreen-agent."
systemctl daemon-reload
systemctl enable --now allgreen-agent
systemctl --no-pager --full status allgreen-agent || true

host_ip=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -n "$host_ip" ] || host_ip="THIS_MACHINE_IP"

printf '\n%sThe agent is running%s\n' "$bold" "$reset"
printf '\n'
note "serviceapi signs in with this password. It is not printed."
note "Next, tell the control plane which port this machine uses."
note "In the allgreen database:"
printf '\n'
printf '  INSERT INTO machine (ip, name, agent_port)\n'
printf '  VALUES ('"'"'%s'"'"', '"'"'name'"'"', %s)\n' "$host_ip" "$port"
printf '  ON CONFLICT (ip) DO UPDATE SET agent_port = EXCLUDED.agent_port;\n'
printf '\n'
note "Port 4001 is already the default. Run the SQL when this machine uses another port."
printf '\n'
