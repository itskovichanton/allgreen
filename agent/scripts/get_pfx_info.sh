#!/bin/bash

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <pfx file name> <password>"
    exit 1
fi

PFX_FILE=$1
PASSWORD=$2
PEM_FILE="${PFX_FILE%.pfx}.pem"

# Extract certificate only (no private key or CA chain)
if [ ! -f "$PEM_FILE" ]; then
    openssl pkcs12 -in "$PFX_FILE" -out "$PEM_FILE" -nokeys -clcerts -passin pass:"$PASSWORD" || {
        echo "Error: could not extract certificate from $PFX_FILE" >&2
        exit 1
    }
fi

# Expiry date
EXPIRY_DATE=$(openssl x509 -in "$PEM_FILE" -noout -enddate | cut -d= -f2)

# Issuer
ISSUER=$(openssl x509 -in "$PEM_FILE" -noout -issuer | cut -d= -f2-)

# Serial number
SERIAL=$(openssl x509 -in "$PEM_FILE" -noout -serial | cut -d= -f2)

# Thumbprint (SHA-1, Windows style)
THUMBPRINT=$(openssl x509 -in "$PEM_FILE" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d ':')

SUBJECT=$(openssl x509 -in "$PEM_FILE" -noout -subject | cut -d= -f2-)

# Build JSON result
RESULT=$(jq -n \
    --arg subject "$SUBJECT" \
    --arg expiry_date "$EXPIRY_DATE" \
    --arg issuer "$ISSUER" \
    --arg serial "$SERIAL" \
    --arg thumbprint "$THUMBPRINT" \
    '{subject: $subject, expiry_date: $expiry_date, issuer: $issuer, serial: $serial, thumbprint: $thumbprint}')

# Print result
echo "$RESULT"