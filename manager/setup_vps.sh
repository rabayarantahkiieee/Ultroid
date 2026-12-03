#!/usr/bin/env bash
# SosmedBot Manager - pemasang otomatis untuk VPS Ubuntu/Debian
# Pakai (sebagai root):
#   curl -fsSL https://raw.githubusercontent.com/rabayarantahkiieee/Ultroid/main/manager/setup_vps.sh | bash
# atau: bash manager/setup_vps.sh
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/rabayarantahkiieee/Ultroid.git}"
BRANCH="${BRANCH:-main}"
BASE=/srv/sosmedbot
APP=$BASE/app
VENV=$BASE/venv

[ "$(id -u)" = 0 ] || { echo "Jalankan sebagai root."; exit 1; }
echo "==> [1/6] Memasang paket sistem"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3 python3-venv python3-pip ffmpeg mediainfo curl ca-certificates docker.io >/dev/null
systemctl enable --now docker >/dev/null

echo "==> [2/6] Mengambil kode SosmedBot"
mkdir -p $BASE && chmod 711 $BASE
if [ -d $APP/.git ]; then
  git -C $APP pull --ff-only
else
  git clone -q -b "$BRANCH" "$REPO_URL" $APP
fi
chmod 700 $APP

echo "==> [3/6] Membuat virtualenv & memasang dependensi (agak lama)"
[ -x $VENV/bin/python ] || python3 -m venv $VENV
$VENV/bin/pip install -q -U pip wheel
$VENV/bin/pip install -q -r $APP/requirements.txt -r $APP/manager/requirements.txt
$VENV/bin/pip install -q -r $APP/resources/startup/optional-requirements.txt || \
  echo "   (sebagian paket opsional gagal dipasang, tidak masalah)"
chmod -R a+rX $VENV

echo "==> [4/6] Menyiapkan MongoDB (Docker, hanya localhost)"
MONGO_PW_FILE=$BASE/.mongo_pw
[ -f $MONGO_PW_FILE ] || (umask 077; head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' > $MONGO_PW_FILE)
MONGO_PW=$(cat $MONGO_PW_FILE)
if grep -q avx /proc/cpuinfo; then MONGO_IMG=mongo:7; else MONGO_IMG=mongo:4.4; fi
if ! docker ps -a --format '{{.Names}}' | grep -qx sosmed-mongo; then
  docker run -d --name sosmed-mongo --restart always \
    -p 127.0.0.1:27017:27017 -v $BASE/mongo:/data/db \
    -e MONGO_INITDB_ROOT_USERNAME=admin -e MONGO_INITDB_ROOT_PASSWORD="$MONGO_PW" \
    $MONGO_IMG >/dev/null
  echo "   menunggu MongoDB siap…"; sleep 15
fi

echo "==> [5/6] Konfigurasi manager"
ENVF=$APP/manager/.env
if [ ! -f $ENVF ]; then
  read -rp "API_ID (my.telegram.org): " API_ID </dev/tty
  read -rp "API_HASH: " API_HASH </dev/tty
  read -rp "Token bot manager dari @BotFather: " BOT_TOKEN </dev/tty
  read -rp "ID Telegram admin (pisahkan koma): " ADMINS </dev/tty
  SECRET=$($VENV/bin/python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())")
  (umask 077; cat > $ENVF <<CONF
API_ID=$API_ID
API_HASH=$API_HASH
MANAGER_BOT_TOKEN=$BOT_TOKEN
ADMIN_IDS=$ADMINS
SECRET_KEY=$SECRET
MONGO_URI=mongodb://admin:$MONGO_PW@127.0.0.1:27017/?authSource=admin
MONGO_HOST=127.0.0.1:27017
BOT_NAME=SosmedBot
MAX_USERS=10
INSTANCES_DIR=$BASE/instances
UBOT_PYTHON=$VENV/bin/python
ISOLATE_USERS=true
EXCLUDE_PLUGINS=devtools
TZ=Asia/Jakarta
CONF
)
  echo "   tersimpan di $ENVF"
  echo "   PENTING: simpan SECRET_KEY di tempat aman; tanpa itu session pelanggan tidak bisa dibuka."
fi
chmod 600 $ENVF

echo "==> [6/6] Memasang layanan systemd"
cat > /etc/systemd/system/sosmedbot-manager.service <<UNIT
[Unit]
Description=SosmedBot Manager (bot pembuat userbot)
After=network-online.target docker.service
Wants=network-online.target

[Service]
WorkingDirectory=$APP
ExecStart=$VENV/bin/python -m manager
Restart=always
RestartSec=10
KillMode=control-group
User=root

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now sosmedbot-manager
sleep 5
systemctl --no-pager --lines=15 status sosmedbot-manager || true

cat <<DONE

✅ Selesai! Buka bot manager Anda di Telegram lalu ketik /start.
   Log manager : journalctl -u sosmedbot-manager -f
   Restart     : systemctl restart sosmedbot-manager
   Update kode : kirim /updateall ke bot (sebagai admin)
DONE
