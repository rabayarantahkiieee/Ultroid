# SosmedBot Manager - bot pembuat userbot
# Bagian dari SosmedBot (base Ultroid, AGPL-3.0)

"""Konfigurasi manager. Dibaca dari manager/.env lalu environment."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

MANAGER_DIR = Path(__file__).resolve().parent
load_dotenv(MANAGER_DIR / ".env")


def _req(key):
    val = os.environ.get(key, "").strip()
    if not val:
        sys.exit(f"[manager] Variabel {key} wajib diisi di manager/.env")
    return val


def _ids(val):
    out = set()
    for part in (val or "").replace(",", " ").split():
        if part.lstrip("-").isdigit():
            out.add(int(part))
    return out


API_ID = int(_req("API_ID"))
API_HASH = _req("API_HASH")
MANAGER_BOT_TOKEN = _req("MANAGER_BOT_TOKEN")
ADMIN_IDS = _ids(os.environ.get("ADMIN_IDS"))
# Kunci enkripsi session (Fernet). Dibuat otomatis oleh setup_vps.sh.
SECRET_KEY = _req("SECRET_KEY")
# URI admin MongoDB (punya hak membuat user & database)
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
# Host Mongo yang dipakai ubot pelanggan (tanpa kredensial)
MONGO_HOST = os.environ.get("MONGO_HOST", "127.0.0.1:27017")

BOT_NAME = os.environ.get("BOT_NAME", "SosmedBot")
MAX_USERS = int(os.environ.get("MAX_USERS", "10"))

# Lokasi kode SosmedBot sumber (repo ini) & folder ubot pelanggan.
REPO_DIR = Path(os.environ.get("REPO_DIR", MANAGER_DIR.parent)).resolve()
INSTANCES_DIR = Path(
    os.environ.get("INSTANCES_DIR", "/srv/sosmedbot/instances")
).resolve()
# Python yang dipakai ubot pelanggan (harus bisa dibaca user lain, mis. venv di /srv).
PYTHON = os.environ.get("UBOT_PYTHON", sys.executable)
# Jalankan tiap ubot sebagai user Linux terpisah (wajib di produksi).
ISOLATE_USERS = os.environ.get("ISOLATE_USERS", "true").lower() in ("1", "true", "yes")
# Plugin bawaan yang dimatikan untuk pelanggan (dipisah spasi).
EXCLUDE_PLUGINS = os.environ.get("EXCLUDE_PLUGINS", "devtools")
TIMEZONE = os.environ.get("TZ", "Asia/Jakarta")

if INSTANCES_DIR == REPO_DIR or REPO_DIR in INSTANCES_DIR.parents:
    sys.exit("[manager] INSTANCES_DIR tidak boleh berada di dalam folder repo.")
