#!/bin/bash

if [ "$#" -ne 2 ]; then
    echo "Использование: $0 <имя pfx файла> <пароль>"
    exit 1
fi

PFX_FILE=$1
PASSWORD=$2
PEM_FILE="${PFX_FILE%.pfx}.pem"

# Извлекаем только сертификат (без приватного ключа и CA-цепочки)
if [ ! -f "$PEM_FILE" ]; then
    openssl pkcs12 -in "$PFX_FILE" -out "$PEM_FILE" -nokeys -clcerts -passin pass:"$PASSWORD" || {
        echo "Ошибка: не удалось извлечь сертификат из $PFX_FILE" >&2
        exit 1
    }
fi

# Получаем дату истечения
EXPIRY_DATE=$(openssl x509 -in "$PEM_FILE" -noout -enddate | cut -d= -f2)

# Получаем Issuer
ISSUER=$(openssl x509 -in "$PEM_FILE" -noout -issuer | cut -d= -f2-)

# Получаем Serial Number
SERIAL=$(openssl x509 -in "$PEM_FILE" -noout -serial | cut -d= -f2)

# Получаем Thumbprint (SHA-1, как в Windows)
THUMBPRINT=$(openssl x509 -in "$PEM_FILE" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d ':')

SUBJECT=$(openssl x509 -in "$PEM_FILE" -noout -subject | cut -d= -f2-)

# Формируем JSON-результат
RESULT=$(jq -n \
    --arg subject "$SUBJECT" \
    --arg expiry_date "$EXPIRY_DATE" \
    --arg issuer "$ISSUER" \
    --arg serial "$SERIAL" \
    --arg thumbprint "$THUMBPRINT" \
    '{subject: $subject, expiry_date: $expiry_date, issuer: $issuer, serial: $serial, thumbprint: $thumbprint}')

# Вывод результата
echo "$RESULT"