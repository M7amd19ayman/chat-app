import json, time, uuid
from aiohttp import web, WSMsgType

clients = set()
messages = []            # every stored message, in order
seq_counter = 0          # last sequence number handed out
seen_client_ids = set()  # client_msg_ids already stored (blocks duplicates)

def stamp_message(sender, text, client_msg_id):
    """Create a message with a server-assigned unique ID and sequence number."""
    global seq_counter
    seq_counter += 1
    msg = {
        "id": str(uuid.uuid4()),
        "seq": seq_counter,
        "client_msg_id": client_msg_id,
        "sender": sender,
        "text": text,
        "timestamp": time.time(),
    }
    messages.append(msg)
    return msg

async def broadcast(msg):
    """Send to every client; a dead socket is removed and never blocks the others."""
    data = json.dumps(msg)
    for c in list(clients):
        try:
            await c.send_str(data)
        except Exception:
            clients.discard(c)

async def index(request):
    return web.FileResponse("client/index.html")

async def ws_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    clients.add(ws)
    try:
        async for frame in ws:
            if frame.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(frame.data)
            except json.JSONDecodeError:
                continue  # ignore malformed input instead of crashing

            if data.get("type") == "sync":
                # Reconnect sync: send everything the client has not seen yet
                last = int(data.get("last_seq", 0))
                for m in messages:
                    if m["seq"] > last:
                        await ws.send_str(json.dumps(m))
            else:
                cid = data.get("client_msg_id")
                if cid and cid in seen_client_ids:
                    continue  # duplicate resend: already stored
                if cid:
                    seen_client_ids.add(cid)
                msg = stamp_message(data.get("sender", "anon"),
                                    data.get("text", ""), cid)
                await broadcast(msg)
    finally:
        clients.discard(ws)  # runs when the socket closes for any reason
    return ws

app = web.Application()
app.add_routes([web.get("/", index), web.get("/ws", ws_handler)])
web.run_app(app, host="0.0.0.0", port=8000)