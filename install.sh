#!/bin/sh
# Pull the published images and start Allgreen. Does not need the git repository.
# Re-running in the same directory keeps an existing .env.
set -eu

RAW="${ALLGREEN_RAW:-https://raw.githubusercontent.com/itskovichanton/allgreen/master}"

if ! command -v docker >/dev/null 2>&1; then
  echo "Install Docker, then run this again." >&2
  exit 1
fi
if docker compose version >/dev/null 2>&1; then
  compose() { docker compose "$@"; }
elif command -v docker-compose >/dev/null 2>&1; then
  compose() { docker-compose "$@"; }
else
  echo "Docker is installed, but Compose is not." >&2
  echo "Install it, then run this again. On Debian or Ubuntu:" >&2
  echo "  apt-get update && apt-get install -y docker-compose-plugin" >&2
  echo "Older machines can use the docker-compose command instead of docker compose." >&2
  exit 1
fi
if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl is required to generate passwords." >&2
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required to download docker-compose.yml." >&2
  exit 1
fi

if [ -f docker-compose.yml ]; then
  echo "Using docker-compose.yml in $(pwd)"
else
  dest="${ALLGREEN_DIR:-$(pwd)/allgreen}"
  mkdir -p "$dest"
  cd "$dest"
  echo "Downloading docker-compose.yml into $dest"
  curl -fsSL "$RAW/docker-compose.yml" -o docker-compose.yml
fi

if [ ! -f .env ]; then
  if [ -f .env.example ]; then
    cp .env.example .env
  else
    : > .env
  fi
fi

fill_empty() {
  key=$1
  value=$2
  tmp=$(mktemp)
  found=0
  while IFS= read -r line || [ -n "$line" ]; do
    case $line in
      "$key"=*)
        found=1
        current=${line#"$key"=}
        if [ -z "$current" ]; then
          printf '%s=%s\n' "$key" "$value"
        else
          printf '%s\n' "$line"
        fi
        ;;
      *)
        printf '%s\n' "$line"
        ;;
    esac
  done < .env > "$tmp"
  if [ "$found" -eq 0 ]; then
    printf '%s=%s\n' "$key" "$value" >> "$tmp"
  fi
  mv "$tmp" .env
}

# The sign-in keypad only accepts digits.
pin=$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')
pin=$((pin % 900000 + 100000))

fill_empty ALLGREEN_PASSWORD "$(openssl rand -hex 24)"
fill_empty ALLGREEN_ADMIN_PIN "$pin"
fill_empty JWT_SECRET "$(openssl rand -hex 24)"
fill_empty GLITCHTIP_SECRET_KEY "$(openssl rand -hex 24)"

env_get() {
  awk -F= -v k="$1" '$1==k {print substr($0, index($0,"=")+1); exit}' .env
}

ask_yes() {
  prompt=$1
  default=$2
  printf '%s [%s]: ' "$prompt" "$default"
  read -r reply || reply=""
  if [ -z "$reply" ]; then
    reply=$default
  fi
  case $reply in
    y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

ask_value() {
  prompt=$1
  default=$2
  printf '%s [%s]: ' "$prompt" "$default"
  read -r reply || reply=""
  if [ -z "$reply" ]; then
    printf '%s' "$default"
  else
    printf '%s' "$reply"
  fi
}

published_port() {
  ports=$1
  inner=$2
  printf '%s' "$ports" | sed -n 's/.*:\([0-9][0-9]*\)->'"$inner"'.*/\1/p' | head -1
}

choices=$(env_get INSTALL_CHOICES_DONE)
if [ "$choices" != 1 ]; then
  use_pg=1
  use_redis=1
  use_glitchtip=1
  use_rabbit=0
  if [ -t 0 ]; then
    echo
    echo "Already running containers can be reused. Press Enter to accept the suggestion."
    echo "A container is offered only when its port is published on this machine."
    echo
    ps_file=$(mktemp)
    docker ps --format '{{.Names}}|{{.Image}}|{{.Ports}}' > "$ps_file"
    while IFS= read -r line || [ -n "$line" ]; do
      [ -z "$line" ] && continue
      name=${line%%|*}
      rest=${line#*|}
      image=${rest%%|*}
      ports=${rest#*|}
      case $name in
        allgreen-*) continue ;;
      esac
      kind=""
      inner=""
      case $image in
        *glitchtip/glitchtip*) kind="GlitchTip"; inner=8000 ;;
        *rabbitmq*) kind="RabbitMQ"; inner=5672 ;;
        *postgres*) kind="Postgres"; inner=5432 ;;
        *redis*|*valkey*) kind="Redis"; inner=6379 ;;
      esac
      [ -z "$kind" ] && continue
      host_port=$(published_port "$ports" "$inner")
      if [ -z "$host_port" ]; then
        echo "$name ($image) is running, but its port is not published. Allgreen will not attach to it."
        continue
      fi
      case $kind in
        GlitchTip) suggest=Y ;;
        RabbitMQ) suggest=Y ;;
        Postgres) suggest=N ;;
        Redis) suggest=N ;;
      esac
      if ask_yes "Use $name ($image) on port $host_port as $kind?" "$suggest"; then
        case $kind in
          GlitchTip)
            use_glitchtip=0
            fill_empty PUBLIC_SENTRY_URL "http://127.0.0.1:$host_port"
            fill_empty GLITCHTIP_DOMAIN "http://127.0.0.1:$host_port"
            ;;
          RabbitMQ)
            use_rabbit=1
            rabbit_user=$(ask_value "RabbitMQ user" "guest")
            rabbit_pass=$(ask_value "RabbitMQ password" "guest")
            fill_empty RABBIT_HOST "host.docker.internal"
            fill_empty RABBIT_PORT "$host_port"
            fill_empty RABBIT_USER "$rabbit_user"
            fill_empty RABBIT_PASSWORD "$rabbit_pass"
            ;;
          Postgres)
            use_pg=0
            pg_user=$(ask_value "Postgres user (must be allowed to create databases)" "postgres")
            printf 'Postgres password: '
            read -r pg_pass || pg_pass=""
            fill_empty PGHOST "host.docker.internal"
            fill_empty PGPORT "$host_port"
            fill_empty PGUSER "$pg_user"
            fill_empty PGPASSWORD "$pg_pass"
            ;;
          Redis)
            use_redis=0
            fill_empty REDIS_HOST "host.docker.internal"
            fill_empty REDIS_PORT "$host_port"
            echo "Allgreen uses Redis database 0 on that server."
            ;;
        esac
      fi
    done < "$ps_file"
    rm -f "$ps_file"
    if [ "$use_rabbit" -eq 0 ]; then
      if ask_yes "Start a new RabbitMQ for the error queue? Without it, error collection stays off." "N"; then
        use_rabbit=1
        fill_empty RABBIT_HOST "rabbitmq"
        fill_empty RABBIT_PORT "5672"
        fill_empty RABBIT_USER "allgreen"
        fill_empty RABBIT_PASSWORD "$(env_get ALLGREEN_PASSWORD)"
      fi
    fi
  else
    echo "No terminal, so existing containers are not offered."
    echo "Allgreen will start its own Postgres, Redis, and GlitchTip. RabbitMQ stays off."
    echo "Run sh install.sh from a terminal to choose containers that are already running."
  fi
  if [ "$use_glitchtip" -eq 1 ] && docker ps --format '{{.Ports}}' 2>/dev/null | grep -q ':8000->'; then
    fill_empty GLITCHTIP_PORT 8001
    fill_empty GLITCHTIP_DOMAIN "http://127.0.0.1:8001"
    fill_empty PUBLIC_SENTRY_URL "http://127.0.0.1:8001"
    echo "Port 8000 is already in use. Allgreen GlitchTip will listen on 8001."
  fi
  fill_empty USE_BUNDLED_POSTGRES "$use_pg"
  fill_empty USE_BUNDLED_REDIS "$use_redis"
  fill_empty USE_BUNDLED_GLITCHTIP "$use_glitchtip"
  fill_empty USE_BUNDLED_RABBIT "$use_rabbit"
  fill_empty INSTALL_CHOICES_DONE 1
fi

use_pg=$(env_get USE_BUNDLED_POSTGRES)
use_redis=$(env_get USE_BUNDLED_REDIS)
use_glitchtip=$(env_get USE_BUNDLED_GLITCHTIP)
use_rabbit=$(env_get USE_BUNDLED_RABBIT)
services="migrate serviceapi adminapi alerts web"
if [ "$use_pg" = 1 ]; then
  services="$services postgres"
fi
if [ "$use_redis" = 1 ]; then
  services="$services redis"
fi
if [ "$use_glitchtip" = 1 ]; then
  services="$services glitchtip-db glitchtip"
fi
if [ "$use_rabbit" = 1 ] && [ "$(env_get RABBIT_HOST)" = "rabbitmq" ]; then
  services="$services rabbitmq"
fi

compose pull $services
compose up -d $services

admin_pin=$(awk -F= '$1=="ALLGREEN_ADMIN_PIN" {print substr($0, index($0,"=")+1)}' .env)
printf '\nAllgreen is up.\n'
printf 'Open http://localhost:3000\n'
printf 'Username: admin\n'
printf 'PIN: %s\n' "$admin_pin"
printf 'This directory holds docker-compose.yml and .env. Passwords stay in .env.\n'
printf 'The agent on each machine uses ALLGREEN_PASSWORD.\n'
