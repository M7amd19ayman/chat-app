"""Server metrics: connections, messages/sec, bytes in/out (Student 2)."""
import time
from collections import deque


class Metrics:
    def __init__(self):
        self.start = time.time()
        self.ws_connections = 0     # live WebSocket sockets
        self.http_last_seen = {}    # username -> time of last HTTP request
        self.bytes_in = 0
        self.bytes_out = 0
        self.total_messages = 0     # valid chat messages accepted
        self.errors = 0             # malformed messages rejected
        self._stamps = deque()      # arrival times, for messages/sec

    def record_in(self, nbytes):
        self.bytes_in += nbytes

    def record_out(self, nbytes):
        self.bytes_out += nbytes

    def record_message(self):
        self.total_messages += 1
        self._stamps.append(time.time())

    def msgs_per_sec(self, window=5):
        now = time.time()
        while self._stamps and now - self._stamps[0] > window:
            self._stamps.popleft()
        return len(self._stamps) / window

    def snapshot(self):
        now = time.time()
        http_active = sum(1 for t in self.http_last_seen.values() if now - t < 10)
        return {
            "uptime_s": int(now - self.start),
            "active_ws": self.ws_connections,
            "active_http": http_active,
            "messages_total": self.total_messages,
            "messages_per_sec": round(self.msgs_per_sec(), 2),
            "bytes_in": self.bytes_in,
            "bytes_out": self.bytes_out,
            "errors": self.errors,
        }


metrics = Metrics()   # one shared instance, imported by server.py
