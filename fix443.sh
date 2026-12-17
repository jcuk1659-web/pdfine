#!/bin/bash
# SSH was bound to :443 and blocked nginx HTTPS. Move SSH off 443 and start nginx.
set -e

echo "ssh ports before:"
ss -lntp | grep -E ':443|:22' || true

# Comment any Port 443 lines in main config and drop-ins
for f in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
  [ -f "$f" ] || continue
  if grep -qE '^[[:space:]]*Port[[:space:]]+443' "$f"; then
    sed -i -E 's/^([[:space:]]*)Port[[:space:]]+443/\1# Port 443 (disabled for nginx)/' "$f"
    echo "updated $f"
  fi
done

echo "Port lines now:"
grep -nE '^[[:space:]]*#?[[:space:]]*Port' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/* 2>/dev/null || true

systemctl restart ssh 2>/dev/null || systemctl restart sshd
sleep 1

# Free 443 if anything leftover (not PID 1)
fuser -k 443/tcp 2>/dev/null || true
sleep 1

nginx -t
systemctl start nginx
systemctl restart pdfine-api
systemctl restart pdfine-web

echo "active:"
systemctl is-active nginx
systemctl is-active pdfine-api
systemctl is-active pdfine-web

echo "listeners:"
ss -lntp | grep -E ':443|:80|:22|:3000|:8000' || true
