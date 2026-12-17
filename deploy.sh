#!/bin/bash
# Pull latest main and restart pdfine services on the VPS.
set -euo pipefail
cd /opt/pdfine

echo "==> git"
git fetch origin
git reset --hard origin/main
git log -1 --oneline

echo "==> frontend build"
if [ -d frontend ]; then
  (cd frontend && npm run build)
fi

echo "==> restart"
systemctl restart pdfine-api
systemctl restart pdfine-web 2>/dev/null || true
systemctl is-active pdfine-api
systemctl is-active pdfine-web 2>/dev/null || true

echo "==> done"
