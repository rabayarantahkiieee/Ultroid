# SosmedBot Manager - jalankan dengan: python3 -m manager

import asyncio
import logging
import os
import sys

from . import config as cfg
from .bot import ManagerBot
from .db import Store
from .instances import InstanceManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("telethon").setLevel(logging.WARNING)
LOG = logging.getLogger("manager")


async def main():
    if cfg.ISOLATE_USERS and os.geteuid() != 0:
        sys.exit("[manager] Harus dijalankan sebagai root (untuk membuat user Linux per ubot).")
    if not cfg.ADMIN_IDS:
        LOG.warning("ADMIN_IDS kosong: tidak ada yang bisa membuka panel admin.")
    store = Store(cfg.MONGO_URI, cfg.SECRET_KEY)
    mb = ManagerBot(store, InstanceManager)
    await mb.start()
    try:
        await mb.bot.run_until_disconnected()
    finally:
        for uid in list(mb.im.live):
            await mb.im.stop(uid, status="running")  # dinyalakan lagi saat manager start


if __name__ == "__main__":
    asyncio.run(main())
