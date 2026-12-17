#!/bin/bash
# Force OpenSSH onto port 22 only (AdminVPS often also binds 443), then start nginx.
set -e
cd /opt/pdfine

echo "=== before ==="
ss -lntp | grep -E ':443|:80|:22' || true
echo "=== sshd -T ports ==="
sshd -T 2>/dev/null | grep -i '^port' || true
echo "=== systemd ssh unit ==="
systemctl cat ssh 2>/dev/null | head -n 40 || systemctl cat sshd 2>/dev/null | head -n 40 || true

# Clean config Port 443 lines
for f in /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf; do
  [ -f "$f" ] || continue
  sed -i -E '/^[[:space:]]*#?[[:space:]]*Port[[:space:]]+443/d' "$f"
done
if ! grep -qE '^[[:space:]]*Port[[:space:]]+22' /etc/ssh/sshd_config; then
  printf '\nPort 22\n' >> /etc/ssh/sshd_config
fi

# Systemd override: ignore any extra ports, listen only on 22
mkdir -p /etc/systemd/system/ssh.service.d
cat >/etc/systemd/system/ssh.service.d/port22.conf <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/sshd -D -p 22
EOF

# Same for sshd.service name if used
mkdir -p /etc/systemd/system/sshd.service.d
cat >/etc/systemd/system/sshd.service.d/port22.conf <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/sshd -D -p 22
EOF

systemctl stop ssh.socket 2>/dev/null || true
systemctl stop sshd.socket 2>/dev/null || true
systemctl disable ssh.socket 2>/dev/null || true
systemctl mask ssh.socket 2>/dev/null || true
systemctl stop ssh 2>/dev/null || true
systemctl stop sshd 2>/dev/null || true
killall sshd 2>/dev/null || true
sleep 2
fuser -k 443/tcp 2>/dev/null || true
fuser -k 80/tcp 2>/dev/null || true
sleep 1

systemctl daemon-reload
systemctl start ssh 2>/dev/null || systemctl start sshd
sleep 1

echo "=== after ssh start ==="
sshd -T 2>/dev/null | grep -i '^port' || true
ss -lntp | grep -E ':443|:22' || true

if ss -lntp | grep -qE '[:.]443 '; then
  echo "ERROR: 443 still busy:"
  ss -lntp | grep 443
  # Last resort: kill sshd again and start manually on 22 only
  killall sshd 2>/dev/null || true
  sleep 1
  fuser -k 443/tcp 2>/dev/null || true
  /usr/sbin/sshd -p 22
  sleep 1
  ss -lntp | grep -E ':443|:22' || true
fi

if ss -lntp | grep -qE '[:.]443 '; then
  echo "FATAL: cannot free 443"
  exit 1
fi

nginx -t
systemctl start nginx
systemctl restart pdfine-api
systemctl restart pdfine-web

echo "=== done ==="
systemctl is-active nginx || true
systemctl is-active pdfine-api || true
systemctl is-active pdfine-web || true
ss -lntp | grep -E ':443|:80|:22|:3000|:8000' || true
