"""
METRIC 2 - WebSocket vs HTTP polling (owner: Student 4)

Setup : 2 clients, same server, same 256-byte messages, run once over
        WebSocket and once over HTTP polling for each poll interval in
        bench_config.POLL_INTERVALS.
Method: all traffic goes through a byte-counting proxy (ByteCounter), so
        we measure (a) latency per message and (b) the real bytes on the
        wire per message, headers included, and (c) bytes spent while
        nobody is chatting (idle cost of polling).
Output: results/ws_vs_http.json

Run:  python benchmarks/ws_vs_http.py --host 127.0.0.1 --port 8000 --samples 100
"""

import argparse
import asyncio
import json
import os
import random

import aiohttp

import bench_config as cfg
from bench_common import (ByteCounter, make_client, payload, register_and_login,
                          send_and_wait, summarize, unique_users)

MSG_SIZE = 256
IDLE_SECONDS = 10


async def run_one(protocol, poll, host, port, samples):
    proxy = await ByteCounter(host, port).start()
    pport = proxy.listen_port
    base = f"http://127.0.0.1:{pport}"
    label = "WebSocket" if protocol == "ws" else f"HTTP poll {int(poll * 1000)} ms"
    async with aiohttp.ClientSession() as s:
        a, b = unique_users("cmp", 2)
        ta, tb = await register_and_login(s, a, base), await register_and_login(s, b, base)
        ca = await make_client(protocol, a, ta, s, poll, host="127.0.0.1", port=pport)
        cb = await make_client(protocol, b, tb, s, poll, host="127.0.0.1", port=pport)
        await asyncio.sleep(0.5)
        for i in range(3):
            await send_and_wait(ca, cb, b, payload(MSG_SIZE, f"warm-{i}"))

        # (c) idle cost: connected, nobody sends
        proxy.reset()
        await asyncio.sleep(IDLE_SECONDS)
        idle_bytes_per_s = (proxy.up + proxy.down) / IDLE_SECONDS

        # (a) + (b) active: send `samples` messages one by one
        proxy.reset()
        lat, lost = [], 0
        for i in range(samples):
            # random pause so each send lands at a random point of the poll
            # cycle (otherwise every send happens right after a poll = worst case)
            await asyncio.sleep(random.uniform(0, poll or 0.05))
            ms = await send_and_wait(ca, cb, b, payload(MSG_SIZE, f"{label}-{i}"))
            if ms is None:
                lost += 1
            else:
                lat.append(ms)
        total = proxy.up + proxy.down
        await ca.close(); await cb.close()
    await proxy.stop()
    # bytes/message INCLUDES the empty polls made while waiting, because that
    # is the real network cost of delivering each message with polling
    res = {"label": label, "protocol": protocol, "poll_interval_s": poll if protocol == "http" else None,
           **summarize(lat), "lost": lost, "bytes_per_message": round(total / samples),
           "overhead_ratio": round(total / samples / MSG_SIZE, 2),
           "idle_bytes_per_s": round(idle_bytes_per_s, 1), "raw_ms": lat}
    print(f"{label:<18} mean={res['mean_ms']} ms p95={res['p95_ms']} ms "
          f"bytes/msg={res['bytes_per_message']} idle={res['idle_bytes_per_s']} B/s lost={lost}")
    return res


async def main(host, port, samples):
    runs = [await run_one("ws", None, host, port, samples)]
    for poll in cfg.POLL_INTERVALS:
        runs.append(await run_one("http", poll, host, port, samples))
    return {"setup": {"host": host, "port": port, "clients": 2, "message_size": MSG_SIZE,
                      "samples": samples, "idle_window_s": IDLE_SECONDS}, "runs": runs}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default=cfg.HOST)
    p.add_argument("--port", type=int, default=cfg.PORT)
    p.add_argument("--samples", type=int, default=100)
    p.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "results", "ws_vs_http.json"))
    a = p.parse_args()
    res = asyncio.run(main(a.host, a.port, a.samples))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=2)
    print("saved", a.out)
