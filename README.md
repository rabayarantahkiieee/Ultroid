<h1 align="center">📲 SosmedBot</h1>

<p align="center"><b>Userbot Telegram untuk media sosial — unduh video TikTok, Instagram, YouTube, X, Facebook, Threads, Pinterest langsung dari chat.</b></p>

<p align="center">Dibangun di atas <a href="https://github.com/TeamUltroid/Ultroid">Ultroid</a> oleh TeamUltroid · Lisensi AGPL-3.0</p>

---

## ✨ Fitur Unggulan

| Perintah | Fungsi |
|---|---|
| `.sosmed <link>` | Unduh video/foto/carousel dari TikTok, IG, YouTube, X, FB, Threads, Pinterest, Reddit, dll. Bisa juga balas pesan yang berisi link. |
| `.sosmeda <link>` | Ambil audionya saja (MP3). |
| `.sosmedinfo <link>` | Info postingan: judul, uploader, durasi, views, likes, komentar. |
| `.autososmed on/off/list` | Otomatis unduh setiap link sosmed yang muncul di chat tersebut. |
| `.gpt` `.antr` `.gemini` `.deepseek` | Tanya AI (model terbaru, set API key lewat `.setdb`). |

Ditambah 80+ plugin bawaan Ultroid (admin tools, sticker, PM permit, musik voice chat, dll.). Ketik `.help` untuk daftar lengkap.

## 🤖 Bot Pembuat Userbot (Manager)

Ingin orang lain bisa membuat SosmedBot sendiri cukup lewat `/start` di bot Telegram Anda? Lihat **[manager/README.md](manager/README.md)**. Gratis, semua fitur, tiap pelanggan terisolasi dengan aman di VPS Anda.

## 🚀 Cara Deploy

### 1. Siapkan variabel
| Variabel | Keterangan |
|---|---|
| `API_ID`, `API_HASH` | Dari [my.telegram.org](https://my.telegram.org) → API development tools |
| `SESSION` | String session akun Telegram. Buat dengan `bash sessiongen`. **Rahasiakan!** |
| `REDIS_URI` + `REDIS_PASSWORD` / `MONGO_URI` / `DATABASE_URL` | Pilih salah satu database |
| `BOT_TOKEN` | (opsional) token bot asisten dari @BotFather |
| `LOG_CHANNEL` | (opsional) ID channel log |

### 2. Jalankan di VPS / Linux
```bash
sudo apt install -y git python3-pip ffmpeg mediainfo
git clone https://github.com/rabayarantahkiieee/Ultroid.git SosmedBot && cd SosmedBot
pip3 install -U -r requirements.txt
cp .env.sample .env && nano .env
bash startup
```

### 3. Atau pakai Docker
```bash
cp .env.sample .env && nano .env
docker compose up -d --build
```

Cek di Telegram: ketik `.alive`.

## ⚙️ Pengaturan SosmedBot

| Perintah | Fungsi |
|---|---|
| `.setdb SOSMED_COOKIES /path/cookies.txt` | Cookies (format Netscape) untuk Instagram/Facebook yang butuh login. Atau taruh di `resources/cookies.txt`. |
| `.setdb SOSMED_MAX_MB 500` | Batas ukuran file (default 1900 MB). |
| `.setdb OPENAI_API_KEY ...` dst. | API key untuk perintah AI. |
| `.update` | Tarik update dari repo ini. |

## ⚠️ Catatan

- Userbot berjalan di akun Telegram pribadi. Gunakan secukupnya: spam / aktivitas massal bisa membuat akun dibatasi Telegram.
- Unduh hanya konten yang boleh Anda simpan; hormati hak cipta pembuat konten.

## 🙏 Kredit & Lisensi

SosmedBot adalah modifikasi dari [Ultroid](https://github.com/TeamUltroid/Ultroid) © 2021-2026 TeamUltroid, dirilis di bawah [GNU AGPL-3.0](LICENSE). Sesuai lisensi, kode sumber SosmedBot juga harus tetap terbuka.
