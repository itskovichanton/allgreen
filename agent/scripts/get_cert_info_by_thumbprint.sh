#!/bin/bash

# Require thumbprint argument
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <thumbprint>"
    exit 1
fi

THUMBPRINT="$1"

# Fetch certificate by thumbprint
CERT_DATA=$(/opt/cprocsp/bin/amd64/certmgr -list | grep -B 7 -A 7 "$THUMBPRINT")

# Ensure certificate exists
if [ -z "$CERT_DATA" ]; then
    echo "Certificate with thumbprint $THUMBPRINT not found."
    exit 1
fi

# CryptoPro certmgr prints field names in Russian. These are the UTF-8 bytes of those labels.
CERT_DATA=$(echo "$CERT_DATA" | \
    sed -e "s/$(printf '\320\230\320\267\320\264\320\260\321\202\320\265\320\273\321\214')/Issuer/g" \
        -e "s/$(printf '\320\241\320\265\321\200\320\270\320\271\320\275\321\213\320\271\040\320\275\320\276\320\274\320\265\321\200')/Serial/g" \
        -e "s/SHA1 $(printf '\320\276\321\202\320\277\320\265\321\207\320\260\321\202\320\276\320\272')/SHA1 Thumbprint/g" \
        -e "s/$(printf '\320\230\321\201\321\202\320\265\320\272\320\260\320\265\321\202')/Not valid after/g" \
        -e "s/$(printf '\320\241\321\203\320\261\321\212\320\265\320\272\321\202')/Subject/g")

# Parse fields
EXPIRATION_DATE=$(echo "$CERT_DATA" | grep "Not valid after" | awk '{print substr($0, index($0,$5))}')
ISSUER=$(echo "$CERT_DATA" | grep "Issuer" | cut -d':' -f2 | xargs)
SERIAL=$(echo "$CERT_DATA" | grep "Serial" | cut -d':' -f2 | xargs)
THUMBPRINT=$(echo "$CERT_DATA" | grep "SHA1 Thumbprint" | cut -d':' -f2 | xargs)
SUBJECT=$(echo "$CERT_DATA" | grep "Subject" | cut -d':' -f2 | xargs)

# Build JSON output
JSON_OUTPUT=$(jq -n \
    --arg expiration_date "$EXPIRATION_DATE" \
    --arg issuer "$ISSUER" \
    --arg serial "$SERIAL" \
    --arg subject "$SUBJECT" \
    --arg thumbprint "$THUMBPRINT" \
    '{subject: $subject, expiration_date: $expiration_date, issuer: $issuer, serial: $serial, thumbprint: $thumbprint}')

# Print JSON result
echo "$JSON_OUTPUT"
