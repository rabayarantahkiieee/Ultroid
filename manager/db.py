# SosmedBot Manager - penyimpanan data (MongoDB)

import secrets
import time

from cryptography.fernet import Fernet
from pymongo import MongoClient


class Store:
    """Data manager: pengguna bot, ubot pelanggan, setelan."""

    def __init__(self, uri, secret_key):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.client.admin.command("ping")
        self.db = self.client["sosmed_manager"]
        self.ubots = self.db["ubots"]  # satu dokumen per pelanggan
        self.visitors = self.db["visitors"]  # semua orang yang pernah /start
        self.settings = self.db["settings"]
        self.fernet = Fernet(secret_key.encode())

    # ---------- enkripsi ----------
    def enc(self, text):
        return self.fernet.encrypt(text.encode()).decode()

    def dec(self, token):
        return self.fernet.decrypt(token.encode()).decode()

    # ---------- pengunjung ----------
    def seen(self, uid, name):
        self.visitors.update_one(
            {"_id": uid},
            {"$set": {"name": name, "last_seen": time.time()},
             "$setOnInsert": {"first_seen": time.time(), "banned": False}},
            upsert=True,
        )

    def is_banned(self, uid):
        doc = self.visitors.find_one({"_id": uid}, {"banned": 1})
        return bool(doc and doc.get("banned"))

    def set_ban(self, uid, banned):
        self.visitors.update_one({"_id": uid}, {"$set": {"banned": banned}}, upsert=True)

    def visitor_ids(self):
        return [d["_id"] for d in self.visitors.find({"banned": {"$ne": True}}, {"_id": 1})]

    # ---------- ubot ----------
    def get(self, uid):
        return self.ubots.find_one({"_id": uid})

    def all(self, **filt):
        return list(self.ubots.find(filt))

    def count(self):
        return self.ubots.count_documents({})

    def update(self, uid, **fields):
        self.ubots.update_one({"_id": uid}, {"$set": fields}, upsert=True)

    def save_ubot(self, uid, name, phone, session):
        self.ubots.update_one(
            {"_id": uid},
            {"$set": {
                "name": name,
                "phone": phone,
                "session": self.enc(session),
                "status": "starting",
                "created": time.time(),
            }},
            upsert=True,
        )

    def session_of(self, uid):
        doc = self.get(uid)
        return self.dec(doc["session"]) if doc and doc.get("session") else None

    def remove(self, uid):
        self.ubots.delete_one({"_id": uid})

    # ---------- database Mongo milik tiap ubot ----------
    @staticmethod
    def ubot_dbname(uid):
        return f"sosmed_ubot_{uid}"

    def ensure_ubot_db_user(self, uid):
        """Buat user Mongo khusus yang hanya bisa akses DB ubot itu sendiri.

        Return (username, password). Password disimpan terenkripsi.
        """
        doc = self.get(uid) or {}
        dbname = self.ubot_dbname(uid)
        user = f"ubot_{uid}"
        if doc.get("mongo_pw"):
            return user, self.dec(doc["mongo_pw"])
        pw = secrets.token_urlsafe(24)
        db = self.client[dbname]
        try:
            db.command("dropUser", user)
        except Exception:
            pass
        db.command("createUser", user, pwd=pw, roles=[{"role": "dbOwner", "db": dbname}])
        self.update(uid, mongo_pw=self.enc(pw))
        return user, pw

    def drop_ubot_db(self, uid):
        dbname = self.ubot_dbname(uid)
        try:
            self.client[dbname].command("dropUser", f"ubot_{uid}")
        except Exception:
            pass
        self.client.drop_database(dbname)

    # ---------- setelan ----------
    def get_setting(self, key, default=None):
        doc = self.settings.find_one({"_id": key})
        return doc["value"] if doc else default

    def set_setting(self, key, value):
        self.settings.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)
