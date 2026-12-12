"""
Database layer for the CSEN 503 messaging app (owner: Student 4).

The server (Student 1/2) creates ONE Database object at startup and calls
these methods. Nothing else in the project touches SQL directly.

    from database import Database
    db = Database("chat.db")

    db.register("ali", "pw123")                 # -> raises ValueError if taken
    token = db.login("ali", "pw123")            # -> token string, or None
    user  = db.user_from_token(token)           # -> "ali" or None

    stored = db.save_message({"id": "...", "sender": "ali",
                              "receiver": "mona", "text": "hi",
                              "timestamp": 1733838000.0})
    # stored["seq"] is the sequence number; stored["duplicate"] is True
    # if this id was already saved (client retried) -> don't forward again.

    missed = db.messages_since("mona", last_seq=41)   # reconnect sync

Design decisions (explained in docs/design.pdf):
  * Every message is written to disk BEFORE the server acknowledges or
    forwards it, so a server restart never loses an accepted message.
  * SQLite's AUTOINCREMENT `seq` is the single source of ordering. A client
    remembers the highest seq it has seen; on reconnect it asks for
    everything with a bigger seq -> no gaps.
  * `id` is UNIQUE -> the same message can never be stored twice -> no
    duplicates even if the client resends after a dropped connection.
  * A group message is stored once; members are found via group_members.
"""

import os
import re
import sqlite3
import threading
import time
import uuid

from .auth import hash_password, new_token, verify_password

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD_LEN = 4
MAX_TEXT_LEN = 10_000            # reject absurdly large messages


class Database:
    def __init__(self, path: str = "chat.db"):
        # check_same_thread=False lets an HTTP thread and the asyncio loop
        # share one connection; the lock below makes that safe.
        self.path = path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row          # rows behave like dicts
        self.conn.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            # WAL: readers don't block the writer. synchronous=FULL: a commit
            # is on disk before it returns -> survives a crash/restart.
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = FULL")
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            self.conn.executescript(f.read())
        self.conn.commit()

    def close(self):
        with self._lock:
            self.conn.close()

    # ================================================================== #
    # USERS / LOGIN
    # ================================================================== #
    def register(self, username: str, password: str) -> None:
        """Create an account. Raises ValueError with a readable reason."""
        username = (username or "").strip()
        if not USERNAME_RE.match(username):
            raise ValueError("Username must be 3-32 letters, digits, _ . or -")
        if len(password or "") < MIN_PASSWORD_LEN:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters")
        pw_hash, salt = hash_password(password)
        with self._lock:
            try:
                self.conn.execute(
                    "INSERT INTO users (username, password_hash, salt, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (username, pw_hash, salt, time.time()),
                )
                self.conn.commit()
            except sqlite3.IntegrityError:
                raise ValueError("Username already taken")

    def login(self, username: str, password: str) -> str | None:
        """Check the password. Returns a new session token, or None if wrong.
        Each device gets its own token, so one user can be logged in on
        several phones at once."""
        with self._lock:
            row = self.conn.execute(
                "SELECT password_hash, salt FROM users WHERE username = ?",
                ((username or "").strip(),),
            ).fetchone()
        if row is None or not verify_password(password or "", row["password_hash"], row["salt"]):
            return None                       # same answer for both cases
        token = new_token()
        with self._lock:
            self.conn.execute(
                "INSERT INTO sessions (token, username, created_at) VALUES (?, ?, ?)",
                (token, username.strip(), time.time()),
            )
            self.conn.commit()
        return token

    def user_from_token(self, token: str) -> str | None:
        """Which user owns this session token? None if invalid."""
        if not token:
            return None
        with self._lock:
            row = self.conn.execute(
                "SELECT username FROM sessions WHERE token = ?", (token,)
            ).fetchone()
        return row["username"] if row else None

    def logout(self, token: str) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            self.conn.commit()

    def user_exists(self, username: str) -> bool:
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone() is not None

    def list_users(self) -> list[str]:
        """All usernames (for the client's contact list)."""
        with self._lock:
            rows = self.conn.execute("SELECT username FROM users ORDER BY username").fetchall()
        return [r["username"] for r in rows]

    # ================================================================== #
    # GROUPS
    # ================================================================== #
    def create_group(self, name: str, creator: str, members: list[str]) -> str:
        """Create a group; the creator is always a member. Returns group_id."""
        name = (name or "").strip()
        if not name:
            raise ValueError("Group name is required")
        all_members = sorted(set(members) | {creator})
        missing = [m for m in all_members if not self.user_exists(m)]
        if missing:
            raise ValueError(f"Unknown users: {', '.join(missing)}")
        group_id = str(uuid.uuid4())
        with self._lock:
            # One transaction: either the group and all members exist, or nothing.
            with self.conn:
                self.conn.execute(
                    "INSERT INTO chat_groups (group_id, name, created_by, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (group_id, name, creator, time.time()),
                )
                self.conn.executemany(
                    "INSERT INTO group_members (group_id, username) VALUES (?, ?)",
                    [(group_id, m) for m in all_members],
                )
        return group_id

    def add_group_member(self, group_id: str, username: str) -> None:
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO group_members (group_id, username) VALUES (?, ?)",
                (group_id, username),
            )

    def group_members(self, group_id: str) -> list[str]:
        """Usernames in a group -> the server sends the message to each."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT username FROM group_members WHERE group_id = ? ORDER BY username",
                (group_id,),
            ).fetchall()
        return [r["username"] for r in rows]

    def groups_for_user(self, username: str) -> list[dict]:
        """Groups this user belongs to, with their member lists."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT g.group_id, g.name, g.created_by FROM chat_groups g "
                "JOIN group_members m ON m.group_id = g.group_id "
                "WHERE m.username = ? ORDER BY g.created_at",
                (username,),
            ).fetchall()
        return [dict(r, members=self.group_members(r["group_id"])) for r in rows]

    def is_member(self, group_id: str, username: str) -> bool:
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM group_members WHERE group_id = ? AND username = ?",
                (group_id, username),
            ).fetchone() is not None

    # ================================================================== #
    # MESSAGES
    # ================================================================== #
    def save_message(self, msg: dict) -> dict:
        """Store one message and return it with its `seq` number.

        msg needs: sender, text, and EITHER receiver OR group_id.
        Optional: id (uuid; generated if missing), timestamp (now if missing).

        Returned dict has every column plus "duplicate": True if a message
        with this id was already stored (the stored copy is returned and
        nothing new is written -> the server should NOT forward it again).
        """
        text = msg.get("text")
        if not isinstance(text, str) or text == "":
            raise ValueError("Message text must be a non-empty string")
        if len(text) > MAX_TEXT_LEN:
            raise ValueError(f"Message longer than {MAX_TEXT_LEN} characters")
        receiver, group_id = msg.get("receiver"), msg.get("group_id")
        if bool(receiver) == bool(group_id):
            raise ValueError("Message needs exactly one of receiver or group_id")
        msg_id = str(msg.get("id") or uuid.uuid4())
        ts = float(msg.get("timestamp") or time.time())

        with self._lock:
            # Already have it? (client resent after a dropped connection)
            existing = self.conn.execute(
                "SELECT * FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            if existing:
                return dict(existing, duplicate=True)
            # The text is passed as a "?" parameter, never pasted into the SQL,
            # so quotes, Arabic, backslashes, \n etc. are stored byte-for-byte.
            try:
                cur = self.conn.execute(
                    "INSERT INTO messages (id, sender, receiver, group_id, text, timestamp) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (msg_id, msg.get("sender"), receiver or None, group_id or None, text, ts),
                )
            except sqlite3.IntegrityError:
                # foreign key failed: sender/receiver/group does not exist
                self.conn.rollback()
                raise ValueError("Unknown sender, receiver or group")
            self.conn.commit()            # on disk BEFORE we return
            seq = cur.lastrowid
        return {"seq": seq, "id": msg_id, "sender": msg["sender"],
                "receiver": receiver or None, "group_id": group_id or None,
                "text": text, "timestamp": ts, "duplicate": False}

    # Every message a user is allowed to see: sent by them, sent to them,
    # or sent to a group they are in.
    _VISIBLE = (
        "(m.sender = :u OR m.receiver = :u OR m.group_id IN "
        " (SELECT group_id FROM group_members WHERE username = :u))"
    )

    def messages_since(self, username: str, last_seq: int = 0, limit: int = 1000) -> list[dict]:
        """RECONNECT SYNC: all messages for `username` with seq > last_seq,
        oldest first. Client sends the highest seq it has; it gets exactly
        the ones it is missing (no gaps, no repeats)."""
        with self._lock:
            rows = self.conn.execute(
                f"SELECT m.* FROM messages m WHERE m.seq > :s AND {self._VISIBLE} "
                "ORDER BY m.seq LIMIT :lim",
                {"u": username, "s": int(last_seq or 0), "lim": limit},
            ).fetchall()
        return [dict(r) for r in rows]

    def history(self, username: str) -> list[dict]:
        """FULL HISTORY for a user (e.g. after logging in on a new phone)."""
        return self.messages_since(username, 0, limit=1_000_000)

    def conversation(self, user_a: str, user_b: str, limit: int = 500) -> list[dict]:
        """One-to-one chat log between two users (never includes group msgs)."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM (SELECT * FROM messages WHERE group_id IS NULL AND "
                "((sender = ? AND receiver = ?) OR (sender = ? AND receiver = ?)) "
                "ORDER BY seq DESC LIMIT ?) ORDER BY seq",
                (user_a, user_b, user_b, user_a, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def group_history(self, group_id: str, limit: int = 500) -> list[dict]:
        """Chat log of one group."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM (SELECT * FROM messages WHERE group_id = ? "
                "ORDER BY seq DESC LIMIT ?) ORDER BY seq",
                (group_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def recipients_of(self, stored_msg: dict) -> list[str]:
        """Who should receive this message live? (excludes the sender)"""
        if stored_msg.get("group_id"):
            return [u for u in self.group_members(stored_msg["group_id"])
                    if u != stored_msg["sender"]]
        return [stored_msg["receiver"]]

    def last_seq(self) -> int:
        with self._lock:
            row = self.conn.execute("SELECT MAX(seq) AS s FROM messages").fetchone()
        return row["s"] or 0

    def count_messages(self) -> int:
        with self._lock:
            return self.conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
