"""
METRIC 1 - End-to-end message latency (owner: Student 4)

Setup : 2 clients (A and B) over WebSocket, 1 server.
Method: A sends a message to B and we wait until B receives it, then the
        next one. Repeated --samples times for each message size.
Output: results/latency.json  (mean / median / p95 per size)

Run:  python benchmarks/latency.py --host 127.0.0.1 --port 8000 --samples 100
"""

import argparse
import asyncio
import json
import os

import aiohttp

import bench_config as cfg
from bench_common import make_client, payload, register_and_login, send_and_wait, summarize, unique_users

SIZES = [32, 256, 1024, 1900]   # bytes of message text (server limit is 2000)


async def main(host, port, samples, protocol):
    base = f"http://{host}:{port}"
    results = {"setup": {"host": host, "port": port, "protocol": protocol,
                         "clients": 2, "samples_per_size": samples}, "sizes": {}}
    async with aiohttp.ClientSession() as s:
        a, b = unique_users("lat", 2)
        ta, tb = await register_and_login(s, a, base), await register_and_login(s, b, base)
        ca = await make_client(protocol, a, ta, s, host=host, port=port)
        cb = await make_client(protocol, b, tb, s, host=host, port=port)
        await asyncio.sleep(0.3)
        for size in SIZES:
            for i in range(5):                                  # warm-up, not recorded
                await send_and_wait(ca, cb, b, payload(size, f"warm{size}-{i}"))
            lat, lost = [], 0
            for i in range(samples):
                ms = await send_and_wait(ca, cb, b, payload(size, f"s{size}-{i}"))
                lat.append(ms) if ms is not None else None
                lost += ms is None
                await asyncio.sleep(0.01)
            results["sizes"][str(size)] = {**summarize(lat), "lost": lost, "raw_ms": lat}
            print(f"size {size:>5} B: {summarize(lat)}  lost={lost}")
        await ca.close(); await cb.close()
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default=cfg.HOST)
    p.add_argument("--port", type=int, default=cfg.PORT)
    p.add_argument("--samples", type=int, default=100)
    p.add_argument("--protocol", choices=["ws", "http"], default="ws")
    p.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "results", "latency.json"))
    a = p.parse_args()
    res = asyncio.run(main(a.host, a.port, a.samples, a.protocol))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=2)
    print("saved", a.out)
