"""
Run every benchmark in order, then draw the charts (owner: Student 4).

    python benchmarks/run_all.py --host <server-ip> --port 8000

The server (python server/server.py) must already be running.
Takes about 5-6 minutes.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

p = argparse.ArgumentParser()
p.add_argument("--host", default="127.0.0.1")
p.add_argument("--port", default="8000")
p.add_argument("--samples", default="100")
a = p.parse_args()
net = ["--host", a.host, "--port", a.port]

steps = [
    ["latency.py", *net, "--samples", a.samples],
    ["ws_vs_http.py", *net, "--samples", a.samples],
    ["scalability.py", *net, "--protocol", "ws"],
    ["scalability.py", *net, "--protocol", "http", "--poll", "1.0"],
    ["db_vs_memory.py"],
    ["make_charts.py"],
]
for step in steps:
    print("\n=== running", " ".join(step), "===")
    subprocess.run([sys.executable, os.path.join(HERE, step[0]), *step[1:]], check=True, cwd=HERE)
print("\nAll done. Results in benchmarks/results/, chart in docs/figures/performance.png")
