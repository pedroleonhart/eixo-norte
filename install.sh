#!/usr/bin/env bash
# ===========================================================================
# Instalador autônomo do Dashboard Eixo Norte (VALE / Carajás) numa VM Ubuntu.
# Uso:
#   sudo bash install.sh
# Rode a partir da pasta do projeto já extraída (onde está este script).
# ===========================================================================
set -euo pipefail

APP_DIR="/opt/eixo-norte"
RUN_USER="${SUDO_USER:-$USER}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo ">>> Instalando como usuário-alvo: ${RUN_USER}"
echo ">>> Origem dos arquivos: ${SRC_DIR}"

# 1) Pacotes-base ----------------------------------------------------------
echo ">>> [1/7] Instalando pacotes-base (python, nginx, etc.)"
apt update
apt install -y python3 python3-venv python3-pip git nginx curl unzip tzdata ca-certificates

# 2) Fuso horário ----------------------------------------------------------
echo ">>> [2/7] Definindo fuso horário America/Sao_Paulo"
timedatectl set-timezone America/Sao_Paulo || true

# 3) Copiar projeto para /opt/eixo-norte -----------------------------------
echo ">>> [3/7] Copiando projeto para ${APP_DIR}"
mkdir -p "${APP_DIR}"
# evita copiar o próprio .venv/.git de origem
rsync -a --exclude='.venv' --exclude='.git' "${SRC_DIR}/" "${APP_DIR}/" 2>/dev/null || cp -r "${SRC_DIR}/." "${APP_DIR}/"
mkdir -p "${APP_DIR}/output" "${APP_DIR}/logs"
chown -R "${RUN_USER}":"${RUN_USER}" "${APP_DIR}"

# 4) Ambiente virtual + dependências ---------------------------------------
echo ">>> [4/7] Criando virtualenv e instalando dependências"
sudo -u "${RUN_USER}" python3 -m venv "${APP_DIR}/.venv"
sudo -u "${RUN_USER}" "${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip
sudo -u "${RUN_USER}" "${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

# 5) Primeira execução do pipeline -----------------------------------------
echo ">>> [5/7] Rodando o pipeline pela primeira vez"
sudo -u "${RUN_USER}" "${APP_DIR}/.venv/bin/python" "${APP_DIR}/monitor_daily_dashboard_blocks.py" || \
  echo "    (aviso: pipeline retornou erro de coleta; o painel ainda abre com o JSON existente)"

# 6) NGINX -----------------------------------------------------------------
echo ">>> [6/7] Configurando NGINX"
cp "${APP_DIR}/nginx-eixo-norte.conf" /etc/nginx/sites-available/eixo-norte
ln -sf /etc/nginx/sites-available/eixo-norte /etc/nginx/sites-enabled/eixo-norte
rm -f /etc/nginx/sites-enabled/default
chmod -R a+rX "${APP_DIR}"
nginx -t
systemctl restart nginx
systemctl enable nginx

# 7) systemd service + timer -----------------------------------------------
echo ">>> [7/7] Instalando service + timer (08:00 e 16:00 BRT)"
sed "s/SEU_USUARIO/${RUN_USER}/g" "${APP_DIR}/systemd/eixo-norte.service" > /etc/systemd/system/eixo-norte.service
cp "${APP_DIR}/systemd/eixo-norte.timer" /etc/systemd/system/eixo-norte.timer
systemctl daemon-reload
systemctl enable --now eixo-norte.timer

echo ""
echo "============================================================"
echo " Instalação concluída."
echo " Dashboard:        http://<IP_DA_VM>/"
echo " Próximos disparos: systemctl list-timers eixo-norte.timer"
echo " Rodar agora:       sudo systemctl start eixo-norte.service"
echo " Logs:              tail -f ${APP_DIR}/logs/monitor.log"
echo "============================================================"
