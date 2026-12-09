import json, time, uuid, os
from aiohttp import web, WSMsgType
from protocol import ProtocolError, parse_json, validate_chat, require_str, make_error   # Student 2
from metrics import metrics                                                               # Student 2

clients = {}             # CHANGED: ws -> username (was a set), so we know who each socket is
groups = {}              # NEW: group name -> set of member usernames (Student 4 swaps this for the DB)
messages = []            # every stored message, in order
seq_counter = 0          # last sequence number handed out
seen_client_ids = set()  # client_msg_ids already stored (blocks duplicates)

def stamp_message(sender, receiver, text, client_msg_id):   # CHANGED: added receiver
    """Create a message with a server-assigned unique ID and sequence number."""
    global seq_counter
    seq_counter += 1
    msg = {
        "id": str(uuid.uuid4()),
        "seq": seq_counter,
        "client_msg_id": client_msg_id,
        "sender": sender,
        "receiver": receiver,      # NEW: "all", a username, or "group:<name>"
        "text": text,
        "timestamp": time.time(),
    }
    messages.append(msg)
    return msg

def can_see(m, name):
    """NEW: decide whether the user called `name` is allowed to receive message m."""
    r = m["receiver"]
    if r == "all" or r == name or m["sender"] == name:
        return True
    if r.startswith("group:"):
        return name in groups.get(r[6:], set())
    return False

async def broadcast(msg):
    """Send msg only to users allowed to see it; a dead socket never blocks the others."""
    data = json.dumps(msg)
    for c, name in list(clients.items()):      # CHANGED: iterate the dict
        if not can_see(msg, name):             # NEW: routing by receiver
            continue
        try:
            await c.send_str(data)
            metrics.record_out(len(data.encode()))   # Student 2: bytes sent
        except Exception:
            clients.pop(c, None)               # CHANGED: dict instead of set

async def process_chat(sender, receiver, text, cid):
    """SHARED LOGIC (Student 2): used by BOTH WebSocket and HTTP.
    Blocks duplicates, stamps (id + seq), stores, and delivers live.
    Returns the stored message, or None if it was a duplicate."""
    if cid and cid in seen_client_ids:
        return None                      # duplicate resend: already stored
    if cid:
        seen_client_ids.add(cid)
    msg = stamp_message(sender, receiver, text, cid)
    metrics.record_message()
    await broadcast(msg)
    return msg

async def index(request):
    return web.FileResponse("client/index.html")

async def ws_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    clients[ws] = "anon"                       # CHANGED: username unknown until "hello"
    metrics.ws_connections += 1                # Student 2: metrics
    print("client connected, total:", len(clients))   # NEW: logging
    try:
        async for frame in ws:
            if frame.type != WSMsgType.TEXT:
                continue
            metrics.record_in(len(frame.data.encode()))      # Student 2: bytes received
            try:
                data = parse_json(frame.data)    # Student 2: validates JSON + object
            except ProtocolError as e:
                metrics.errors += 1
                await ws.send_str(json.dumps(make_error(e.code, e.detail)))   # tell the client, keep socket open
                continue

            kind = data.get("type")

            if kind == "hello":
                # NEW: the client announces who it is right after connecting/logging in
                clients[ws] = str(data.get("sender", "anon"))

            elif kind == "create_group":
                # NEW: minimal in-memory groups (Student 4 replaces with the database)
                name = str(data.get("name", "")).strip()
                members = data.get("members", [])
                if name and isinstance(members, list):
                    groups[name] = set(str(x) for x in members) | {clients[ws]}

            elif kind == "sync":
                # Reconnect sync: send what the client missed, but only what it may see
                try:
                    last = int(data.get("last_seq", 0))
                except (TypeError, ValueError):
                    last = 0                   # HARDENING: bad value -> treat as new client
                for m in messages:
                    if m["seq"] > last and can_see(m, clients[ws]):   # CHANGED: privacy check
                        await ws.send_str(json.dumps(m))

            else:
                try:
                    validate_chat(data)          # Student 2: receiver/text must be valid strings
                except ProtocolError as e:
                    metrics.errors += 1
                    await ws.send_str(json.dumps(make_error(e.code, e.detail)))
                    continue
                # trust the name from "hello" if we have it, else the field in the message
                sender = clients[ws] if clients[ws] != "anon" else str(data.get("sender", "anon"))
                await process_chat(sender, data["receiver"], data["text"], data.get("client_msg_id"))
    finally:
        clients.pop(ws, None)                  # CHANGED: runs when the socket closes
        metrics.ws_connections -= 1            # Student 2: always decremented, even on dead sockets
        print("client disconnected, total:", len(clients))   # NEW: logging
    return ws

# ---------- Student 2: Protocol 2 (HTTP REST + polling) and metrics ----------
async def http_send(request):
    """POST /api/send   body: {"sender","receiver","text","client_msg_id"}"""
    raw = await request.text()
    metrics.record_in(len(raw.encode()))
    try:
        data = parse_json(raw)
        validate_chat(data)
        sender = require_str(data, "sender")
    except ProtocolError as e:
        metrics.errors += 1
        return web.json_response(make_error(e.code, e.detail), status=400)
    metrics.http_last_seen[sender] = time.time()
    msg = await process_chat(sender, data["receiver"], data["text"], data.get("client_msg_id"))
    if msg is None:
        return web.json_response({"status": "duplicate"})
    return web.json_response(msg)

async def http_poll(request):
    """GET /api/poll?user=X&since_seq=N -> every message with seq > N that X may see"""
    user = request.query.get("user", "").strip()
    if not user:
        return web.json_response(make_error("missing_field", "user is required"), status=400)
    try:
        since = int(request.query.get("since_seq", "0"))
    except ValueError:
        return web.json_response(make_error("bad_param", "since_seq must be a number"), status=400)
    metrics.http_last_seen[user] = time.time()
    missed = [m for m in messages if m["seq"] > since and can_see(m, user)]
    body = json.dumps(missed)
    metrics.record_out(len(body.encode()))
    return web.Response(text=body, content_type="application/json")

async def metrics_json(request):
    return web.json_response(metrics.snapshot())

async def metrics_page(request):
    return web.FileResponse(os.path.join(os.path.dirname(__file__), "metrics.html"))

app = web.Application()
app.add_routes([web.get("/", index), web.get("/ws", ws_handler),
                web.post("/api/send", http_send), web.get("/api/poll", http_poll),     # Student 2: HTTP protocol
                web.get("/metrics", metrics_page), web.get("/metrics.json", metrics_json)])  # Student 2: metrics
app.router.add_static("/", "client")           # NEW: serves app.js, style.css, transport.js
web.run_app(app, host="0.0.0.0", port=8000)