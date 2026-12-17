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

echo "env:"
grep PAGE_LIMITS "$ENV_FILE" || true

./.venv/bin/python <<'PY'
from pathlib import Path
import sqlite3
from backend.config import get_settings

db = Path("/opt/pdfine/backend/data/app.db")
if db.is_file():
    conn = sqlite3.connect(db)
    conn.execute("UPDATE users SET pages_balance = 9999")
    conn.commit()
    rows = conn.execute("SELECT id, pages_balance FROM users").fetchall()
    conn.close()
    print("users:", rows)
else:
    print("db not found:", db)

print("page_limits_enabled=", get_settings().page_limits_enabled)
PY
