#!/bin/bash
# Free :443 from sshd and start nginx. Run: bash fix443.sh
set -e
cd /opt/pdfine

echo "=== before ==="
ss -lntp | grep -E ':443|:80|:22' || true

for f in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
  [ -f "$f" ] || continue
  if grep -qE '^[[:space:]]*Port[[:space:]]+443' "$f"; then
    sed -i -E 's/^([[:space:]]*)Port[[:space:]]+443/\1# Port 443 (disabled for nginx)/' "$f"
    echo "updated $f"
  fi
done

# Stop ssh so it releases 443, then start again with Port 22 only
systemctl stop ssh 2>/dev/null || systemctl stop sshd 2>/dev/null || true
sleep 1
# Kill whatever still holds HTTPS port (never touch PID 1)
if command -v fuser >/dev/null 2>&1; then
  fuser -k 443/tcp 2>/dev/null || true
  fuser -k 80/tcp 2>/dev/null || true
fi
sleep 1

systemctl start ssh 2>/dev/null || systemctl start sshd
sleep 1

nginx -t
systemctl start nginx
systemctl restart pdfine-api
systemctl restart pdfine-web

echo "=== active ==="
systemctl is-active nginx || true
systemctl is-active pdfine-api || true
systemctl is-active pdfine-web || true

echo "=== after ==="
ss -lntp | grep -E ':443|:80|:22|:3000|:8000' || true
