import asyncio, json, os, sys, time, uuid
from aiohttp import web, WSMsgType

# The project root (the chat-app folder). Needed so "from database import ..." works
# when the server is started as:  python server/server.py
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(ROOT)

from protocol import ProtocolError, parse_json, validate_chat, require_str, make_error   # Student 2
from metrics import metrics                                                               # Student 2
from database import Database                                                             # Student 4

CLIENT_DIR = os.path.join(ROOT, "client")
DB_PATH = os.environ.get("CHAT_DB", os.path.join(ROOT, "chat.db"))
db = Database(DB_PATH)       # NEW: SQLite is now the single source of truth (users, groups, messages)

# ---------- live connection state (only sockets live in memory; everything else is in the DB) ----------
clients = {}        # ws -> username, or None until the client has logged in
tokens = {}         # ws -> session token, so we can log the session out when the socket closes

# The DB identifies groups by an id, but the client talks about "group:<name>".
group_ids = {}      # group name -> group_id
group_names = {}    # group_id -> group name

# The public room "Everyone" (the client's "all") is stored as a built-in group that every user
# joins. That way public messages get their sequence number from the same database as DMs/groups.
PUBLIC = "__all__"
public_gid = None


def ensure_public(creator):
    """Create the built-in public group once (the first user becomes its creator)."""
    global public_gid
    if public_gid is None:
        public_gid = db.create_group(PUBLIC, creator, [])
        group_ids[PUBLIC] = public_gid
        group_names[public_gid] = PUBLIC


def load_groups():
    """On startup: rebuild the name <-> id tables from the database."""
    global public_gid
    users = db.list_users()
    for u in users:
        for g in db.groups_for_user(u):
            group_ids[g["name"]] = g["group_id"]
            group_names[g["group_id"]] = g["name"]
    public_gid = group_ids.get(PUBLIC)
    if users:
        ensure_public(users[0])
        for u in users:
            db.add_group_member(public_gid, u)      # everybody is always in the public room


def to_wire(row):
    """Turn a database row into the JSON the client expects (receiver = "all" | "group:<name>" | username)."""
    gid = row.get("group_id")
    if gid:
        receiver = "all" if gid == public_gid else "group:" + group_names.get(gid, "?")
    else:
        receiver = row["receiver"]
    return {
        "id": row["id"],
        "seq": row["seq"],                 # given by SQLite: 1, 2, 3, ... never repeats
        "client_msg_id": row["id"],        # the client's own id is the message id -> client can clear "pending"
        "sender": row["sender"],
        "receiver": receiver,
        "text": row["text"],
        "timestamp": row["timestamp"],
    }


async def send_row(ws, row):
    data = json.dumps(to_wire(row))
    await ws.send_str(data)
    metrics.record_out(len(data.encode()))           # Student 2: bytes sent


async def deliver(stored):
    """Send a stored message to every ONLINE user who may see it (+ the sender's own devices).
    Offline users get it later through "sync". A dead socket never blocks the others."""
    targets = set(db.recipients_of(stored)) | {stored["sender"]}
    for ws, name in list(clients.items()):
        if name in targets:
            try:
                await send_row(ws, stored)
            except Exception:
                clients.pop(ws, None)


async def process_chat(sender, receiver, text, cid):
    """SHARED LOGIC (Student 2): used by BOTH WebSocket and HTTP.
    Resolves the receiver, stores the message in the DB (which stamps seq and blocks duplicates),
    and delivers it live. Returns (stored_message, is_new). Raises ValueError with a readable reason."""
    cid = str(cid) if cid else str(uuid.uuid4())
    if len(cid) > 100:
        raise ValueError("client_msg_id too long")
    msg = {"id": cid, "sender": sender, "text": text}
    if receiver == "all":
        msg["group_id"] = public_gid
    elif receiver.startswith("group:"):
        gid = group_ids.get(receiver[6:])
        if gid is None:
            raise ValueError("Unknown group")
        if not db.is_member(gid, sender):
            raise ValueError("You are not a member of this group")
        msg["group_id"] = gid
    else:
        msg["receiver"] = receiver
    stored = db.save_message(msg)            # written to disk BEFORE we forward it -> no loss on restart
    if stored["duplicate"]:
        if stored["sender"] != sender:       # someone reusing another user's message id
            raise ValueError("Message id already used")
        return stored, False                 # same client retrying: already stored, do not forward again
    metrics.record_message()
    await deliver(stored)
    return stored, True


async def do_register(username, password):
    """Create the account (passwords are hashed by Student 4's code) and add it to the public room."""
    if username.lower() in ("all", PUBLIC):
        raise ValueError("Pick another username")
    await asyncio.to_thread(db.register, username, password)    # hashing is slow: keep it off the event loop
    ensure_public(username)
    db.add_group_member(public_gid, username)


async def index(request):
    return web.FileResponse(os.path.join(CLIENT_DIR, "index.html"))


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=4)
    await ws.prepare(request)
    clients[ws] = None                         # not logged in yet
    metrics.ws_connections += 1                # Student 2: metrics
    print("client connected, total:", len(clients))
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
            user = clients[ws]

            if kind in ("register", "login"):
                # NEW: accounts. Client sends {type, username, password}; we answer auth_ok / auth_error.
                username = str(data.get("username", "")).strip()
                password = str(data.get("password", ""))
                try:
                    if kind == "register":
                        await do_register(username, password)
                    token = await asyncio.to_thread(db.login, username, password)
                except ValueError as e:
                    await ws.send_str(json.dumps({"type": "auth_error", "reason": str(e)}))
                    continue
                if token is None:
                    await ws.send_str(json.dumps({"type": "auth_error", "reason": "Wrong username or password"}))
                    continue
                old = tokens.pop(ws, None)
                if old:
                    db.logout(old)                    # re-login on the same socket
                clients[ws] = username
                tokens[ws] = token
                await ws.send_str(json.dumps({"type": "auth_ok", "username": username}))
                continue

            if user is None:                          # everything below needs a logged-in user
                await ws.send_str(json.dumps({"type": "auth_error", "reason": "Please log in first"}))
                continue

            if kind == "create_group":
                name = str(data.get("name", "")).strip()
                members = data.get("members", [])
                if not name or len(name) > 30 or name.lower() in ("all", PUBLIC) or name.startswith("group:"):
                    reason = "Invalid group name"
                elif name in group_ids:
                    reason = "Group name already exists"
                elif not isinstance(members, list):
                    reason = "members must be a list"
                else:
                    reason = None
                if reason is None:
                    try:
                        gid = db.create_group(name, user, [str(x).strip() for x in members])
                    except ValueError as e:           # e.g. "Unknown users: ..."
                        reason = str(e)
                if reason:
                    metrics.errors += 1
                    await ws.send_str(json.dumps({"type": "error", "code": "bad_group", "detail": reason}))
                    continue
                group_ids[name] = gid
                group_names[gid] = name
                await ws.send_str(json.dumps({"type": "group_ok", "name": name}))

            elif kind == "sync":
                # Reconnect sync: everything with seq > last_seq that this user may see, straight from the DB
                try:
                    last = int(data.get("last_seq", 0))
                except (TypeError, ValueError):
                    last = 0                   # bad value -> treat as a new client (full history)
                for row in db.messages_since(user, last, limit=1_000_000):
                    await send_row(ws, row)

            else:
                try:
                    validate_chat(data)          # Student 2: receiver/text must be valid strings
                except ProtocolError as e:
                    metrics.errors += 1
                    await ws.send_str(json.dumps(make_error(e.code, e.detail)))
                    continue
                cid = data.get("client_msg_id")
                try:
                    # the sender is the logged-in user, never the name typed in the message (no spoofing)
                    stored, is_new = await process_chat(user, data["receiver"], data["text"], cid)
                except ValueError as e:
                    metrics.errors += 1
                    await ws.send_str(json.dumps({"type": "error", "code": "rejected",
                                                  "detail": str(e), "client_msg_id": cid}))
                    continue
                if not is_new:
                    await send_row(ws, stored)   # client retried: confirm again so it clears "pending"
    finally:
        clients.pop(ws, None)                  # runs when the socket closes, for any reason
        tok = tokens.pop(ws, None)
        if tok:
            db.logout(tok)                    # end this device's session
        metrics.ws_connections -= 1            # Student 2: always decremented, even on dead sockets
        print("client disconnected, total:", len(clients))
    return ws


# ---------- Student 2: Protocol 2 (HTTP REST + polling) and metrics ----------
async def http_register(request):
    """POST /api/register   body: {"username","password"}  (so scripts can create users)"""
    raw = await request.text()
    metrics.record_in(len(raw.encode()))
    try:
        data = parse_json(raw)
        username = require_str(data, "username").strip()
        password = require_str(data, "password")
        await do_register(username, password)
    except ProtocolError as e:
        metrics.errors += 1
        return web.json_response(make_error(e.code, e.detail), status=400)
    except ValueError as e:
        metrics.errors += 1
        return web.json_response({"type": "error", "code": "rejected", "detail": str(e)}, status=400)
    return web.json_response({"status": "ok", "username": username})

async def http_send(request):
    """POST /api/send   body: {"sender","receiver","text","client_msg_id"}
    NOTE: the sender must be a registered user, but HTTP does not check a password/token."""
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
    try:
        stored, is_new = await process_chat(sender, data["receiver"], data["text"], data.get("client_msg_id"))
    except ValueError as e:
        metrics.errors += 1
        return web.json_response({"type": "error", "code": "rejected", "detail": str(e)}, status=400)
    if not is_new:
        return web.json_response({"status": "duplicate"})
    return web.json_response(to_wire(stored))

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
    missed = [to_wire(r) for r in db.messages_since(user, since, limit=1_000_000)]
    body = json.dumps(missed)
    metrics.record_out(len(body.encode()))
    return web.Response(text=body, content_type="application/json")

async def metrics_json(request):
    return web.json_response(metrics.snapshot())

async def metrics_page(request):
    return web.FileResponse(os.path.join(os.path.dirname(__file__), "metrics.html"))

async def close_db(app):
    db.close()

app = web.Application()
app.add_routes([web.get("/", index), web.get("/ws", ws_handler),
                web.post("/api/register", http_register),
                web.post("/api/send", http_send), web.get("/api/poll", http_poll),     # Student 2: HTTP protocol
                web.get("/metrics", metrics_page), web.get("/metrics.json", metrics_json)])  # Student 2: metrics
app.router.add_static("/", CLIENT_DIR)         # serves app.js, style.css, transport.js
app.on_cleanup.append(close_db)

if __name__ == "__main__":
    load_groups()                              # rebuild group tables from the database
    web.run_app(app, host="0.0.0.0", port=8000)
