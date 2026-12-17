#!/bin/bash
# Disable page charging for testing. Safe to run multiple times.
set -e
cd /opt/pdfine

ENV_FILE=/opt/pdfine/.env
if grep -q '^PAGE_LIMITS_ENABLED=' "$ENV_FILE" 2>/dev/null; then
  sed -i 's/^PAGE_LIMITS_ENABLED=.*/PAGE_LIMITS_ENABLED=false/' "$ENV_FILE"
else
  printf '\nPAGE_LIMITS_ENABLED=false\n' >> "$ENV_FILE"
fi

DB=/opt/pdfine/backend/data/app.db
if [ -f "$DB" ]; then
  sqlite3 "$DB" "UPDATE users SET pages_balance = 9999;"
  echo "users:"
  sqlite3 "$DB" "SELECT id, pages_balance FROM users;"
else
  echo "db not found: $DB"
fi

echo "env:"
grep PAGE_LIMITS "$ENV_FILE" || true

cd /opt/pdfine
./.venv/bin/python -c "from backend.config import get_settings; print('page_limits_enabled=', get_settings().page_limits_enabled)"
