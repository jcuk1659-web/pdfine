#!/bin/bash
# Enable OCR_ENABLED in .env and restart API. Safe to run multiple times.
set -e
cd /opt/pdfine
ENV_FILE=/opt/pdfine/.env

if grep -q '^OCR_ENABLED=' "$ENV_FILE" 2>/dev/null; then
  sed -i 's/^OCR_ENABLED=.*/OCR_ENABLED=true/' "$ENV_FILE"
else
  printf '\nOCR_ENABLED=true\n' >> "$ENV_FILE"
fi

echo "env:"
grep OCR_ENABLED "$ENV_FILE" || true

systemctl restart pdfine-api
systemctl is-active pdfine-api
