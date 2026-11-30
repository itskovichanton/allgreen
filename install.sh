#!/bin/sh
# Pull the published images and start Allgreen. Re-running keeps an existing .env.
set -eu
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Install Docker with the Compose plugin, then run this again." >&2
  exit 1
fi
if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl is required to generate passwords." >&2
  exit 1
fi

if [ ! -f .env ]; then
  cp .env.example .env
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

docker compose pull
docker compose up -d

admin_pin=$(awk -F= '$1=="ALLGREEN_ADMIN_PIN" {print substr($0, index($0,"=")+1)}' .env)
printf '\nAllgreen is up.\n'
printf 'Open http://localhost:3000\n'
printf 'Username: admin\n'
printf 'PIN: %s\n' "$admin_pin"
printf 'Passwords are in .env. The agent on each machine uses ALLGREEN_PASSWORD.\n'
