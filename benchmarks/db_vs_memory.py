"""
EXTRA-FEATURE COMPARISON - SQLite database vs in-memory store (owner: Student 4)

Measures the cost and benefit of persistent storage:
  1. write speed  : time to save one message (SQLite commits to disk each time)
  2. sync speed   : time for messages_since() = what a reconnecting phone waits for
  3. restart test : how many messages survive a server restart

No server needed - this tests the storage layer directly.
Run:  python benchmarks/db_vs_memory.py --messages 2000
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import Database, MemoryStore  # noqa: E402

USERS = ["user0", "user1", "user2", "user3"]


def bench_store(name, make_store, n, reopen=None):
    store = make_store()
    if isinstance(store, Database):
        for u in USERS:
            store.register(u, "pass1234")

    write_us = []
    for i in range(n):
        msg = {"sender": USERS[i % 4], "receiver": USERS[(i + 1) % 4], "text": f"message {i} " + "x" * 100}
        t0 = time.perf_counter()
        store.save_message(msg)
        write_us.append((time.perf_counter() - t0) * 1e6)

    sync_ms = []
    for back in (10, 100, 1000):                     # user1 is in 1 of every 2 messages,
        last = max(0, n - back * 2)                  # so this = `back` missed messages
        t0 = time.perf_counter()
        for _ in range(20):
            missed = store.messages_since("user1", last)
        sync_ms.append({"missed": len(missed), "ms": round((time.perf_counter() - t0) * 1000 / 20, 3)})

    survived = 0
    if reopen:
        store.close()
        store = reopen()                             # "restart the server"
        survived = store.count_messages()
        store.close()
    res = {"store": name, "messages": n,
           "write_mean_us": round(statistics.mean(write_us), 1),
           "write_median_us": round(statistics.median(write_us), 1),
           "writes_per_s": round(1e6 / statistics.mean(write_us)),
           "sync": sync_ms, "survived_restart": survived}
    print(res)
    return res


def main(n):
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "cmp.db")
    sqlite_res = bench_store("SQLite (disk)", lambda: Database(path), n, reopen=lambda: Database(path))
    memory_res = bench_store("In-memory (dict/list)", MemoryStore, n)
    memory_res["survived_restart"] = 0               # process memory is gone after restart
    return {"setup": {"messages": n, "text_size": "~110 bytes", "users": len(USERS),
                      "sqlite": "WAL, synchronous=FULL, commit per message"},
            "runs": [sqlite_res, memory_res]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--messages", type=int, default=2000)
    p.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "results", "db_vs_memory.json"))
    a = p.parse_args()
    res = main(a.messages)
    with open(a.out, "w") as f:
        json.dump(res, f, indent=2)
    print("saved", a.out)
