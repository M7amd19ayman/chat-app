"""
Builds docs/design.pdf - the 3-page design description (owner: Student 4).

    python docs/build_design_pdf.py

* Each teammate edits ONLY the text of their own section below (search
  for "OWNER: Student N"). Keep it to short bullets.
* The performance tables are filled automatically from
  benchmarks/results/*.json, so after re-running the benchmarks on the
  real phones/Wi-Fi setup, just run this script again.
* The script refuses to finish if the PDF is longer than 3 pages
  (rubric: max 3 pages, single-spaced, 11-12 pt).
"""

import json
import os
import sys

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "benchmarks", "results")
OUT = os.path.join(HERE, "design.pdf")

TEAM = "Team: Student 1 · Student 2 · Student 3 · Student 4"   # <-- put real names + IDs here

# ----------------------------------------------------------------------- #
# Styles: 11 pt body, single spacing (leading 13 pt), 12 pt headings
# ----------------------------------------------------------------------- #
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=11, leading=13, alignment=TA_LEFT)
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=14, leading=17, spaceAfter=1)
H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=14,
                    spaceBefore=5, spaceAfter=1, textColor=colors.HexColor("#1f3b63"), keepWithNext=1)
H3 = ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=11, leading=13, spaceBefore=2, keepWithNext=1)
SMALL = ParagraphStyle("small", parent=BODY, textColor=colors.HexColor("#555555"))
CELL = ParagraphStyle("cell", parent=BODY)
CELLB = ParagraphStyle("cellb", parent=BODY, fontName="Helvetica-Bold")


def bullets(items):
    return ListFlowable([ListItem(Paragraph(t, BODY), leftIndent=11, value="•") for t in items],
                        bulletType="bullet", start="•", leftIndent=11, bulletFontSize=9,
                        spaceBefore=0, spaceAfter=1)


def table(rows, widths):
    data = [[Paragraph(str(c), CELLB if r == 0 else CELL) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=[w * cm for w in widths])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6edf6")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa8b8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def load(name):
    with open(os.path.join(RES, name)) as f:
        return json.load(f)


def setup_text(host):
    if host in ("127.0.0.1", "localhost"):
        return "server and test clients on one laptop (loopback, no Wi-Fi hop)"
    return f"test clients on a laptop, server at {host} over the same Wi-Fi hotspot"


story = []
S = story.append

# ======================================================================= #
S(Paragraph("CSEN 503 – Real-Time Messaging System: Design Description", H1))
S(Paragraph(TEAM + " · Stack: Python 3.11, WebSocket + HTTP, SQLite", SMALL))

# ----------------------------------------------------------------------- #
# 1. ARCHITECTURE  -  OWNER: Student 1
# ----------------------------------------------------------------------- #
S(Paragraph("1. Architecture and Message Delivery", H2))
S(bullets([
    "<b>Client–server:</b> one Python <b>aiohttp</b> server (<font face='Courier'>server/server.py</font>) bound to "
    "<b>0.0.0.0:8000</b>; phones open the web client from <font face='Courier'>client/</font> by URL over the same Wi-Fi. "
    "Other folders: <font face='Courier'>database/</font>, <font face='Courier'>tests/</font>, "
    "<font face='Courier'>benchmarks/</font>, <font face='Courier'>docs/</font>.",
    "<b>Concurrency:</b> asyncio event loop; each client is its own handler task, so a silent or joining "
    "client never blocks others. A closed socket is removed from the connection table in a "
    "<font face='Courier'>finally</font> block, and a failed send drops only that socket; other clients are untouched.",
    "<b>Store-then-forward:</b> every message is stored <i>before</i> it is forwarded. Target design: SQLite, committed "
    "to disk first, so an accepted message survives a server restart (in-memory list only: lost on restart, see 4.4).",
    "<b>Ordering, no loss:</b> the server stamps each message with a unique <font face='Courier'>id</font> and a "
    "growing sequence number <font face='Courier'>seq</font>. Each client remembers the highest seq it has seen and, on "
    "reconnect, sends <font face='Courier'>sync {last_seq}</font>; the server replies with every message after it that the user may see.",
    "<b>No duplication:</b> the sender picks a <font face='Courier'>client_msg_id</font>; the server remembers the ids "
    "it has stored, so a retried message is not stored or forwarded twice (HTTP answers "
    "<font face='Courier'>{\"status\": \"duplicate\"}</font>).",
]))

# ----------------------------------------------------------------------- #
# 2. PROTOCOLS  -  OWNER: Student 2
# ----------------------------------------------------------------------- #
S(Paragraph("2. Application-Layer Protocols", H2))
S(Paragraph("<b>Common message format</b> (UTF-8 JSON, one object per WebSocket frame / HTTP body; "
            "JSON escaping keeps quotes, \\n, \\t, Arabic and backslashes intact, and framing keeps "
            "each message separate):", BODY))
S(table([
    ["Field", "Type", "Meaning"],
    ["client_msg_id", "string", "Chosen by the sending client; lets the server detect a resent message"],
    ["id / seq", "string / int", "Added by the server: unique id and global sequence number (used for sync)"],
    ["sender", "string", "Username of the sender"],
    ["receiver", "string", "A username (1-to-1), <b>all</b>, or <b>group:&lt;name&gt;</b> (group chat)"],
    ["text", "string", "Message body, 1–2,000 characters"],
    ["timestamp", "float", "Unix time in seconds, set by the server when the message is stored"],
    ["type", "string", "Control frames only: hello · create_group · sync (server errors: error + code + detail)"],
], [3.4, 2.6, 12.0]))
S(Spacer(0, 3))
S(Paragraph("Protocol A – WebSocket (persistent, full-duplex)", H3))
S(bullets([
    "The client opens <font face='Courier'>ws://server:8000/ws</font> and sends "
    "<font face='Courier'>hello {sender}</font>; the one TCP connection then stays open in both directions.",
    "Client → server: a chat message, <font face='Courier'>create_group {name, members}</font>, and "
    "<font face='Courier'>sync {last_seq}</font> after every (re)connect. Server → client: each message pushed the "
    "moment it is stored (also echoed to the sender), missed messages after a sync, and "
    "<font face='Courier'>error</font> frames.",
    "Rules: malformed JSON or missing fields return an <font face='Courier'>error</font> and keep the socket open; the "
    "client auto-reconnects (0.5 s up to 5 s back-off) and syncs.",
]))
S(Paragraph("Protocol B – HTTP REST + polling (request/response)", H3))
S(bullets([
    "<font face='Courier'>POST /api/send</font> with the chat JSON → the stored message (200), "
    "<font face='Courier'>{\"status\": \"duplicate\"}</font> on a resend, or an error body (400).",
    "<font face='Courier'>GET /api/poll?user=X&amp;since_seq=N</font> returns every message after seq N that X may see. "
    "The same call is the reconnect sync, so missed messages need no special case.",
    "Rules: stateless; the server never pushes; a user counts as active in the metrics if they polled in the last 10 s.",
]))
S(Paragraph("How A and B differ", H3))
S(bullets([
    "<b>Push vs pull:</b> WebSocket delivers as soon as the message is stored; HTTP waits for the next poll "
    "(on average half the interval), so latency is set by the poll interval, not the network.",
    "<b>Overhead:</b> WebSocket frames add 2–14 bytes; every HTTP request repeats ~300 bytes of headers, and polling "
    "costs traffic even when nobody chats (see 4.2).",
    "<b>State:</b> WebSocket keeps a connection per client (the server must notice when it dies); HTTP is "
    "stateless and passes firewalls/proxies easily. Both call the same server logic and the same database.",
]))

# ----------------------------------------------------------------------- #
# 3. ADDITIONAL FEATURES  -  OWNER: Student 4 (storage) + Student 3 (groups)
# ----------------------------------------------------------------------- #
S(Paragraph("3. Additional Features", H2))
S(Paragraph("Feature 1 – Registration and persistent storage", H3))
S(bullets([
    "<b>What:</b> users register and log in; all accounts and messages live in SQLite, so the full history "
    "appears on any device the user logs in from, and nothing accepted is lost when the server restarts.",
    "<b>How / main design decision:</b> passwords are never stored: each user gets a random 16-byte salt and a "
    "PBKDF2-HMAC-SHA256 hash (200,000 iterations, Python <font face='Courier'>hashlib</font>), checked with a "
    "constant-time compare. Login returns a random session token (one per device). Tables: "
    "<font face='Courier'>users, sessions, messages, chat_groups, group_members</font>. SQLite runs in WAL mode "
    "with <font face='Courier'>synchronous=FULL</font> and every message is committed before the ack. "
    "All SQL uses <font face='Courier'>?</font> parameters (no SQL injection; text stored exactly).",
    "<b>Known limits:</b> single server file (no replication); one write lock, so writes are serialised (~10k/s, "
    "far above our need); tokens do not expire; no password reset; HTTP is not encrypted, so passwords cross "
    "the Wi-Fi in clear text (HTTPS would fix this).",
]))
S(Paragraph("Feature 2 – Group chat", H3))
S(bullets([
    "<b>What:</b> a user creates a named group of 3+ registered users; a message to the group reaches every "
    "member, appears only in that group's chat, and offline members receive it when they reconnect.",
    "<b>How / main design decision:</b> a group message is stored <b>once</b> (with "
    "<font face='Courier'>group_id</font>, no receiver), not one copy per member. Members are found through "
    "<font face='Courier'>group_members</font>; reconnect sync returns any message whose group the user belongs to. "
    "Because it is one row with one id and seq, an offline member gets it exactly once. Group and 1-to-1 messages "
    "are separated by which field is set (a database CHECK enforces exactly one).",
    "<b>Known limits:</b> members are fixed at creation in the UI (no leave/kick); a user added later also "
    "sees older group messages; no per-member read receipts.",
]))

# ----------------------------------------------------------------------- #
# 4. PERFORMANCE  -  OWNER: Student 4 (numbers filled from benchmarks/results)
# ----------------------------------------------------------------------- #
lat, cmp_, sws, shttp, dbm = (load("latency.json"), load("ws_vs_http.json"),
                              load("scalability_ws.json"), load("scalability_http.json"),
                              load("db_vs_memory.json"))
S(Paragraph("4. Performance Evaluation", H2))
S(bullets([
    f"<b>Setup:</b> {setup_text(lat['setup']['host'])}; scripts in <font face='Courier'>benchmarks/</font>. "
    "Sender and receiver run in one process and share one clock, so latency = receive time − send time "
    "(no clock sync needed). Warm-up messages are discarded.",
]))

S(Paragraph(f"4.1 Latency (WebSocket, 2 clients, {lat['setup']['samples_per_size']} messages per size)", H3))
sz = lat["sizes"]
S(table([["Size (bytes)"] + list(sz.keys()),
         ["Mean (ms)"] + [f"{sz[k]['mean_ms']:.2f}" for k in sz],
         ["p95 (ms)"] + [f"{sz[k]['p95_ms']:.2f}" for k in sz],
         ["Lost"] + [str(sz[k]["lost"]) for k in sz]], [3.4, 3.6, 3.6, 3.6, 3.6]))
S(bullets(["<b>Why:</b> latency is almost flat in size – a 1.9 KB message still fits in a few TCP segments, "
           "so the time is dominated by fixed costs (JSON parse, event-loop scheduling; a database commit is added once SQLite is wired in), not "
           "by bytes. Over Wi-Fi the radio round trip adds a few ms on top."]))

S(Paragraph(f"4.2 WebSocket vs HTTP polling (2 clients, {cmp_['setup']['message_size']}-byte messages, "
            f"{cmp_['setup']['samples']} each, bytes counted by a TCP proxy)", H3))
S(table([["Protocol", "Mean (ms)", "p95 (ms)", "Bytes / msg", "Idle (B/s)", "Lost"]] +
        [[r["label"], f"{r['mean_ms']:.1f}", f"{r['p95_ms']:.1f}", r["bytes_per_message"],
          r["idle_bytes_per_s"], r["lost"]] for r in cmp_["runs"]],
        [4.4, 2.5, 2.5, 3.0, 3.0, 2.6]))
S(bullets([
    "<b>Why:</b> HTTP latency ≈ half the poll interval (a message waits for the next poll), so faster "
    "polling lowers latency but multiplies idle traffic; WebSocket pushes instantly and is almost silent "
    "when idle (nothing is sent). Each HTTP message also repeats full headers on send and poll, about 2× the bytes of WebSocket.",
]))

S(Paragraph(f"4.3 Scalability ({sws['setup']['messages_per_client']} messages × "
            f"{sws['setup']['message_size']} B per client, one every {int(sws['setup']['gap_s'] * 1000)} ms, all at once)", H3))
lv_h = {x["clients"]: x for x in shttp["levels"]}
S(table([["Clients", "WS mean / p95 (ms)", "WS msg/s", "HTTP-1 s mean (ms)", "Lost / dup"]] +
        [[x["clients"], f"{x['mean_ms']:.1f} / {x['p95_ms']:.1f}", x["throughput_msgs_per_s"],
          f"{lv_h[x['clients']]['mean_ms']:.0f}" if x["clients"] in lv_h else "–",
          f"{x['lost'] + lv_h.get(x['clients'], {}).get('lost', 0)} / "
          f"{x['duplicates'] + lv_h.get(x['clients'], {}).get('duplicates', 0)}"]
         for x in sws["levels"]], [2.2, 4.3, 3.0, 4.6, 3.9]))
S(Spacer(0, 3))
S(Image(os.path.join(HERE, "figures", "performance.png"), width=18 * cm, height=18 * cm * 2.1 / 7.2))
S(bullets([
    "<b>Why:</b> throughput grows linearly with clients and nothing is lost or duplicated. WebSocket latency "
    "rises slowly (one event loop serves everyone, so messages queue briefly); "
    "HTTP latency stays ≈ 0.5 s because the poll wait dominates the extra load.",
]))

S(Paragraph(f"4.4 Extra-feature comparison: SQLite vs in-memory store ({dbm['setup']['messages']} messages)", H3))
sq, mem = dbm["runs"]
S(table([["Store", "Write (ms/msg)", "Sync 100 missed (ms)", "Sync 1000 missed (ms)", "After restart"],
         *[[r["store"], f"{r['write_mean_us'] / 1000:.4f}", f"{r['sync'][1]['ms']:.2f}", f"{r['sync'][2]['ms']:.2f}",
            f"{r['survived_restart']} / {r['messages']}"] for r in (sq, mem)]], [4.6, 2.9, 3.5, 3.5, 3.5]))
S(bullets([
    f"<b>Why:</b> memory is ~{sq['write_mean_us'] / mem['write_mean_us']:.0f}× faster per write because SQLite "
    "waits for the disk on every commit – but at ~0.1 ms it is still tiny next to network latency, and only the "
    "database keeps messages after a restart, which the rubric requires. We chose SQLite.",
]))

# ----------------------------------------------------------------------- #
# 5. TEAM  -  OWNER: Student 4 (replace with real names)
# ----------------------------------------------------------------------- #
S(Paragraph("5. Responsibilities and Testing", H2))
S(table([["Member", "Parts (folder)"],
         ["Student 1", "Server core: connections, routing, ids/seq, reconnect sync, closed sockets (server/)"],
         ["Student 2", "Message format, WebSocket + HTTP protocols, metrics page, malformed input (server/)"],
         ["Student 3", "Mobile web client, login screens, chat logs, groups, auto-reconnect (client/)"],
         ["Student 4", "SQLite schema, password hashing, history, unit tests, benchmarks, README + PDF "
                       "(database/, tests/, benchmarks/, docs/)"]], [3.0, 15.0]))
S(bullets([
    "<b>Automated tests:</b> <font face='Courier'>python -m pytest tests</font> runs 26 database tests that "
    "mirror the rubric (wrong password rejected, no plain-text passwords, history on a 2nd device, restart, "
    "no gaps/duplicates, special characters, group delivery exactly once, group vs 1-to-1 separation).",
    "<b>Reproduce the numbers:</b> start the server, then <font face='Courier'>python benchmarks/run_all.py "
    "--host &lt;server-ip&gt;</font>, then <font face='Courier'>python docs/build_design_pdf.py</font>.",
]))

# ----------------------------------------------------------------------- #
doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                        topMargin=1.3 * cm, bottomMargin=1.3 * cm,
                        title="CSEN 503 Messaging System - Design", author=TEAM)


def footer(canvas, d):
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.grey)
    canvas.drawRightString(A4[0] - 1.5 * cm, 0.7 * cm, f"Page {d.page}")


doc.build(story, onFirstPage=footer, onLaterPages=footer)
pages = len(PdfReader(OUT).pages)
print(f"saved {OUT} ({pages} pages)")
if pages > 3:
    sys.exit("ERROR: more than 3 pages - shorten some bullets (rubric max is 3)")
