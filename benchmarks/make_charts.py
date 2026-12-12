"""
Turn results/*.json into the charts used in docs/design.pdf (owner: Student 4).
Run after the benchmarks:  python benchmarks/make_charts.py
Writes docs/figures/performance.png
"""

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
OUT = os.path.join(HERE, "..", "docs", "figures")
os.makedirs(OUT, exist_ok=True)


def load(name):
    with open(os.path.join(RES, name)) as f:
        return json.load(f)


plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.1))

# (a) latency by message size (WebSocket)
lat = load("latency.json")["sizes"]
sizes = list(lat.keys())
axes[0].bar(sizes, [lat[s]["mean_ms"] for s in sizes], color="#3b6fb6", label="mean")
axes[0].plot(sizes, [lat[s]["p95_ms"] for s in sizes], "o-", color="#d9822b", ms=3, label="p95")
axes[0].set(title="(a) WS latency vs size", xlabel="message size (bytes)", ylabel="ms")
axes[0].legend(frameon=False)

# (b) WebSocket vs HTTP polling
runs = load("ws_vs_http.json")["runs"]
labels = [r["label"].replace("HTTP poll ", "HTTP\n") for r in runs]
axes[1].bar(labels, [r["mean_ms"] for r in runs], color=["#3b6fb6", "#d9822b", "#c0392b"])
axes[1].set_yscale("log")
axes[1].set(title="(b) mean latency (log scale)", ylabel="ms")
for i, r in enumerate(runs):
    axes[1].text(i, r["mean_ms"] * 1.15, f"{r['mean_ms']:.1f}", ha="center", fontsize=7)

# (c) scalability
for proto, color in (("ws", "#3b6fb6"), ("http", "#d9822b")):
    path = os.path.join(RES, f"scalability_{proto}.json")
    if os.path.exists(path):
        lv = load(f"scalability_{proto}.json")["levels"]
        name = "WebSocket" if proto == "ws" else "HTTP poll 1 s"
        axes[2].plot([x["clients"] for x in lv], [x["mean_ms"] for x in lv], "o-", ms=3,
                     color=color, label=name)
axes[2].set_xscale("log", base=2)
axes[2].set_xticks([2, 4, 8, 16, 32, 64], ["2", "4", "8", "16", "32", "64"])
axes[2].set_yscale("log")
axes[2].set(title="(c) latency vs clients", xlabel="concurrent clients", ylabel="mean ms")
axes[2].legend(frameon=False)

fig.tight_layout()
out = os.path.join(OUT, "performance.png")
fig.savefig(out, dpi=220)
print("saved", out)
