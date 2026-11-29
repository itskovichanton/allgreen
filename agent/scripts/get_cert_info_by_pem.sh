#!/bin/bash

# Скрипт для извлечения данных из PEM/KEY файлов
# Использование: ./cert_info.sh <файл.pem|файл.key>

# Проверка наличия аргумента
if [ $# -ne 1 ]; then
  echo "Usage: $0 <certificate.pem|certificate.key>"
  exit 1
fi

CERT_FILE="$1"

# Проверка существования файла
if [ ! -f "$CERT_FILE" ]; then
  echo "Error: File '$CERT_FILE' not found"
  exit 1
fi

# Определяем тип файла по расширению
if [[ "$CERT_FILE" == *.key ]]; then
  # Для KEY файлов - это приватный ключ
  # Извлекаем только публичную информацию
#  echo "Processing private key file..." >&2

  # Извлекаем информацию из приватного ключа
  KEY_TYPE=$(openssl rsa -in "$CERT_FILE" -text -noout 2>/dev/null | head -1 || echo "unknown")
  KEY_SIZE=$(openssl rsa -in "$CERT_FILE" -text -noout 2>/dev/null | grep "Private-Key" | grep -oP '\d+' || echo "unknown")

  # Формируем JSON для ключа
  JSON_OUTPUT=$(jq -n \
    --arg type "$KEY_TYPE" \
    --arg size "$KEY_SIZE" \
    --arg file "$CERT_FILE" \
    '{
      type: "private_key",
      key_type: $type,
      key_size: $size,
      file_name: $file
    }')

elif [[ "$CERT_FILE" == *.pem ]] || [[ "$CERT_FILE" == *.crt ]]; then
  # Для PEM/CERT файлов - это сертификат
#  echo "Processing certificate file..." >&2

  # Проверка что файл действительно содержит сертификат
  if ! openssl x509 -in "$CERT_FILE" -noout 2>/dev/null; then
    echo "Error: '$CERT_FILE' is not a valid certificate file"
    exit 1
  fi

  # Извлечение данных из сертификата
  EXP_DATE=$(openssl x509 -in "$CERT_FILE" -noout -enddate 2>/dev/null | sed 's/notAfter=//;s/UTC/ UTC/')
  ISSUER=$(openssl x509 -in "$CERT_FILE" -noout -issuer 2>/dev/null | sed 's/^issuer=//')
  SUBJECT=$(openssl x509 -in "$CERT_FILE" -noout -subject 2>/dev/null | sed 's/^subject=//')
  SERIAL=$(openssl x509 -in "$CERT_FILE" -noout -serial 2>/dev/null | sed 's/^serial=//;s/^/0x/')
  THUMBPRINT=$(openssl x509 -in "$CERT_FILE" -noout -fingerprint 2>/dev/null | sed 's/^Fingerprint=//;s/:/./g')
  START_DATE=$(openssl x509 -in "$CERT_FILE" -noout -startdate 2>/dev/null | sed 's/^notBefore=//')

  # Альтернативный thumbprint через SHA256 (более безопасный)
  THUMBPRINT_SHA256=$(openssl x509 -in "$CERT_FILE" -noout -fingerprint -sha256 2>/dev/null | sed 's/^Fingerprint=//;s/:/./g')

  # Проверяем, истек ли сертификат
  EXP_TIMESTAMP=$(date -d "$EXP_DATE" +%s 2>/dev/null)
  NOW_TIMESTAMP=$(date +%s)
  if [ "$EXP_TIMESTAMP" -lt "$NOW_TIMESTAMP" ]; then
    STATUS="expired"
  else
    STATUS="valid"
  fi

  # Формирование JSON
  JSON_OUTPUT=$(jq -n \
    --arg exp_date "$EXP_DATE" \
    --arg start_date "$START_DATE" \
    --arg issuer "$ISSUER" \
    --arg subject "$SUBJECT" \
    --arg serial "$SERIAL" \
    --arg thumbprint "$THUMBPRINT" \
    --arg thumbprint_sha256 "$THUMBPRINT_SHA256" \
    --arg status "$STATUS" \
    --arg file "$CERT_FILE" \
    '{
      type: "certificate",
      exp_date: $exp_date,
      start_date: $start_date,
      issuer: $issuer,
      subject: $subject,
      serial: $serial,
      thumbprint: $thumbprint,
      thumbprint_sha256: $thumbprint_sha256,
      status: $status,
      file_name: $file
    }')

else
  echo "Error: Unsupported file type. Use .pem, .crt, or .key files"
  exit 1
fi

# Вывод результата
echo "$JSON_OUTPUT"