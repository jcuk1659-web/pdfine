#!/bin/bash
# Re-enable page charging after staging tests.
set -e
cd /opt/pdfine

ENV_FILE=/opt/pdfine/.env
if grep -q '^PAGE_LIMITS_ENABLED=' "$ENV_FILE" 2>/dev/null; then
  sed -i 's/^PAGE_LIMITS_ENABLED=.*/PAGE_LIMITS_ENABLED=true/' "$ENV_FILE"
else
  printf '\nPAGE_LIMITS_ENABLED=true\n' >> "$ENV_FILE"
fi

echo "env:"
grep PAGE_LIMITS "$ENV_FILE" || true

systemctl restart pdfine-api
./.venv/bin/python - <<'PY'
from backend.config import get_settings
print("page_limits_enabled=", get_settings().page_limits_enabled)
PY
