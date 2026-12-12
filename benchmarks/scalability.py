"""
METRIC 3 - Scalability with more clients (owner: Student 4)

Setup : N clients (N = 2, 4, 8, ... 64) connected at the same time, paired
        up (client 0 <-> 1, 2 <-> 3, ...). Every client sends --per-client
        messages of 128 bytes to its partner, one every --gap seconds, ALL
        clients at once.
Method: record send time and receive time of every message; count any
        message that never arrives (loss) or arrives twice (duplicate).
Output: results/scalability.json - latency, throughput, loss per N.

Run:  python benchmarks/scalability.py --host 127.0.0.1 --port 8000
"""

import argparse
import asyncio
import json
import os
import time

import aiohttp

import bench_config as cfg
from bench_common import make_client, payload, register_and_login, summarize, unique_users

CLIENT_COUNTS = [2, 4, 8, 16, 32, 64]
MSG_SIZE = 128


async def run_level(n, protocol, poll, host, port, per_client, gap):
    base = f"http://{host}:{port}"
    conn = aiohttp.TCPConnector(limit=0)                 # no client-side connection cap
    async with aiohttp.ClientSession(connector=conn) as s:
        names = unique_users("sc", n)
        tokens = await asyncio.gather(*(register_and_login(s, u, base) for u in names))
        clients = await asyncio.gather(*(make_client(protocol, u, t, s, poll, host=host, port=port)
                                         for u, t in zip(names, tokens)))
        sent_at, got = {}, {}

        def hook_for(i):
            own = names[i] + "-"              # texts this client sent itself
            def hook(text, when):
                if text.startswith(own):      # the server echoes a message back to its
                    return                    # sender; that is not the partner receiving it
                got.setdefault(text, []).append(when)
            return hook

        for i, c in enumerate(clients):
            c.on_text = hook_for(i)
        await asyncio.sleep(0.5)

        async def sender(i):
            partner = names[i ^ 1]
            for k in range(per_client):
                text = payload(MSG_SIZE, f"{names[i]}-{k}")
                sent_at[text] = time.perf_counter()
                await clients[i].send(partner, text)
                await asyncio.sleep(gap)

        t_start = time.perf_counter()
        await asyncio.gather(*(sender(i) for i in range(n)))
        # wait for stragglers (up to 3 s, or 2 poll intervals for HTTP)
        deadline = time.perf_counter() + max(3.0, 2 * (poll or 0))
        while len(got) < len(sent_at) and time.perf_counter() < deadline:
            await asyncio.sleep(0.05)
        t_end = max((max(v) for v in got.values()), default=time.perf_counter())
        await asyncio.gather(*(c.close() for c in clients))

    lat = [(got[t][0] - sent_at[t]) * 1000 for t in sent_at if t in got]
    expected = len(sent_at)
    res = {"clients": n, **summarize(lat), "expected": expected,
           "delivered": len(lat), "lost": expected - len(lat),
           "duplicates": sum(len(v) - 1 for v in got.values()),
           "throughput_msgs_per_s": round(len(lat) / (t_end - t_start), 1)}
    print(f"N={n:>3}: mean={res.get('mean_ms')} ms p95={res.get('p95_ms')} ms "
          f"thru={res['throughput_msgs_per_s']} msg/s lost={res['lost']} dup={res['duplicates']}")
    return res


async def main(host, port, protocol, poll, per_client, gap, counts):
    levels = []
    for n in counts:
        levels.append(await run_level(n, protocol, poll, host, port, per_client, gap))
        await asyncio.sleep(1)
    return {"setup": {"host": host, "port": port, "protocol": protocol, "poll_interval_s": poll,
                      "message_size": MSG_SIZE, "messages_per_client": per_client,
                      "gap_s": gap}, "levels": levels}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default=cfg.HOST)
    p.add_argument("--port", type=int, default=cfg.PORT)
    p.add_argument("--protocol", choices=["ws", "http"], default="ws")
    p.add_argument("--poll", type=float, default=1.0, help="HTTP poll interval")
    p.add_argument("--per-client", type=int, default=20)
    p.add_argument("--gap", type=float, default=0.1, help="seconds between a client's sends")
    p.add_argument("--counts", default=",".join(map(str, CLIENT_COUNTS)))
    p.add_argument("--out", default=None)
    a = p.parse_args()
    counts = [int(x) for x in a.counts.split(",")]
    res = asyncio.run(main(a.host, a.port, a.protocol, a.poll if a.protocol == "http" else None,
                           a.per_client, a.gap, counts))
    out = a.out or os.path.join(os.path.dirname(__file__), "results", f"scalability_{a.protocol}.json")
    with open(out, "w") as f:
        json.dump(res, f, indent=2)
    print("saved", out)
