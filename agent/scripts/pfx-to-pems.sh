#!/bin/sh

# File names
PFX_FILE="certificate.pfx"
CERT_OUT="client-cert.pem"
KEY_OUT="client-key.pem"

# Check source file exists
if [ ! -f "$PFX_FILE" ]; then
    echo "Error: File $PFX_FILE not found in the current directory!"
    exit 1
fi

# Prompt for PFX password
echo -n "Enter PFX file password: "
stty -echo
read -r PASSWORD
stty echo
echo ""

# Extract certificate
echo "Exporting certificate..."
if openssl pkcs12 -in "$PFX_FILE" -clcerts -nokeys -out "$CERT_OUT" -password pass:"$PASSWORD" 2>/dev/null; then
    echo "Success: $CERT_OUT created."
else
    echo "Certificate export failed (wrong password?)."
    exit 1
fi

# Extract private key (unencrypted)
echo "Exporting private key..."
if openssl pkcs12 -in "$PFX_FILE" -nocerts -out "$KEY_OUT" -nodes -password pass:"$PASSWORD" 2>/dev/null; then
    echo "Success: $KEY_OUT created."
else
    echo "Private key export failed."
    exit 1
fi

echo "Done! All files created successfully."
