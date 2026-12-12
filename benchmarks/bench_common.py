"""
Shared helpers for all benchmark scripts (owner: Student 4).

  * WSClient / HTTPClient  - a fake "phone" for each protocol. Both expose
    the same interface: connect(), send(receiver, text), and an `on_text`
    callback fired with (text, receive_time) for every incoming message.
  * ByteCounter            - a tiny TCP proxy that sits between the clients
    and the server and counts every byte (headers included).
  * summarize()            - mean / median / p95 / min / max.

Latency method: the sending client and receiving client run in the SAME
Python process, so they share one clock (time.perf_counter). Latency is
"time B received it" minus "time A sent it" - no clock-sync problems.
"""

import asyncio
import json
import statistics
import time
import uuid

import aiohttp

import bench_config as cfg


# --------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------- #
async def register_and_login(session: aiohttp.ClientSession, username: str,
                             base_url: str = cfg.BASE_URL) -> str:
    """The real server has no accounts yet, so this just returns an empty token.
    When login exists, POST to cfg.LOGIN_PATH here and return the real token."""
    return ""

def unique_users(prefix: str, n: int) -> list[str]:
    run = uuid.uuid4().hex[:6]
    return [f"{prefix}{run}_{i}" for i in range(n)]


# --------------------------------------------------------------------- #
# Clients
# --------------------------------------------------------------------- #
class WSClient:
    protocol = "WebSocket"

    def __init__(self, username, token, session, ws_url=None):
        self.username, self.token, self.session = username, token, session
        self.ws_url = ws_url or cfg.ws_url_for(token)
        self.on_text = lambda text, t: None
        self._ws = None
        self._reader = None

    async def connect(self):
        self._ws = await self.session.ws_connect(self.ws_url)
        await self._ws.send_str(json.dumps(cfg.hello_frame(self.username)))
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self):
        async for frame in self._ws:
            now = time.perf_counter()
            if frame.type == aiohttp.WSMsgType.TEXT:
                obj = json.loads(frame.data)
                if cfg.is_chat_message(obj):
                    self.on_text(obj["text"], now)

    async def send(self, receiver, text):
        await self._ws.send_str(json.dumps(cfg.make_message(self.username, receiver, text)))

    async def close(self):
        if self._ws:
            await self._ws.close()
        if self._reader:
            self._reader.cancel()


class HTTPClient:
    protocol = "HTTP polling"

    def __init__(self, username, token, session, poll_interval=1.0, base_url=None):
        self.username, self.token, self.session = username, token, session
        self.base_url = base_url or cfg.BASE_URL
        self.poll_interval = poll_interval
        self.on_text = lambda text, t: None
        self.last_seq = 0
        self.polls = 0
        self._poller = None

    async def connect(self):
        # start from "now": skip history so old messages are not counted
        await self._poll_once(record=False)
        self._poller = asyncio.create_task(self._poll_loop())

    async def _poll_once(self, record=True):
        async with self.session.get(self.base_url + cfg.POLL_PATH,
                                    params={"user": self.username, "since_seq": self.last_seq},
                                    headers=cfg.auth_headers(self.token)) as r:
            data = await r.json()
        now = time.perf_counter()
        self.polls += 1
        for m in cfg.extract_messages(data):
            self.last_seq = max(self.last_seq, m.get("seq", 0))
            if record and m.get("sender") != self.username:
                self.on_text(m["text"], now)

    async def _poll_loop(self):
        while True:
            await asyncio.sleep(self.poll_interval)
            try:
                await self._poll_once()
            except aiohttp.ClientError:
                pass

    async def send(self, receiver, text):
        async with self.session.post(self.base_url + cfg.SEND_PATH,
                                     json=cfg.make_message(self.username, receiver, text),
                                     headers=cfg.auth_headers(self.token)) as r:
            await r.read()

    async def close(self):
        if self._poller:
            self._poller.cancel()


async def make_client(protocol, username, token, session, poll_interval=1.0,
                      host=cfg.HOST, port=cfg.PORT):
    base = f"http://{host}:{port}"
    if protocol == "ws":
        c = WSClient(username, token, session,
                     ws_url=cfg.ws_url_for(token).replace(f"{cfg.HOST}:{cfg.PORT}", f"{host}:{port}"))
    else:
        c = HTTPClient(username, token, session, poll_interval, base_url=base)
    await c.connect()
    return c


# --------------------------------------------------------------------- #
# Byte-counting TCP proxy
# --------------------------------------------------------------------- #
class ByteCounter:
    """Listen on listen_port, forward to (host, port), count bytes each way."""

    def __init__(self, target_host, target_port, listen_port=0):
        self.target = (target_host, target_port)
        self.listen_port = listen_port
        self.up = 0      # client -> server
        self.down = 0    # server -> client
        self._server = None

    async def start(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.listen_port)
        self.listen_port = self._server.sockets[0].getsockname()[1]
        return self

    async def _handle(self, c_reader, c_writer):
        s_reader, s_writer = await asyncio.open_connection(*self.target)

        async def pipe(reader, writer, attr):
            try:
                while data := await reader.read(65536):
                    setattr(self, attr, getattr(self, attr) + len(data))
                    writer.write(data)
                    await writer.drain()
            except (ConnectionError, asyncio.CancelledError):
                pass
            finally:
                writer.close()

        await asyncio.gather(pipe(c_reader, s_writer, "up"), pipe(s_reader, c_writer, "down"))

    def reset(self):
        self.up = self.down = 0

    async def stop(self):
        self._server.close()


# --------------------------------------------------------------------- #
# Stats
# --------------------------------------------------------------------- #
def summarize(samples_ms: list[float]) -> dict:
    if not samples_ms:
        return {"n": 0}
    s = sorted(samples_ms)
    return {
        "n": len(s),
        "mean_ms": round(statistics.mean(s), 2),
        "median_ms": round(statistics.median(s), 2),
        "p95_ms": round(s[min(len(s) - 1, int(0.95 * len(s)))], 2),
        "min_ms": round(s[0], 2),
        "max_ms": round(s[-1], 2),
        "stdev_ms": round(statistics.stdev(s), 2) if len(s) > 1 else 0.0,
    }


def payload(size_bytes: int, tag: str) -> str:
    """A message text of exactly size_bytes ASCII chars that starts with a unique tag."""
    tag = tag + "|"
    return tag + "x" * max(0, size_bytes - len(tag))


async def send_and_wait(sender, receiver_client, receiver_name, text, timeout=10.0):
    """Send one message and wait until the receiver sees it. Returns ms or None."""
    loop = asyncio.get_running_loop()
    fut = loop.create_future()
    prev = receiver_client.on_text

    def hook(t, when):
        if t == text and not fut.done():
            fut.set_result(when)
        prev(t, when)

    receiver_client.on_text = hook
    t0 = time.perf_counter()
    await sender.send(receiver_name, text)
    try:
        t1 = await asyncio.wait_for(fut, timeout)
        return (t1 - t0) * 1000
    except asyncio.TimeoutError:
        return None
    finally:
        receiver_client.on_text = prev
