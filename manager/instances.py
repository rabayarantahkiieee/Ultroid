# SosmedBot Manager - menjalankan & mengawasi ubot pelanggan

"""Setiap pelanggan punya:
- salinan kode sendiri di INSTANCES_DIR/<uid> (hasil git clone dari REPO_DIR)
- user Linux sendiri (sb<uid>) sehingga tidak bisa membaca file pelanggan lain / manager
- database Mongo sendiri dengan user & password sendiri
"""

import asyncio
import ctypes
import html
import logging
import os
import pwd
import shutil
import signal
import subprocess
import time
from urllib.parse import quote_plus

from . import config as cfg

LOG = logging.getLogger("manager.instances")
LOG_MAX = 5 * 1024 * 1024
SESSION_ERRORS = (
    "AuthKeyUnregistered",
    "AuthKeyDuplicated",
    "SessionRevoked",
    "SessionExpired",
    "UserDeactivated",
    "AUTH_KEY_UNREGISTERED",
    "SESSION_REVOKED",
)


def _set_pdeathsig():
    """Ubot ikut mati kalau manager mati (mencegah ubot dobel / AuthKeyDuplicated)."""
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:
        pass


class Instance:
    def __init__(self, uid):
        self.uid = uid
        self.proc = None
        self.started = 0.0
        self.crashes = []  # timestamp crash
        self.stopping = False
        self.watcher = None


class InstanceManager:
    def __init__(self, store, notify_user, notify_admins):
        self.store = store
        self.notify_user = notify_user
        self.notify_admins = notify_admins
        self.live = {}  # uid -> Instance
        self.lock = asyncio.Lock()
        cfg.INSTANCES_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(cfg.INSTANCES_DIR, 0o711)

    # ------------------------------------------------------------------ util
    def path(self, uid):
        return cfg.INSTANCES_DIR / str(uid)

    @staticmethod
    def username(uid):
        return f"sb{uid}"

    @staticmethod
    async def run(*cmd, cwd=None, timeout=600):
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timeout"
        return proc.returncode, out.decode(errors="replace")

    async def git(self, *args, cwd=None):
        return await self.run("git", "-c", "safe.directory=*", *args, cwd=cwd)

    async def _ensure_linux_user(self, uid):
        if not cfg.ISOLATE_USERS:
            return
        name = self.username(uid)
        try:
            pwd.getpwnam(name)
            return
        except KeyError:
            pass
        rc, out = await self.run(
            "useradd", "--system", "--no-create-home", "--home-dir", str(self.path(uid)),
            "--shell", "/usr/sbin/nologin", name,
        )
        if rc != 0:
            raise RuntimeError(f"Gagal membuat user Linux {name}: {out}")

    async def _chown(self, uid):
        if not cfg.ISOLATE_USERS:
            return
        name = self.username(uid)
        await self.run("chown", "-R", f"{name}:{name}", str(self.path(uid)))
        os.chmod(self.path(uid), 0o700)

    async def _origin_url(self):
        rc, out = await self.git("-C", str(cfg.REPO_DIR), "remote", "get-url", "origin")
        return out.strip() if rc == 0 and out.strip() else str(cfg.REPO_DIR)

    # ------------------------------------------------------------- persiapan
    async def prepare(self, uid):
        """Buat salinan kode + user Linux untuk pelanggan (idempoten)."""
        await self._ensure_linux_user(uid)
        dest = self.path(uid)
        if not (dest / ".git").exists():
            if dest.exists():
                shutil.rmtree(dest)
            rc, out = await self.git("clone", "-q", "--no-hardlinks", str(cfg.REPO_DIR), str(dest))
            if rc != 0:
                raise RuntimeError(f"git clone gagal: {out}")
            # .update milik pelanggan menarik dari repo GitHub yang sama
            await self.git("-C", str(dest), "remote", "set-url", "origin", await self._origin_url())
        # .env kosong: mencegah ubot membaca .env milik orang lain di folder induk
        (dest / ".env").write_text("# dikelola oleh SosmedBot Manager\n")
        await self._chown(uid)

    def _env(self, uid, session):
        user, pw = self.store.ensure_ubot_db_user(uid)
        dbname = self.store.ubot_dbname(uid)
        mongo = (
            f"mongodb://{quote_plus(user)}:{quote_plus(pw)}@{cfg.MONGO_HOST}/"
            f"{dbname}?authSource={dbname}"
        )
        home = str(self.path(uid))
        return {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": home,
            "LANG": "C.UTF-8",
            "TZ": cfg.TIMEZONE,
            "PYTHONUNBUFFERED": "1",
            "API_ID": str(cfg.API_ID),
            "API_HASH": cfg.API_HASH,
            "SESSION": session,
            "MONGO_URI": mongo,
            "MONGO_DB_NAME": dbname,
            "EXCLUDE_OFFICIAL": cfg.EXCLUDE_PLUGINS,
        }

    # ------------------------------------------------------------ start/stop
    async def start(self, uid):
        async with self.lock:
            inst = self.live.get(uid)
            if inst and inst.proc and inst.proc.returncode is None:
                return False
            session = self.store.session_of(uid)
            if not session:
                raise RuntimeError("Session tidak ditemukan.")
            await self.prepare(uid)
            inst = inst or Instance(uid)
            self.live[uid] = inst
            await self._spawn(inst, session)
            return True

    async def _spawn(self, inst, session):
        uid = inst.uid
        logfile = self.path(uid) / "ubot.log"
        if logfile.exists() and logfile.stat().st_size > LOG_MAX:
            logfile.write_text("")
        logf = open(logfile, "a")
        logf.write(f"\n===== start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        logf.flush()
        kwargs = {}
        if cfg.ISOLATE_USERS:
            kwargs.update(user=self.username(uid), group=self.username(uid), extra_groups=[])
        inst.proc = await asyncio.create_subprocess_exec(
            cfg.PYTHON, "-m", "pyUltroid",
            cwd=str(self.path(uid)),
            env=self._env(uid, session),
            stdin=subprocess.DEVNULL,
            stdout=logf,
            stderr=subprocess.STDOUT,
            preexec_fn=_set_pdeathsig,
            **kwargs,
        )
        logf.close()
        inst.started = time.time()
        inst.stopping = False
        self.store.update(uid, status="running", pid=inst.proc.pid, started=inst.started)
        inst.watcher = asyncio.create_task(self._watch(inst))
        LOG.info("ubot %s jalan (pid %s)", uid, inst.proc.pid)

    async def stop(self, uid, status="stopped"):
        inst = self.live.get(uid)
        if inst and inst.proc and inst.proc.returncode is None:
            inst.stopping = True
            inst.proc.terminate()
            try:
                await asyncio.wait_for(inst.proc.wait(), 20)
            except asyncio.TimeoutError:
                inst.proc.kill()
                await inst.proc.wait()
        self.live.pop(uid, None)
        if self.store.get(uid):
            self.store.update(uid, status=status, pid=None)

    async def restart(self, uid):
        await self.stop(uid, status="restarting")
        await asyncio.sleep(2)
        return await self.start(uid)

    def is_running(self, uid):
        inst = self.live.get(uid)
        return bool(inst and inst.proc and inst.proc.returncode is None)

    def uptime(self, uid):
        inst = self.live.get(uid)
        return time.time() - inst.started if self.is_running(uid) else 0

    def tail(self, uid, lines=40):
        f = self.path(uid) / "ubot.log"
        if not f.exists():
            return ""
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 64 * 1024))
            data = fh.read().decode(errors="replace")
        return "\n".join(data.splitlines()[-lines:])

    def memory_mb(self, uid):
        inst = self.live.get(uid)
        if not self.is_running(uid):
            return 0
        try:
            import psutil

            p = psutil.Process(inst.proc.pid)
            return sum(c.memory_info().rss for c in [p, *p.children(recursive=True)]) / 2**20
        except Exception:
            return 0

    # --------------------------------------------------------------- watcher
    async def _watch(self, inst):
        proc = inst.proc
        rc = await proc.wait()
        if inst.stopping or self.live.get(inst.uid) is not inst or inst.proc is not proc:
            return
        uid = inst.uid
        tail = self.tail(uid, 60)
        LOG.warning("ubot %s berhenti (rc=%s)", uid, rc)
        if any(e in tail for e in SESSION_ERRORS):
            self.live.pop(uid, None)
            self.store.update(uid, status="session_invalid", pid=None)
            await self.notify_user(
                uid,
                "⚠️ <b>Userbot Anda berhenti</b> karena sesi login sudah tidak berlaku "
                "(mungkin Anda logout dari perangkat 'SosmedBot' atau ganti password).\n\n"
                "Hapus ubot lalu buat ulang lewat menu <b>✨ Mulai Buat Userbot</b>.",
            )
            return
        now = time.time()
        inst.crashes = [t for t in inst.crashes if now - t < 600] + [now]
        if len(inst.crashes) <= 3:
            self.store.update(uid, status="restarting")
            await asyncio.sleep(10 * len(inst.crashes))
            if self.live.get(uid) is inst and not inst.stopping:
                try:
                    await self._spawn(inst, self.store.session_of(uid))
                except Exception as er:
                    LOG.exception(er)
            return
        self.live.pop(uid, None)
        self.store.update(uid, status="crashed", pid=None)
        await self.notify_user(
            uid,
            "❌ <b>Userbot Anda mati berulang kali</b> dan dihentikan sementara. "
            "Coba tekan <b>🔄 Restart</b> di menu Status Akun. Bila tetap gagal, hubungi admin.",
        )
        await self.notify_admins(
            f"❌ Ubot <code>{uid}</code> crash >3x dalam 10 menit.\n\n<pre>{html.escape(tail[-1500:])}</pre>"
        )

    # ----------------------------------------------------------------- hapus
    async def delete(self, uid):
        await self.stop(uid, status="deleting")
        self.store.drop_ubot_db(uid)
        shutil.rmtree(self.path(uid), ignore_errors=True)
        if cfg.ISOLATE_USERS:
            await self.run("userdel", self.username(uid))
        self.store.remove(uid)

    # ---------------------------------------------------------------- update
    async def update_all(self):
        """Tarik update repo utama, salin ke semua ubot, lalu restart yang jalan."""
        report = []
        rc, out = await self.git("-C", str(cfg.REPO_DIR), "pull", "--ff-only")
        report.append(f"repo utama: {'OK' if rc == 0 else 'GAGAL'} {out.strip()[-300:]}")
        rc, out = await self.run(
            cfg.PYTHON, "-m", "pip", "install", "-q", "-r",
            str(cfg.REPO_DIR / "requirements.txt"), timeout=1200,
        )
        report.append(f"pip: {'OK' if rc == 0 else 'GAGAL ' + out[-300:]}")
        ok = fail = 0
        for doc in self.store.all():
            uid = doc["_id"]
            dest = self.path(uid)
            if not (dest / ".git").exists():
                continue
            rc1, o1 = await self.git("-C", str(dest), "fetch", "-q", str(cfg.REPO_DIR), "HEAD")
            rc2, o2 = await self.git("-C", str(dest), "reset", "-q", "--hard", "FETCH_HEAD")
            await self._chown(uid)
            if rc1 or rc2:
                fail += 1
                LOG.error("update %s gagal: %s %s", uid, o1, o2)
                continue
            ok += 1
            if self.is_running(uid):
                await self.restart(uid)
                await asyncio.sleep(3)
        report.append(f"ubot diperbarui: {ok}, gagal: {fail}")
        return "\n".join(report)

    # --------------------------------------------------------------- restore
    def _kill_orphan(self, uid, pid):
        """Matikan ubot yatim dari sesi manager sebelumnya (hanya jika benar prosesnya)."""
        if not pid:
            return
        try:
            import psutil

            p = psutil.Process(pid)
            if "pyUltroid" in " ".join(p.cmdline()) and p.cwd() == str(self.path(uid)):
                p.terminate()
                p.wait(15)
        except Exception:
            pass

    async def restore(self):
        """Saat manager menyala: hidupkan lagi ubot yang sebelumnya berjalan."""
        for doc in self.store.all():
            self._kill_orphan(doc["_id"], doc.get("pid"))
            if doc.get("status") in ("running", "restarting", "starting"):
                try:
                    await self.start(doc["_id"])
                    await asyncio.sleep(2)
                except Exception as er:
                    LOG.exception("gagal restore %s: %s", doc["_id"], er)
                    self.store.update(doc["_id"], status="crashed", pid=None)
