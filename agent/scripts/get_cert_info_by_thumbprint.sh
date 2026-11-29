#!/bin/bash

# Проверка, что передан параметр thumbprint
if [ "$#" -ne 1 ]; then
    echo "Использование: $0 <thumbprint>"
    exit 1
fi

THUMBPRINT="$1"

# Получение данных сертификата по thumbprint
CERT_DATA=$(/opt/cprocsp/bin/amd64/certmgr -list | grep -B 7 -A 7 "$THUMBPRINT")

# Проверка, что сертификат найден
if [ -z "$CERT_DATA" ]; then
    echo "Сертификат с отпечатком $THUMBPRINT не найден."
    exit 1
fi

CERT_DATA=$(echo "$CERT_DATA" | \
    sed -e 's/Издатель/Issuer/g' \
        -e 's/Серийный номер/Serial/g' \
        -e 's/SHA1 отпечаток/SHA1 Thumbprint/g' \
        -e 's/Истекает/Not valid after/g' \
        -e 's/Субъект/Subject/g')

# Извлечение необходимых данных
EXPIRATION_DATE=$(echo "$CERT_DATA" | grep "Not valid after" | awk '{print substr($0, index($0,$5))}')
ISSUER=$(echo "$CERT_DATA" | grep "Issuer" | cut -d':' -f2 | xargs)
SERIAL=$(echo "$CERT_DATA" | grep "Serial" | cut -d':' -f2 | xargs)
THUMBPRINT=$(echo "$CERT_DATA" | grep "SHA1 Thumbprint" | cut -d':' -f2 | xargs)
SUBJECT=$(echo "$CERT_DATA" | grep "Subject" | cut -d':' -f2 | xargs)

# Формируем JSON-выход
JSON_OUTPUT=$(jq -n \
    --arg expiration_date "$EXPIRATION_DATE" \
    --arg issuer "$ISSUER" \
    --arg serial "$SERIAL" \
    --arg subject "$SUBJECT" \
    --arg thumbprint "$THUMBPRINT" \
    '{subject: $subject, expiration_date: $expiration_date, issuer: $issuer, serial: $serial, thumbprint: $thumbprint}')

# Вывод результата в формате JSON
echo "$JSON_OUTPUT"
