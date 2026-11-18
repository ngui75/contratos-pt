#!/usr/bin/env bash
# Instalação única, como root, no mesmo LXC dos voos (Debian, Python 3.11+ do sistema,
# sem venv: só biblioteca padrão). A partir do pve3:
#   pct exec 116 -- bash /home/dev/contratos-pt/deploy/install.sh
set -euo pipefail
DEV_USER=dev
SRC=/home/$DEV_USER/contratos-pt
APP=/opt/contratos-pt
CFG=/etc/contratos-pt
DATA=/var/lib/contratos-pt

python3 -c 'import sys, sqlite3; assert sys.version_info >= (3, 11); sqlite3.connect(":memory:").execute("create virtual table t using fts5(a)")' \
  || { echo "Precisa de Python ≥ 3.11 com SQLite FTS5."; exit 1; }

id contratos >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin contratos

install -d -m 755 "$APP"
rm -rf "$APP/app"
cp -R -P "$SRC/app" "$APP/app"
find "$APP/app" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$APP"; chmod -R go-w,a+rX "$APP"

install -d -m 750 -o root -g contratos "$CFG"
if [ ! -f "$CFG/config.toml" ]; then
  install -m 640 -o root -g contratos "$SRC/config/config.example.toml" "$CFG/config.toml"
  echo "Configuração criada em $CFG/config.toml"
fi
install -d -m 750 -o contratos -g contratos "$DATA"

install -m 644 "$SRC/deploy/contratos-pt.service" /etc/systemd/system/contratos-pt.service
install -m 755 -o root -g root "$SRC/deploy/contratos-deploy" /usr/local/sbin/contratos-deploy
cat > /etc/sudoers.d/contratos-dev <<EOT
$DEV_USER ALL=(root) NOPASSWD: /usr/local/sbin/contratos-deploy, /usr/local/sbin/contratos-deploy rollback
$DEV_USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart contratos-pt
EOT
chmod 440 /etc/sudoers.d/contratos-dev
visudo -cf /etc/sudoers.d/contratos-dev >/dev/null

systemctl daemon-reload
systemctl enable --now contratos-pt.service
sleep 2
systemctl --no-pager --lines=5 status contratos-pt || true
cat <<EOT

Pronto. Página: http://<ip-do-lxc>:8082/
A 1.ª importação (anúncios 2025–2026, contratos 2024–2026) demora ~5 minutos:
  journalctl -u contratos-pt -f
Deploys seguintes, como dev:  sudo contratos-deploy
EOT
