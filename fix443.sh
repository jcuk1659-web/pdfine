#!/bin/bash
# Force SSH off :443, then start nginx. Safe from VNC (not SSH).
set -e
cd /opt/pdfine

echo "=== ssh config mentions of 443 ==="
grep -rnE 'Port|ListenAddress|443' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null || true

# Strip any Port 443 (active or already commented variants we re-enable by mistake)
for f in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
  [ -f "$f" ] || continue
  # delete lines that set Port 443 (commented or not)
  sed -i -E '/^[[:space:]]*#?[[:space:]]*Port[[:space:]]+443/d' "$f"
done

# Ensure only Port 22 remains
if ! grep -qE '^[[:space:]]*Port[[:space:]]+22' /etc/ssh/sshd_config; then
  printf '\nPort 22\n' >> /etc/ssh/sshd_config
fi

echo "=== Port lines after edit ==="
grep -nE '^[[:space:]]*Port' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/* 2>/dev/null || true

echo "=== effective sshd ports ==="
sshd -T 2>/dev/null | grep -i '^port' || true

echo "=== stopping ssh ==="
systemctl stop ssh.socket 2>/dev/null || true
systemctl stop ssh 2>/dev/null || true
systemctl stop sshd.socket 2>/dev/null || true
systemctl stop sshd 2>/dev/null || true
killall sshd 2>/dev/null || true
sleep 2

echo "=== kill holders of 443/80 ==="
fuser -k 443/tcp 2>/dev/null || true
fuser -k 80/tcp 2>/dev/null || true
sleep 1

echo "=== listeners mid ==="
ss -lntp | grep -E ':443|:80|:22' || echo "(none on 22/80/443)"

echo "=== start ssh ==="
systemctl start ssh 2>/dev/null || systemctl start sshd
sleep 1

echo "=== effective ports after start ==="
sshd -T 2>/dev/null | grep -i '^port' || true
ss -lntp | grep -E ':443|:22' || true

if ss -lntp | grep -q ':443'; then
  echo "ERROR: something still on 443:"
  ss -lntp | grep ':443'
  exit 1
fi

nginx -t
systemctl start nginx
systemctl restart pdfine-api
systemctl restart pdfine-web

echo "=== done ==="
systemctl is-active nginx
systemctl is-active pdfine-api
systemctl is-active pdfine-web
ss -lntp | grep -E ':443|:80|:22|:3000|:8000' || true
