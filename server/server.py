import json, time, uuid
from aiohttp import web, WSMsgType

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
        except Exception:
            clients.pop(c, None)               # CHANGED: dict instead of set

async def index(request):
    return web.FileResponse("client/index.html")

async def ws_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    clients[ws] = "anon"                       # CHANGED: username unknown until "hello"
    print("client connected, total:", len(clients))   # NEW: logging
    try:
        async for frame in ws:
            if frame.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(frame.data)
            except json.JSONDecodeError:
                continue  # ignore malformed input instead of crashing
            if not isinstance(data, dict):     # HARDENING: valid JSON but not an object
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
                cid = data.get("client_msg_id")
                if cid and cid in seen_client_ids:
                    continue  # duplicate resend: already stored
                if cid:
                    seen_client_ids.add(cid)
                # NEW: trust the name from "hello" if we have it, else the field in the message
                sender = clients[ws] if clients[ws] != "anon" else str(data.get("sender", "anon"))
                msg = stamp_message(sender,
                                    str(data.get("receiver", "all")),
                                    data.get("text", ""), cid)
                await broadcast(msg)
    finally:
        clients.pop(ws, None)                  # CHANGED: runs when the socket closes
        print("client disconnected, total:", len(clients))   # NEW: logging
    return ws

app = web.Application()
app.add_routes([web.get("/", index), web.get("/ws", ws_handler)])
app.router.add_static("/", "client")           # NEW: serves app.js, style.css, transport.js
web.run_app(app, host="0.0.0.0", port=8000)