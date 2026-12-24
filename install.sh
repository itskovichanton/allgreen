#!/bin/sh
# Pull the published images and start Allgreen. Does not need the git repository.
# Re-running in the same directory keeps an existing .env.
set -eu

RAW="${ALLGREEN_RAW:-https://raw.githubusercontent.com/itskovichanton/allgreen/master}"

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
printf '%sControl plane installer%s\n' "$dim" "$reset"
printf '\n'
printf 'Welcome. This starts the Allgreen web UI and APIs with Docker.\n'
printf 'It does not install the agent. That is a separate step on each machine.\n'
printf '\n'
printf 'You can press Enter to accept a suggestion shown in brackets.\n'
printf 'A second run in this directory keeps the passwords already saved.\n'

step "Check this machine"
if ! command -v docker >/dev/null 2>&1; then
  note "Docker is not installed."
  note "Install Docker, then run this again."
  exit 1
fi
good "Docker is installed."
if docker compose version >/dev/null 2>&1; then
  compose() { docker compose --profile example "$@"; }
  good "Docker Compose is installed."
elif command -v docker-compose >/dev/null 2>&1; then
  note "Found the old docker-compose command. It tries to build the UI from source"
  note "and cannot run this stack."
  note "Install the Compose plugin, then run this again. On Debian or Ubuntu:"
  note "  apt-get update && apt-get install -y docker-compose-plugin"
  note "Check it with: docker compose version"
  exit 1
else
  note "Docker is installed, but Compose is not."
  note "Install it, then run this again. On Debian or Ubuntu:"
  note "  apt-get update && apt-get install -y docker-compose-plugin"
  exit 1
fi
if ! command -v openssl >/dev/null 2>&1; then
  note "openssl is required to generate passwords."
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  note "curl is required to download docker-compose.yml."
  exit 1
fi
good "openssl and curl are installed."

step "Choose a directory"
if [ -f docker-compose.yml ]; then
  good "Using docker-compose.yml in $(pwd)"
else
  dest="${ALLGREEN_DIR:-$(pwd)/allgreen}"
  mkdir -p "$dest"
  cd "$dest"
  note "Downloading docker-compose.yml into $dest"
  curl -fsSL "$RAW/docker-compose.yml" -o docker-compose.yml
  good "Saved docker-compose.yml."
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

env_get() {
  awk -F= -v k="$1" '$1==k {print substr($0, index($0,"=")+1); exit}' .env
}

env_drop() {
  key=$1
  tmp=$(mktemp)
  while IFS= read -r line || [ -n "$line" ]; do
    case $line in
      "$key"=*) ;;
      *) printf '%s\n' "$line" ;;
    esac
  done < .env > "$tmp"
  mv "$tmp" .env
}

ask_yes() {
  prompt=$1
  default=$2
  printf '  %s [%s] ' "$prompt" "$default"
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
  printf '  %s [%s] ' "$prompt" "$default" >&2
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

step "Save passwords"
# The sign-in keypad only accepts digits.
had_pin=$(env_get ALLGREEN_ADMIN_PIN)
pin=$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')
pin=$((pin % 900000 + 100000))

fill_empty ALLGREEN_PASSWORD "$(openssl rand -hex 24)"
fill_empty ALLGREEN_ADMIN_PIN "$pin"
fill_empty JWT_SECRET "$(openssl rand -hex 24)"
fill_empty GLITCHTIP_SECRET_KEY "$(openssl rand -hex 24)"
if [ -n "$had_pin" ]; then
  good "Keeping the password and PIN already in .env."
else
  good "Generated a password and an admin PIN. They are stored in .env."
  note "The PIN is shown once at the end. The password is not printed."
fi

choices=$(env_get INSTALL_CHOICES_DONE)
if [ "$choices" != 1 ]; then
  use_pg=1
  use_redis=1
  use_glitchtip=1
  use_rabbit=0
  step "Look at what is already running"
  if [ -t 0 ]; then
    note "If Postgres, Redis, RabbitMQ, or GlitchTip is already running"
    note "and its port is published, you can use that container."
    note "Press Enter to accept the suggestion."
    printf '\n'
    offered=0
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
        note "$name ($image) is running, but its port is not published."
        note "Allgreen cannot reach it, so a new one will be used if needed."
        continue
      fi
      offered=1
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
            good "Errors will open at http://127.0.0.1:$host_port"
            ;;
          RabbitMQ)
            use_rabbit=1
            note "The API reaches this broker as host.docker.internal."
            rabbit_user=$(ask_value "RabbitMQ user" "guest")
            rabbit_pass=$(ask_value "RabbitMQ password" "guest")
            fill_empty RABBIT_HOST "host.docker.internal"
            fill_empty RABBIT_PORT "$host_port"
            fill_empty RABBIT_USER "$rabbit_user"
            fill_empty RABBIT_PASSWORD "$rabbit_pass"
            good "The error queue will use $name."
            ;;
          Postgres)
            use_pg=0
            note "This user must be allowed to create databases."
            pg_user=$(ask_value "Postgres user" "postgres")
            printf '  Postgres password: ' >&2
            read -r pg_pass || pg_pass=""
            fill_empty PGHOST "host.docker.internal"
            fill_empty PGPORT "$host_port"
            fill_empty PGUSER "$pg_user"
            fill_empty PGPASSWORD "$pg_pass"
            good "Databases will be created on $name."
            ;;
          Redis)
            use_redis=0
            fill_empty REDIS_HOST "host.docker.internal"
            fill_empty REDIS_PORT "$host_port"
            note "Allgreen uses Redis database 0 on that server."
            good "Alerts will use $name."
            ;;
        esac
      else
        note "Allgreen will not use $name."
      fi
    done < "$ps_file"
    rm -f "$ps_file"
    if [ "$offered" -eq 0 ]; then
      note "No published Postgres, Redis, RabbitMQ, or GlitchTip was found."
    fi
    if [ "$use_rabbit" -eq 0 ]; then
      printf '\n'
      note "RabbitMQ is the error queue. Product services publish to port 5672."
      if ask_yes "Start a new RabbitMQ container for that queue?" "Y"; then
        use_rabbit=1
      else
        note "Error collection stays off. You can set RABBIT_HOST in .env later."
      fi
    fi
    if [ "$use_rabbit" -eq 1 ] && [ -z "$(env_get RABBIT_HOST)" ]; then
      fill_empty RABBIT_HOST "rabbitmq"
      fill_empty RABBIT_PORT "5672"
      fill_empty RABBIT_USER "allgreen"
      fill_empty RABBIT_PASSWORD "$(env_get ALLGREEN_PASSWORD)"
      good "A RabbitMQ container will start. AMQP port 5672 is published for external senders."
    fi
  else
    note "This run has no terminal, so existing containers are not offered."
    note "Allgreen will start its own Postgres, Redis, GlitchTip, and RabbitMQ."
    use_rabbit=1
    fill_empty RABBIT_HOST "rabbitmq"
    fill_empty RABBIT_PORT "5672"
    fill_empty RABBIT_USER "allgreen"
    fill_empty RABBIT_PASSWORD "$(env_get ALLGREEN_PASSWORD)"
  fi
  if [ "$use_glitchtip" -eq 1 ] && docker ps --format '{{.Ports}}' 2>/dev/null | grep -q ':8000->'; then
    fill_empty GLITCHTIP_PORT 8001
    fill_empty GLITCHTIP_DOMAIN "http://127.0.0.1:8001"
    fill_empty PUBLIC_SENTRY_URL "http://127.0.0.1:8001"
    note "Port 8000 is already in use, so GlitchTip will listen on 8001."
  fi
  fill_empty USE_BUNDLED_POSTGRES "$use_pg"
  fill_empty USE_BUNDLED_REDIS "$use_redis"
  fill_empty USE_BUNDLED_GLITCHTIP "$use_glitchtip"
  fill_empty USE_BUNDLED_RABBIT "$use_rabbit"
  fill_empty INSTALL_CHOICES_DONE 1
else
  step "Use the choices from last time"
  good "Saved in .env. Delete INSTALL_CHOICES_DONE from .env to be asked again."
fi

use_pg=$(env_get USE_BUNDLED_POSTGRES)
use_redis=$(env_get USE_BUNDLED_REDIS)
use_glitchtip=$(env_get USE_BUNDLED_GLITCHTIP)
use_rabbit=$(env_get USE_BUNDLED_RABBIT)
# An older install that left the queue off is switched on unless .env already
# points at another broker.
if [ "$use_rabbit" != 1 ] && [ -z "$(env_get RABBIT_HOST)" ]; then
  use_rabbit=1
  env_drop USE_BUNDLED_RABBIT
  fill_empty USE_BUNDLED_RABBIT 1
  fill_empty RABBIT_HOST "rabbitmq"
  fill_empty RABBIT_PORT "5672"
  fill_empty RABBIT_USER "allgreen"
  fill_empty RABBIT_PASSWORD "$(env_get ALLGREEN_PASSWORD)"
fi
services="migrate serviceapi adminapi alerts web example"
if [ "$use_pg" = 1 ]; then
  # A leftover PGPASSWORD from an earlier choice is sent instead of
  # ALLGREEN_PASSWORD, and the bundled database then rejects the login.
  env_drop PGHOST
  env_drop PGPORT
  env_drop PGUSER
  env_drop PGPASSWORD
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

step "Download images and start"
note "Starting:"
for service in $services; do
  note "  $service"
done
printf '\n'
note "Downloading images. The first run can take a few minutes."
compose pull $services
printf '\n'
note "Starting the containers."
if ! compose up -d --no-build $services; then
  echo "A container failed. Last lines from migrate:" >&2
  logs=$(compose logs --tail 40 migrate 2>&1 || true)
  printf '%s\n' "$logs" >&2
  if printf '%s\n' "$logs" | grep -q "password authentication failed"; then
    echo "Postgres is already initialized with a different password." >&2
    echo "A new ALLGREEN_PASSWORD does not change that volume." >&2
    echo "A volume created by make dev uses the password allgreen." >&2
    echo "To keep that database, set ALLGREEN_PASSWORD=allgreen in .env and run sh install.sh again." >&2
    echo "To start empty instead, from this directory:" >&2
    echo "  docker compose down -v" >&2
    echo "  sh install.sh" >&2
  fi
  exit 1
fi

admin_pin=$(env_get ALLGREEN_ADMIN_PIN)
sentry=$(env_get PUBLIC_SENTRY_URL)
printf '\n%sAllgreen is ready%s\n' "$bold" "$reset"
printf '\n'
printf '  Open      %shttp://localhost:3000%s\n' "$green" "$reset"
printf '  Username  admin\n'
printf '  PIN       %s%s%s\n' "$bold" "$admin_pin" "$reset"
if [ -n "$sentry" ]; then
  printf '  Errors    %s\n' "$sentry"
fi
if [ "$(env_get USE_BUNDLED_RABBIT)" = 1 ] || [ -n "$(env_get RABBIT_HOST)" ]; then
  rabbit_port=$(env_get RABBIT_PORT)
  [ -n "$rabbit_port" ] || rabbit_port=5672
  printf '  Queue     amqp://%s:<password>@<this-host>:%s/\n' "$(env_get RABBIT_USER)" "$rabbit_port"
  note "Product services publish pickle batches to queue app-errors on that URL."
  note "Open TCP ${rabbit_port} on this machine for those senders. The password is ALLGREEN_PASSWORD in .env."
fi
printf '\n'
note "Passwords stay in .env in $(pwd). They are not printed."
note "Each machine agent must use the same ALLGREEN_PASSWORD."
printf '\n'
