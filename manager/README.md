# 🤖 SosmedBot Manager — Bot Pembuat Userbot

Bot Telegram yang memungkinkan siapa saja membuat **SosmedBot (userbot)** sendiri hanya dengan `/start` → nomor HP → kode OTP. Semua ubot pelanggan berjalan di VPS Anda. **Gratis, tanpa paket, semua fitur aktif.**

## Fitur

**Untuk pelanggan**
- ✨ **Mulai Buat Userbot**: login lewat nomor HP + OTP (+ password 2FA bila ada), lalu ubot langsung jalan
- ❓ **Status Akun**: status, uptime, tombol 🔄 Restart / ⏹ Matikan / ▶️ Nyalakan / 🗑 Hapus
- 📖 **Bantuan**: cara pakai & perintah favorit
- Notifikasi otomatis kalau ubot mati atau sesi login tidak berlaku lagi

**Untuk admin** (ID di `ADMIN_IDS`): 🛠 Panel Admin + perintah

| Perintah | Fungsi |
|---|---|
| `/stats` | Jumlah pengguna, ubot aktif, pemakaian RAM |
| `/users` | Daftar semua ubot |
| `/ubot <id>` | Detail satu ubot |
| `/startubot` `/stopubot` `/restartubot` `/delubot <id>` | Kelola ubot pelanggan |
| `/logs <id>` | 50 baris log terakhir ubot |
| `/broadcast <teks>` | Kirim pesan ke semua pengguna bot (atau balas pesan dengan `/broadcast`) |
| `/updateall` | Tarik update dari GitHub lalu restart semua ubot |
| `/setmax <n>` | Batas jumlah ubot (default 10) |
| `/ban` `/unban <id>` | Blokir pengguna (ubot-nya ikut dihapus) |

## Keamanan (penting!)

Pemilik userbot Ultroid bisa menjalankan perintah server (`.bash`, `.eval`) dan mengunggah file server (`.ul`). Karena itu manager ini **mengisolasi tiap pelanggan**:

- Tiap ubot jalan sebagai **user Linux sendiri** (`sb<id>`), dengan folder `700`, jadi tidak bisa membaca folder pelanggan lain, folder manager, atau `.env` Anda.
- Tiap ubot punya **database Mongo sendiri** dengan username & password sendiri.
- Token bot manager & kunci enkripsi **tidak pernah** diteruskan ke proses ubot.
- Session pelanggan disimpan **terenkripsi** (Fernet). Tanpa `SECRET_KEY` session tidak bisa dibuka, jadi **backup `SECRET_KEY`**.
- Ubot hanya bisa dibuat untuk **akun yang sedang chat dengan bot**. Kalau orang memakai OTP milik akun lain (modus penipuan "minta kode"), login ditolak dan sesinya langsung dikeluarkan.
- Saat pelanggan menghapus ubot, sesi login di akun Telegram mereka ikut di-logout.
- Plugin `devtools` (`.bash`/`.eval`) dimatikan secara default. Ini hanya lapisan tambahan; pengaman utamanya tetap isolasi user Linux di atas.

Tetap pantau `/stats`: pelanggan bisa saja memakai CPU/RAM berlebihan. Gunakan `/stopubot` atau `/ban` untuk penyalahguna.

## Kebutuhan server

- VPS Ubuntu 22.04/24.04 atau Debian 12, akses **root**
- RAM: sekitar **150–250 MB per ubot** + ±500 MB untuk sistem & MongoDB (VPS 4 GB muat sekitar 12–15 ubot)

## Pemasangan (sekali jalan)

1. Siapkan:
   - `API_ID` & `API_HASH` dari [my.telegram.org](https://my.telegram.org)
   - Bot baru dari **@BotFather** (ini bot manager-nya), lalu salin tokennya
   - ID Telegram Anda (cek di **@userinfobot**)
2. Login ke VPS:
   ```bash
   ssh root@IP_VPS_ANDA
   ```
3. Jalankan pemasang:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/rabayarantahkiieee/Ultroid/main/manager/setup_vps.sh -o setup.sh
   bash setup.sh
   ```
   Skrip memasang Python, ffmpeg, Docker + MongoDB (hanya bisa diakses dari localhost), lalu menanyakan 4 data di langkah 1, dan menyalakan layanan `sosmedbot-manager` otomatis (ikut menyala lagi setelah VPS reboot).
4. Buka bot manager di Telegram dan ketik `/start`. Selesai!

> Kalau repo Anda **private**, `curl` dari raw.githubusercontent tidak bisa. Clone manual dulu dengan token GitHub ke `/srv/sosmedbot/app`, lalu jalankan `bash /srv/sosmedbot/app/manager/setup_vps.sh`.

## Perintah server yang berguna

```bash
journalctl -u sosmedbot-manager -f        # lihat log manager
systemctl restart sosmedbot-manager       # restart manager (semua ubot ikut restart)
nano /srv/sosmedbot/app/manager/.env      # ubah konfigurasi
ls /srv/sosmedbot/instances               # folder ubot pelanggan
```

## Struktur

```
manager/
├── __main__.py    # titik masuk: python -m manager
├── bot.py         # antarmuka bot Telegram (menu, login OTP, admin)
├── instances.py   # menjalankan, mengawasi, update, hapus ubot
├── db.py          # MongoDB + enkripsi session
├── config.py      # konfigurasi dari manager/.env
├── setup_vps.sh   # pemasang otomatis
└── .env.sample
```
