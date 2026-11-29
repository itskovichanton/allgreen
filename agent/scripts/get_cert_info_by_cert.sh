#!/bin/bash

# Проверка наличия аргумента
if [ $# -ne 1 ]; then
  echo "Usage: $0 <certificate.cer>" >&2
  exit 1
fi

CERT_FILE="$1"

if [ ! -f "$CERT_FILE" ]; then
  echo "Error: File '$CERT_FILE' not found" >&2
  exit 1
fi

# .cer бывает и PEM, и DER. LibreSSL без -inform DER PEM-файл не ждёт и падает.
if LC_ALL=C grep -a -m 1 -q -- "-----BEGIN" "$CERT_FILE"; then
  INFORM=PEM
else
  INFORM=DER
fi

ERR_FILE=$(mktemp)
trap 'rm -f "$ERR_FILE"' EXIT

# Один вызов: четыре отдельных запуска openssl только размножают stderr.
# На ГОСТ R 34.10-2012 OpenSSL 4 пишет decode error публичного ключа
# (провайдера GOST нет), но notAfter/issuer/serial/fingerprint при этом читает
# и завершается с кодом 0. Этот шум ниже отфильтровывается.
if ! RAW=$(openssl x509 -inform "$INFORM" -in "$CERT_FILE" -noout \
    -enddate -issuer -serial -fingerprint -sha1 2>"$ERR_FILE"); then
  cat "$ERR_FILE" >&2
  echo "Error: failed to read certificate '$CERT_FILE'" >&2
  exit 1
fi

# OpenSSL 3+ пишет "sha1 Fingerprint=", LibreSSL — "SHA1 Fingerprint=",
# старый OpenSSL — "Fingerprint=". Префикс до '=' нельзя оставлять в отпечатке.
EXP_DATE=$(printf '%s\n' "$RAW" | sed -n 's/^notAfter=//p' | sed 's/\([0-9]\)\(UTC\|GMT\)/\1 \2/')
ISSUER=$(printf '%s\n' "$RAW" | sed -n 's/^issuer=//p')
SERIAL=$(printf '%s\n' "$RAW" | sed -n 's/^serial=//p' | sed 's/^/0x/')
THUMBPRINT=$(printf '%s\n' "$RAW" | sed -n 's/.*[Ff]ingerprint=//p' | tr ':' '.')

if [ -z "$EXP_DATE" ] || [ -z "$ISSUER" ] || [ -z "$SERIAL" ] || [ -z "$THUMBPRINT" ]; then
  cat "$ERR_FILE" >&2
  echo "Error: failed to read certificate '$CERT_FILE'" >&2
  exit 1
fi

# Настоящую ошибку openssl показываем. Известный шум ГОСТ-ключа — нет:
# запрошенные поля от публичного ключа не зависят.
REAL_ERR=$(grep -v -E 'X509_PUBKEY_get0:decode error|unable to get certs public key' "$ERR_FILE" || true)
if [ -n "$REAL_ERR" ]; then
  printf '%s\n' "$REAL_ERR" >&2
  echo "Error: failed to read certificate '$CERT_FILE'" >&2
  exit 1
fi

JSON_OUTPUT=$(jq -n \
  --arg exp_date "$EXP_DATE" \
  --arg issuer "$ISSUER" \
  --arg serial "$SERIAL" \
  --arg thumbprint "$THUMBPRINT" \
  '{
    exp_date: $exp_date,
    issuer: $issuer,
    serial: $serial,
    thumbprint: $thumbprint
  }'
)

echo "$JSON_OUTPUT"
