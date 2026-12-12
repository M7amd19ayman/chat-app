"""
In-memory message store (owner: Student 4) - used ONLY for the
"database vs in-memory" comparison in benchmarks/db_vs_memory.py.

It has the same save_message / messages_since interface as Database, but
keeps everything in Python lists/dicts. It is faster, but everything is
lost when the server process stops - which is exactly the trade-off the
comparison measures.
"""

import time
import uuid


class MemoryStore:
    def __init__(self):
        self.messages: list[dict] = []     # index i holds seq i+1
        self.by_id: dict[str, dict] = {}   # id -> message, for de-duplication
        self.members: dict[str, set] = {}  # group_id -> usernames

    def save_message(self, msg: dict) -> dict:
        msg_id = str(msg.get("id") or uuid.uuid4())
        if msg_id in self.by_id:
            return dict(self.by_id[msg_id], duplicate=True)
        stored = {"seq": len(self.messages) + 1, "id": msg_id,
                  "sender": msg["sender"], "receiver": msg.get("receiver"),
                  "group_id": msg.get("group_id"), "text": msg["text"],
                  "timestamp": float(msg.get("timestamp") or time.time())}
        self.messages.append(stored)
        self.by_id[msg_id] = stored
        return dict(stored, duplicate=False)

    def messages_since(self, username: str, last_seq: int = 0, limit: int = 1000) -> list[dict]:
        groups = {g for g, m in self.members.items() if username in m}
        out = []
        for m in self.messages[last_seq:]:          # list index = seq - 1
            if m["sender"] == username or m["receiver"] == username or m["group_id"] in groups:
                out.append(m)
                if len(out) >= limit:
                    break
        return out
