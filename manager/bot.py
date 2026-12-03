# SosmedBot Manager - antarmuka bot Telegram

import asyncio
import html
import logging
import re
import time

from telethon import Button, TelegramClient, events
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberFloodError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
)
from telethon.sessions import StringSession
from telethon.tl.types import MessageMediaContact

from . import config as cfg

LOG = logging.getLogger("manager.bot")
LOGIN_TIMEOUT = 300  # detik
STATUS_LABEL = {
    "running": "🟢 Aktif",
    "starting": "🟡 Menyalakan…",
    "restarting": "🟡 Restart…",
    "stopped": "⚪ Dimatikan",
    "crashed": "🔴 Error",
    "session_invalid": "🔴 Sesi tidak berlaku",
    "deleting": "⚪ Menghapus…",
}


def fmt_time(sec):
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, _ = divmod(sec, 60)
    return " ".join(p for p in (f"{d}h" if d else "", f"{h}j" if h else "", f"{m}m") if p)


def esc(text):
    return html.escape(str(text or ""))


class ManagerBot:
    def __init__(self, store, instances_factory):
        self.store = store
        self.bot = TelegramClient(
            str(cfg.MANAGER_DIR / "manager_bot"), cfg.API_ID, cfg.API_HASH
        )
        self.im = instances_factory(self.store, self.notify_user, self.notify_admins)
        self.login = {}  # uid -> dict state login

    # ------------------------------------------------------------ helpers
    def is_admin(self, uid):
        return uid in cfg.ADMIN_IDS

    def max_users(self):
        return int(self.store.get_setting("max_users", cfg.MAX_USERS))

    async def notify_user(self, uid, text):
        try:
            await self.bot.send_message(uid, text)
        except Exception as er:
            LOG.warning("gagal kirim ke %s: %s", uid, er)

    async def notify_admins(self, text):
        for a in cfg.ADMIN_IDS:
            await self.notify_user(a, text)

    def main_menu(self, uid):
        rows = [
            [Button.inline("✨ Mulai Buat Userbot", b"create")],
            [Button.inline("❓ Status Akun", b"status")],
            [Button.inline("📖 Bantuan", b"help")],
        ]
        if self.is_admin(uid):
            rows.append([Button.inline("🛠 Panel Admin", b"admin")])
        return rows

    def welcome(self, name):
        return (
            f"✨ <b>Selamat datang, {esc(name)}!</b>\n\n"
            f"🤖 <i>Saya adalah <b>{esc(cfg.BOT_NAME)}</b>, asisten yang akan membantu "
            "Anda membuat userbot dengan mudah dan cepat.</i>\n\n"
            "📥 Userbot Anda bisa mengunduh video TikTok, Instagram, YouTube, X, Facebook, "
            "dan punya 80+ fitur lain. <b>Gratis.</b>"
        )

    async def drop_login(self, uid):
        st = self.login.pop(uid, None)
        if st and st.get("client"):
            try:
                await st["client"].disconnect()
            except Exception:
                pass

    # ------------------------------------------------------------ setup
    async def start(self):
        await self.bot.start(bot_token=cfg.MANAGER_BOT_TOKEN)
        self.bot.parse_mode = "html"
        b = self.bot
        b.add_event_handler(self.on_start, events.NewMessage(pattern=r"^/start", func=lambda e: e.is_private))
        b.add_event_handler(self.on_cancel, events.NewMessage(pattern=r"^/batal", func=lambda e: e.is_private))
        b.add_event_handler(self.on_callback, events.CallbackQuery())
        b.add_event_handler(self.on_admin_cmd, events.NewMessage(
            pattern=r"^/(stats|users|ubot|startubot|stopubot|restartubot|delubot|logs|broadcast|updateall|setmax|ban|unban)\b",
            func=lambda e: e.is_private and self.is_admin(e.sender_id)))
        b.add_event_handler(self.on_text, events.NewMessage(
            func=lambda e: e.is_private and not (e.raw_text or "").startswith("/")))
        asyncio.create_task(self._expire_logins())
        me = await b.get_me()
        LOG.info("Manager bot @%s siap", me.username)
        await self.im.restore()
        await self.notify_admins(f"✅ <b>{esc(cfg.BOT_NAME)} Manager</b> menyala.")

    async def _expire_logins(self):
        while True:
            await asyncio.sleep(30)
            now = time.time()
            for uid, st in list(self.login.items()):
                if now - st["ts"] > LOGIN_TIMEOUT:
                    await self.drop_login(uid)
                    await self.notify_user(uid, "⌛ Waktu login habis. Ulangi dari menu /start.")

    # ------------------------------------------------------------ /start
    async def on_start(self, event):
        uid = event.sender_id
        sender = await event.get_sender()
        name = getattr(sender, "first_name", None) or "kamu"
        self.store.seen(uid, name)
        if self.store.is_banned(uid):
            return await event.reply("🚫 Anda diblokir dari layanan ini.")
        await self.drop_login(uid)
        await event.reply(self.welcome(name), buttons=self.main_menu(uid), parse_mode="html")

    async def on_cancel(self, event):
        await self.drop_login(event.sender_id)
        await event.reply("❎ Dibatalkan.", buttons=Button.clear())
        await event.respond("Menu:", buttons=self.main_menu(event.sender_id))

    # ------------------------------------------------------------ tombol
    async def on_callback(self, event):
        uid = event.sender_id
        data = event.data.decode()
        if self.store.is_banned(uid):
            return await event.answer("Anda diblokir.", alert=True)
        try:
            if data == "menu":
                sender = await event.get_sender()
                await event.edit(self.welcome(sender.first_name), buttons=self.main_menu(uid), parse_mode="html")
            elif data == "create":
                await self.cb_create(event)
            elif data == "status":
                await self.cb_status(event, uid)
            elif data == "help":
                await self.cb_help(event)
            elif data in ("u_restart", "u_stop", "u_start", "u_delete", "u_delete_yes"):
                await self.cb_user_action(event, uid, data)
            elif (data == "admin" or data.startswith("a_")) and self.is_admin(uid):
                await self.cb_admin(event, data)
            else:
                await event.answer()
        except Exception as er:
            LOG.exception(er)
            await event.answer(f"Error: {er}"[:190], alert=True)

    async def cb_help(self, event):
        await event.edit(
            "📖 <b>Cara Pakai</b>\n\n"
            "1. Tekan <b>✨ Mulai Buat Userbot</b>.\n"
            "2. Kirim nomor HP akun Telegram Anda.\n"
            "3. Masukkan kode OTP dari Telegram <b>dengan spasi</b>, contoh <code>1 2 3 4 5</code>.\n"
            "4. Jika akun memakai verifikasi 2 langkah, kirim password-nya.\n"
            "5. Selesai! Tunggu ±1 menit, lalu ketik <code>.alive</code> di chat mana saja.\n\n"
            "<b>Perintah favorit:</b>\n"
            "• <code>.sosmed &lt;link&gt;</code> unduh video sosmed\n"
            "• <code>.sosmeda &lt;link&gt;</code> ambil audio MP3\n"
            "• <code>.autososmed on</code> auto-unduh link di grup\n"
            "• <code>.help</code> semua fitur\n\n"
            "🔒 <b>Keamanan:</b> hanya akun Anda sendiri yang bisa dibuatkan userbot. "
            "Jangan pernah kirim kode OTP ke orang lain. Anda bisa menghapus userbot kapan saja; "
            "sesi login ikut dihapus.",
            buttons=[[Button.inline("« Kembali", b"menu")]],
            parse_mode="html",
        )

    # ------------------------------------------------------------ status
    def status_text(self, doc, uid):
        st = doc.get("status", "?")
        lines = [
            "❓ <b>Status Akun</b>\n",
            f"👤 Akun: <b>{esc(doc.get('name'))}</b>",
            f"📱 Nomor: <code>{esc(doc.get('phone', '-'))}</code>",
            f"⚙️ Status: {STATUS_LABEL.get(st, st)}",
            f"📅 Dibuat: {time.strftime('%d-%m-%Y', time.localtime(doc.get('created', 0)))}",
        ]
        if self.im.is_running(uid):
            lines.append(f"⏱ Uptime: {fmt_time(self.im.uptime(uid))}")
        lines.append("\n♾ Paket: <b>Gratis • semua fitur</b>")
        return "\n".join(lines)

    def status_buttons(self, uid):
        running = self.im.is_running(uid)
        row = [Button.inline("🔄 Restart", b"u_restart")]
        row.append(Button.inline("⏹ Matikan", b"u_stop") if running else Button.inline("▶️ Nyalakan", b"u_start"))
        return [row, [Button.inline("🗑 Hapus Userbot", b"u_delete")], [Button.inline("« Kembali", b"menu")]]

    async def cb_status(self, event, uid):
        doc = self.store.get(uid)
        if not doc:
            return await event.edit(
                "❓ <b>Status Akun</b>\n\nAnda belum punya userbot.",
                buttons=[[Button.inline("✨ Mulai Buat Userbot", b"create")], [Button.inline("« Kembali", b"menu")]],
                parse_mode="html",
            )
        await event.edit(self.status_text(doc, uid), buttons=self.status_buttons(uid), parse_mode="html")

    async def cb_user_action(self, event, uid, data):
        if not self.store.get(uid):
            return await event.answer("Anda belum punya userbot.", alert=True)
        if data == "u_delete":
            return await event.edit(
                "🗑 <b>Hapus userbot?</b>\n\nUserbot akan dimatikan, semua datanya dihapus, "
                "dan sesi login 'SosmedBot' di akun Anda dikeluarkan. Tidak bisa dibatalkan.",
                buttons=[[Button.inline("✅ Ya, hapus", b"u_delete_yes"), Button.inline("❌ Batal", b"status")]],
                parse_mode="html",
            )
        if data == "u_delete_yes":
            await event.edit("⏳ Menghapus userbot…")
            await self.delete_ubot(uid)
            return await event.edit(
                "✅ Userbot dihapus dan sesi login sudah dikeluarkan.",
                buttons=[[Button.inline("« Menu", b"menu")]],
            )
        await event.answer("⏳ Sebentar…")
        if data == "u_restart":
            await self.im.restart(uid)
        elif data == "u_stop":
            await self.im.stop(uid)
        elif data == "u_start":
            await self.im.start(uid)
        await asyncio.sleep(1)
        await self.cb_status(event, uid)

    async def delete_ubot(self, uid):
        session = None
        try:
            session = self.store.session_of(uid)
        except Exception:
            pass
        await self.im.delete(uid)
        if session:  # keluarkan sesi dari akun Telegram pelanggan
            try:
                c = TelegramClient(StringSession(session), cfg.API_ID, cfg.API_HASH)
                await c.connect()
                if await c.is_user_authorized():
                    await c.log_out()
                await c.disconnect()
            except Exception as er:
                LOG.warning("log_out %s gagal: %s", uid, er)

    # ------------------------------------------------------------ buat ubot
    async def cb_create(self, event):
        uid = event.sender_id
        if self.store.get(uid):
            await event.answer("Anda sudah punya userbot.", alert=True)
            return await self.cb_status(event, uid)
        if self.store.count() >= self.max_users():
            return await event.answer(
                "😔 Slot userbot sedang penuh. Coba lagi nanti ya.", alert=True
            )
        await self.drop_login(uid)
        self.login[uid] = {"step": "phone", "ts": time.time(), "tries": 0}
        await event.delete()
        await event.respond(
            "📱 <b>Langkah 1/3 — Nomor HP</b>\n\n"
            "Tekan tombol <b>📱 Kirim Nomor Saya</b> di bawah, atau ketik nomor akun Telegram "
            "Anda dengan kode negara, contoh <code>+6281234567890</code>.\n\n"
            "Ketik /batal untuk membatalkan.",
            buttons=[[Button.request_phone("📱 Kirim Nomor Saya", resize=True, single_use=True)]],
            parse_mode="html",
        )

    async def on_text(self, event):
        uid = event.sender_id
        st = self.login.get(uid)
        if not st:
            return
        st["ts"] = time.time()
        try:
            if st["step"] == "phone":
                await self.step_phone(event, uid, st)
            elif st["step"] == "code":
                await self.step_code(event, uid, st)
            elif st["step"] == "password":
                await self.step_password(event, uid, st)
        except FloodWaitError as er:
            await self.drop_login(uid)
            await event.reply(f"⏳ Telegram meminta menunggu {fmt_time(er.seconds) or str(er.seconds) + ' detik'}. Coba lagi nanti.")
        except Exception as er:
            LOG.exception(er)
            await self.drop_login(uid)
            await event.reply(f"❌ Terjadi kesalahan: <code>{esc(er)}</code>\nUlangi dari /start.", parse_mode="html")

    async def step_phone(self, event, uid, st):
        media = event.message.media
        if isinstance(media, MessageMediaContact):
            if media.user_id and media.user_id != uid:
                return await event.reply("⚠️ Kirim nomor <b>akun Anda sendiri</b>.", parse_mode="html")
            phone = media.phone_number
        else:
            phone = event.raw_text or ""
        phone = "+" + re.sub(r"\D", "", phone)
        if phone.startswith("+0"):
            phone = "+62" + phone[2:]
        if not 9 <= len(phone) <= 16:
            return await event.reply("⚠️ Nomor tidak valid. Contoh: <code>+6281234567890</code>", parse_mode="html")
        client = TelegramClient(
            StringSession(), cfg.API_ID, cfg.API_HASH,
            device_model=cfg.BOT_NAME, system_version="Userbot", app_version="1.0",
        )
        await client.connect()
        try:
            sent = await client.send_code_request(phone)
        except (PhoneNumberInvalidError, PhoneNumberBannedError, PhoneNumberFloodError) as er:
            await client.disconnect()
            self.login.pop(uid, None)
            msg = {
                PhoneNumberInvalidError: "Nomor tidak terdaftar di Telegram.",
                PhoneNumberBannedError: "Nomor ini diblokir oleh Telegram.",
                PhoneNumberFloodError: "Terlalu banyak percobaan. Coba lagi beberapa jam lagi.",
            }[type(er)]
            return await event.reply(f"❌ {msg}", buttons=Button.clear())
        st.update(step="code", client=client, phone=phone, hash=sent.phone_code_hash)
        await event.reply(
            "🔑 <b>Langkah 2/3 — Kode OTP</b>\n\n"
            "Telegram sudah mengirim kode ke aplikasi Telegram Anda (chat dari <b>Telegram</b>).\n\n"
            "Ketik kodenya <b>dengan spasi</b> di antara angka, contoh: <code>1 2 3 4 5</code>\n"
            "<i>(Tanpa spasi, Telegram akan membatalkan kodenya.)</i>",
            buttons=Button.clear(),
            parse_mode="html",
        )

    async def step_code(self, event, uid, st):
        code = re.sub(r"\D", "", event.raw_text or "")
        if not 5 <= len(code) <= 6:
            return await event.reply("⚠️ Kirim kode 5 digit dengan spasi, contoh <code>1 2 3 4 5</code>", parse_mode="html")
        client = st["client"]
        try:
            await client.sign_in(st["phone"], code, phone_code_hash=st["hash"])
        except PhoneCodeInvalidError:
            st["tries"] += 1
            if st["tries"] >= 3:
                await self.drop_login(uid)
                return await event.reply("❌ Kode salah 3 kali. Ulangi dari /start.")
            return await event.reply(f"❌ Kode salah. Sisa percobaan: {3 - st['tries']}")
        except PhoneCodeExpiredError:
            await self.drop_login(uid)
            return await event.reply("⌛ Kode kedaluwarsa. Ulangi dari /start dan pastikan kode diketik dengan spasi.")
        except SessionPasswordNeededError:
            st["step"] = "password"
            st["tries"] = 0
            return await event.reply(
                "🔐 <b>Langkah 3/3 — Verifikasi 2 Langkah</b>\n\n"
                "Akun Anda memakai password verifikasi 2 langkah. Kirim password-nya.\n"
                "<i>Pesan password akan langsung dihapus.</i>",
                parse_mode="html",
            )
        await self.finish(event, uid, st)

    async def step_password(self, event, uid, st):
        pw = event.raw_text or ""
        try:
            await event.delete()
        except Exception:
            pass
        try:
            await st["client"].sign_in(password=pw)
        except PasswordHashInvalidError:
            st["tries"] += 1
            if st["tries"] >= 3:
                await self.drop_login(uid)
                return await event.respond("❌ Password salah 3 kali. Ulangi dari /start.")
            return await event.respond(f"❌ Password salah. Sisa percobaan: {3 - st['tries']}")
        await self.finish(event, uid, st)

    async def finish(self, event, uid, st):
        client = st["client"]
        me = await client.get_me()
        if me.id != uid:
            # Mencegah membuat ubot di akun orang lain (modus minta OTP)
            try:
                await client.log_out()
            except Exception:
                pass
            self.login.pop(uid, None)
            await self.notify_admins(f"⚠️ <code>{uid}</code> mencoba login akun lain (<code>{me.id}</code>). Diblokir.")
            return await event.respond(
                "🚫 Akun yang login berbeda dengan akun Telegram yang Anda pakai sekarang. "
                "Userbot hanya bisa dibuat untuk <b>akun Anda sendiri</b>. Sesi sudah dikeluarkan.",
                parse_mode="html",
            )
        session = client.session.save()
        await client.disconnect()
        self.login.pop(uid, None)
        name = " ".join(filter(None, [me.first_name, me.last_name])) or str(uid)
        self.store.save_ubot(uid, name, st["phone"], session)
        msg = await event.respond("⏳ Login berhasil! Menyiapkan userbot Anda…")
        try:
            await self.im.start(uid)
        except Exception as er:
            LOG.exception(er)
            self.store.update(uid, status="crashed")
            await self.notify_admins(f"❌ Gagal menyalakan ubot <code>{uid}</code>: <code>{esc(er)}</code>")
            return await msg.edit("❌ Userbot gagal dinyalakan. Admin sudah diberi tahu.")
        await msg.edit(
            "🎉 <b>Userbot Anda sudah aktif!</b>\n\n"
            "Tunggu ±1–2 menit (pertama kali, userbot membuat bot asisten & grup log otomatis), "
            "lalu ketik <code>.alive</code> di chat mana saja.\n\n"
            "Coba: <code>.sosmed https://vt.tiktok.com/…</code>",
            buttons=[[Button.inline("❓ Status Akun", b"status")]],
            parse_mode="html",
        )
        await self.notify_admins(f"🆕 Ubot baru: <b>{esc(name)}</b> (<code>{uid}</code>)")

    # ------------------------------------------------------------ admin
    def admin_summary(self):
        docs = self.store.all()
        running = sum(1 for d in docs if self.im.is_running(d["_id"]))
        ram = sum(self.im.memory_mb(d["_id"]) for d in docs)
        try:
            import psutil

            vm = psutil.virtual_memory()
            server = f"{vm.used / 2**30:.1f}/{vm.total / 2**30:.1f} GB ({vm.percent:.0f}%)"
        except Exception:
            server = "-"
        return (
            "🛠 <b>Panel Admin</b>\n\n"
            f"👥 Pengguna bot: {len(self.store.visitor_ids())}\n"
            f"🤖 Ubot: {len(docs)}/{self.max_users()} (aktif {running})\n"
            f"💾 RAM ubot: {ram:.0f} MB\n"
            f"🖥 RAM server: {server}\n\n"
            "<b>Perintah:</b>\n"
            "/users — daftar ubot\n"
            "/ubot &lt;id&gt; — detail ubot\n"
            "/startubot /stopubot /restartubot /delubot &lt;id&gt;\n"
            "/logs &lt;id&gt; — log terakhir\n"
            "/broadcast &lt;teks&gt; — kirim ke semua pengguna bot\n"
            "/updateall — update kode semua ubot\n"
            "/setmax &lt;n&gt; — batas jumlah ubot\n"
            "/ban /unban &lt;id&gt;"
        )

    async def cb_admin(self, event, data):
        await event.edit(
            self.admin_summary(),
            buttons=[[Button.inline("🔄 Refresh", b"a_refresh")], [Button.inline("« Kembali", b"menu")]],
            parse_mode="html",
        )

    async def on_admin_cmd(self, event):
        parts = (event.raw_text or "").split(maxsplit=1)
        cmd = parts[0][1:].split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""
        uid = int(arg) if arg.lstrip("-").isdigit() else None
        need_id = {"ubot", "startubot", "stopubot", "restartubot", "delubot", "logs", "ban", "unban"}
        if cmd in need_id and uid is None:
            return await event.reply(f"Pakai: /{cmd} &lt;user_id&gt;", parse_mode="html")
        try:
            if cmd == "stats":
                await event.reply(self.admin_summary(), parse_mode="html")
            elif cmd == "users":
                docs = self.store.all()
                if not docs:
                    return await event.reply("Belum ada ubot.")
                lines = [f"🤖 <b>Daftar Ubot ({len(docs)})</b>\n"]
                for d in docs:
                    st = "running" if self.im.is_running(d["_id"]) else d.get("status")
                    lines.append(f"{STATUS_LABEL.get(st, st)[:2]} <code>{d['_id']}</code> {esc(d.get('name'))} "
                                 f"• {self.im.memory_mb(d['_id']):.0f}MB")
                await event.reply("\n".join(lines)[:4000], parse_mode="html")
            elif cmd == "ubot":
                d = self.store.get(uid)
                if not d:
                    return await event.reply("Tidak ditemukan.")
                await event.reply(self.status_text(d, uid) + f"\n🆔 <code>{uid}</code>\n💾 {self.im.memory_mb(uid):.0f} MB",
                                  parse_mode="html")
            elif cmd in ("startubot", "stopubot", "restartubot"):
                if not self.store.get(uid):
                    return await event.reply("Tidak ditemukan.")
                fn = {"startubot": self.im.start, "stopubot": self.im.stop, "restartubot": self.im.restart}[cmd]
                await fn(uid)
                await event.reply(f"✅ {cmd} {uid}")
            elif cmd == "delubot":
                if not self.store.get(uid):
                    return await event.reply("Tidak ditemukan.")
                await self.delete_ubot(uid)
                await self.notify_user(uid, "ℹ️ Userbot Anda telah dihapus oleh admin.")
                await event.reply(f"🗑 Ubot {uid} dihapus.")
            elif cmd == "logs":
                tail = self.im.tail(uid, 50) or "(kosong)"
                await event.reply(f"<pre>{esc(tail[-3800:])}</pre>", parse_mode="html")
            elif cmd == "ban":
                self.store.set_ban(uid, True)
                if self.store.get(uid):
                    await self.delete_ubot(uid)
                await event.reply(f"🚫 {uid} diblokir (ubot-nya dihapus bila ada).")
            elif cmd == "unban":
                self.store.set_ban(uid, False)
                await event.reply(f"✅ {uid} dibuka blokirnya.")
            elif cmd == "setmax":
                if not arg.isdigit():
                    return await event.reply("Pakai: /setmax 20")
                self.store.set_setting("max_users", int(arg))
                await event.reply(f"✅ Batas ubot: {arg}")
            elif cmd == "broadcast":
                reply = await event.get_reply_message()
                if not arg and not reply:
                    return await event.reply("Pakai: /broadcast teks, atau balas sebuah pesan dengan /broadcast")
                msg = await event.reply("📣 Mengirim…")
                ok = fail = 0
                for v in self.store.visitor_ids():
                    try:
                        if reply:
                            await self.bot.send_message(v, reply)
                        else:
                            await self.bot.send_message(v, arg)
                        ok += 1
                    except FloodWaitError as er:
                        await asyncio.sleep(er.seconds + 1)
                    except Exception:
                        fail += 1
                    await asyncio.sleep(0.05)
                await msg.edit(f"📣 Broadcast selesai. Terkirim {ok}, gagal {fail}.")
            elif cmd == "updateall":
                msg = await event.reply("⏳ Update semua ubot… (bisa beberapa menit)")
                report = await self.im.update_all()
                await msg.edit(f"✅ Update selesai\n<pre>{esc(report)}</pre>", parse_mode="html")
        except Exception as er:
            LOG.exception(er)
            await event.reply(f"❌ <code>{esc(er)}</code>", parse_mode="html")
