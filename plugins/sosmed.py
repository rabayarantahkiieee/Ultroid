# SosmedBot - Telegram Userbot (base Ultroid)
# Copyright (C) 2021-2026 TeamUltroid
#
# This file is a part of < https://github.com/TeamUltroid/Ultroid/ >
# PLease read the GNU Affero General Public License in
# <https://www.github.com/TeamUltroid/Ultroid/blob/main/LICENSE/>.

"""
✘ Downloader Media Sosial (SosmedBot)

• `{i}sosmed <link>` atau balas pesan berisi link
    Unduh video / foto dari TikTok, Instagram, YouTube,
    X (Twitter), Facebook, Threads, Pinterest, Reddit, dll.

• `{i}sosmeda <link>`
    Unduh audionya saja (MP3).

• `{i}sosmedinfo <link>`
    Lihat info postingan (judul, uploader, durasi, views, likes).

• `{i}autososmed on | off`
    Otomatis unduh setiap link sosmed yang dikirim di chat ini.
• `{i}autososmed list`
    Lihat chat yang auto-download-nya aktif.

Catatan:
 - Instagram / Facebook kadang butuh login. Taruh file
   cookies (format Netscape) di `resources/cookies.txt`
   atau `.setdb SOSMED_COOKIES /path/ke/cookies.txt`.
 - Batas ukuran default 1900 MB, ubah dengan
   `.setdb SOSMED_MAX_MB 500`.
"""

import asyncio
import glob
import os
import re
import shutil
import time

from telethon import events

from . import LOGS, humanbytes, set_attributes, time_formatter, udB, ultroid_bot, ultroid_cmd

try:
    from yt_dlp import YoutubeDL
except ImportError:  # pragma: no cover
    YoutubeDL = None

PLATFORMS = {
    "TikTok": r"(?:www\.|vm\.|vt\.|m\.)?tiktok\.com",
    "Instagram": r"(?:www\.)?instagram\.com|instagr\.am",
    "YouTube": r"(?:www\.|m\.|music\.)?youtube\.com|youtu\.be",
    "X / Twitter": r"(?:www\.|mobile\.)?(?:twitter|x)\.com",
    "Facebook": r"(?:www\.|m\.|web\.)?facebook\.com|fb\.watch",
    "Threads": r"(?:www\.)?threads\.(?:net|com)",
    "Pinterest": r"(?:\w+\.)?pinterest\.\w+|pin\.it",
    "Reddit": r"(?:www\.|old\.)?reddit\.com|redd\.it",
    "Snack Video": r"(?:www\.)?snackvideo\.com",
    "Likee": r"(?:www\.)?likee\.video",
    "SoundCloud": r"(?:www\.|m\.)?soundcloud\.com",
}
_URL_RE = re.compile(
    r"https?://(?:" + "|".join(f"(?:{p})" for p in PLATFORMS.values()) + r")/\S+",
    re.IGNORECASE,
)
DL_DIR = "resources/downloads/sosmed"
AUTO_KEY = "AUTO_SOSMED"


def find_link(text):
    if not text:
        return None
    m = _URL_RE.search(text)
    return m.group(0).rstrip(").,>]") if m else None


def platform_of(url):
    for name, pat in PLATFORMS.items():
        if re.search(r"https?://(?:" + pat + r")/", url, re.IGNORECASE):
            return name
    return "Sosmed"


def _cookies():
    path = udB.get_key("SOSMED_COOKIES") or "resources/cookies.txt"
    return path if os.path.isfile(path) else None


def _opts(outdir, audio=False):
    max_mb = int(udB.get_key("SOSMED_MAX_MB") or 1900)
    opts = {
        "outtmpl": f"{outdir}/%(id)s_%(autonumber)s.%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": False,
        "playlistend": 10,  # carousel/album maksimal 10 item
        "max_filesize": max_mb * 1024 * 1024,
        "geo_bypass": True,
        "http_headers": {"User-Agent": "Mozilla/5.0 (Linux; Android 13) SosmedBot"},
    }
    if audio:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    else:
        opts["format"] = (
            "bv*[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]/bv*+ba/b"
        )
        opts["merge_output_format"] = "mp4"
    if c := _cookies():
        opts["cookiefile"] = c
    return opts


def _download(url, outdir, audio=False):
    with YoutubeDL(_opts(outdir, audio)) as ydl:
        info = ydl.extract_info(url, download=True)
    return info


def _info(url):
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    if c := _cookies():
        opts["cookiefile"] = c
    with YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


def _num(n):
    if n is None:
        return "-"
    for unit in ("", "rb", "jt", "M"):
        if abs(n) < 1000:
            return f"{n:.0f}{unit}" if unit == "" else f"{n:.1f}{unit}"
        n /= 1000
    return f"{n:.1f}T"


def _caption(info, url):
    if info.get("_type") == "playlist" and info.get("entries"):
        first = next((e for e in info["entries"] if e), {})
        info = {**first, **{k: v for k, v in info.items() if v and k != "entries"}}
    title = (info.get("title") or info.get("description") or "").strip()
    if len(title) > 300:
        title = title[:300] + "…"
    up = info.get("uploader") or info.get("channel") or info.get("uploader_id") or "-"
    lines = [f"📥 **{platform_of(url)}**"]
    if title:
        lines.append(f"📝 {title}")
    lines.append(f"👤 {up}")
    if info.get("duration"):
        lines.append(f"⏱ {time_formatter(int(info['duration']) * 1000)}")
    stats = []
    if info.get("view_count") is not None:
        stats.append(f"👁 {_num(info['view_count'])}")
    if info.get("like_count") is not None:
        stats.append(f"❤️ {_num(info['like_count'])}")
    if info.get("comment_count") is not None:
        stats.append(f"💬 {_num(info['comment_count'])}")
    if stats:
        lines.append("  ".join(stats))
    lines.append(f"🔗 [Sumber]({url})")
    lines.append("\n__via SosmedBot__")
    return "\n".join(lines)


async def _send(event, msg, url, audio=False, reply_to=None):
    if YoutubeDL is None:
        return await msg.edit("`yt-dlp belum terpasang. Jalankan: pip3 install -U yt-dlp`")
    outdir = f"{DL_DIR}/{int(time.time() * 1000)}"
    os.makedirs(outdir, exist_ok=True)
    start = time.time()
    try:
        info = await asyncio.to_thread(_download, url, outdir, audio)
        files = sorted(
            f
            for f in glob.glob(f"{outdir}/*")
            if not f.endswith((".part", ".ytdl", ".json", ".jpg.webp"))
        )
        if not files:
            return await msg.edit(
                "`Gagal: tidak ada file yang bisa diunduh. "
                "Postingan mungkin privat, terlalu besar, atau butuh cookies.`"
            )
        caption = _caption(info or {}, url)
        await msg.edit(f"`Mengunggah {len(files)} file...`")
        reply_to = reply_to or event.reply_to_msg_id or event.id
        if len(files) == 1:
            f = files[0]
            attributes = None
            try:
                attributes = await set_attributes(f)
            except Exception as er:
                LOGS.warning(f"SosmedBot: gagal baca metadata {f}: {er}")
            up, _ = await event.client.fast_uploader(
                f, show_progress=True, event=msg, to_delete=False, use_cache=False
            )
            await event.client.send_file(
                event.chat_id,
                up,
                caption=caption,
                supports_streaming=True,
                reply_to=reply_to,
                attributes=attributes,
            )
        else:
            # carousel / album: kirim per 10 file
            for i in range(0, len(files), 10):
                await event.client.send_file(
                    event.chat_id,
                    files[i : i + 10],
                    caption=[caption] + [""] * (len(files[i : i + 10]) - 1)
                    if i == 0
                    else None,
                    reply_to=reply_to,
                    supports_streaming=True,
                )
        size = sum(os.path.getsize(f) for f in files)
        LOGS.info(
            f"SosmedBot: {url} -> {len(files)} file, {humanbytes(size)}, "
            f"{time.time() - start:.1f}s"
        )
        await msg.try_delete()
    except Exception as er:
        LOGS.exception(er)
        text = str(er)
        if "login" in text.lower() or "cookies" in text.lower():
            text += "\n\nTips: set cookies dengan `.setdb SOSMED_COOKIES /path/cookies.txt`"
        await msg.edit(f"**Gagal mengunduh** dari {platform_of(url)}\n`{text[:800]}`")
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


async def _get_url(event):
    url = find_link(event.pattern_match.group(2) or "")
    if not url and event.reply_to_msg_id:
        r = await event.get_reply_message()
        url = find_link(r.text or r.message or "")
    return url


@ultroid_cmd(pattern="sosmed( (.*)|$)")
async def sosmed_dl(event):
    url = await _get_url(event)
    if not url:
        return await event.eor(
            "`Kirim/balas link TikTok, Instagram, YouTube, X, Facebook, dll.`", time=8
        )
    msg = await event.eor(f"`⏳ Mengunduh dari {platform_of(url)}...`")
    await _send(event, msg, url)


@ultroid_cmd(pattern="sosmeda( (.*)|$)")
async def sosmed_audio(event):
    url = await _get_url(event)
    if not url:
        return await event.eor("`Kirim/balas link sosmed untuk diambil audionya.`", time=8)
    msg = await event.eor(f"`🎵 Mengambil audio dari {platform_of(url)}...`")
    await _send(event, msg, url, audio=True)


@ultroid_cmd(pattern="sosmedinfo( (.*)|$)")
async def sosmed_info(event):
    url = await _get_url(event)
    if not url:
        return await event.eor("`Kirim/balas link sosmed.`", time=8)
    msg = await event.eor("`🔎 Mengambil info...`")
    if YoutubeDL is None:
        return await msg.edit("`yt-dlp belum terpasang.`")
    try:
        info = await asyncio.to_thread(_info, url)
        await msg.edit(_caption(info, url), link_preview=False)
    except Exception as er:
        await msg.edit(f"**Gagal:** `{str(er)[:800]}`")


# ---------------- auto download ----------------


def _auto_chats():
    return udB.get_key(AUTO_KEY) or []


async def _auto_handler(event):
    if event.chat_id not in _auto_chats():
        return
    text = event.raw_text or ""
    # jangan proses perintah (mis. ".sosmed link") agar tidak dobel
    if text.startswith(tuple(udB.get_key("HNDLR") or ".")):
        return
    url = find_link(text)
    if not url:
        return
    try:
        msg = await event.reply(f"`⏳ Auto-download {platform_of(url)}...`")
        await _send(event, msg, url, reply_to=event.id)
    except Exception as er:
        LOGS.exception(er)


ultroid_bot.add_handler(_auto_handler, events.NewMessage(func=lambda e: e.text))


@ultroid_cmd(pattern="autososmed( (.*)|$)")
async def auto_toggle(event):
    arg = (event.pattern_match.group(2) or "").strip().lower()
    chats = _auto_chats()
    if arg == "on":
        if event.chat_id not in chats:
            chats.append(event.chat_id)
            udB.set_key(AUTO_KEY, chats)
        return await event.eor("`✅ Auto-download sosmed AKTIF di chat ini.`", time=6)
    if arg == "off":
        if event.chat_id in chats:
            chats.remove(event.chat_id)
            udB.set_key(AUTO_KEY, chats)
        return await event.eor("`❌ Auto-download sosmed NONAKTIF di chat ini.`", time=6)
    if arg == "list":
        if not chats:
            return await event.eor("`Belum ada chat yang aktif.`", time=6)
        return await event.eor(
            "**Auto-download aktif di:**\n" + "\n".join(f"• `{c}`" for c in chats)
        )
    await event.eor("`Pakai: .autososmed on | off | list`", time=6)
