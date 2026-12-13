"""
=====================================================================
 BENCHMARK CONFIG  (owner: Student 4)
 This is the ONLY file you need to edit to point the benchmarks at the
 team's real server. Everything protocol-specific lives here, so if
 Student 2 names a field or URL differently, change it here once.
=====================================================================
"""

import time
import uuid

# ---- Where is the server? -------------------------------------------
# Same laptop:        "127.0.0.1"
# Over Wi-Fi (real):  the server laptop's IP, e.g. "192.168.43.10"
HOST = "127.0.0.1"
PORT = 8000                 # server/server.py listens on 8000

BASE_URL = f"http://{HOST}:{PORT}"
WS_URL = f"ws://{HOST}:{PORT}/ws"

# ---- HTTP endpoints (Student 2's REST API) ---------------------------
# Matches server/server.py in the team repo. There is no login endpoint yet:
# a WebSocket client just sends {"type":"hello","sender":name} after connecting.
REGISTER_PATH =  "/api/register" 
LOGIN_PATH = "/api/login"
SEND_PATH = "/api/send"                # POST {"sender","receiver","text","client_msg_id"}
POLL_PATH = "/api/poll"                # GET ?user=<name>&since_seq=<n> -> [ {msg}, ... ]

# How often the HTTP client polls for new messages (seconds).
# Must match what Student 3's web client uses for a fair comparison.
POLL_INTERVALS = [0.25, 1.0]

BENCH_PASSWORD = "bench-pass-123"


# ---- Message format (Student 2's JSON format) ------------------------
def make_message(sender: str, receiver: str, text: str) -> dict:
    """The JSON object a client sends for one chat message."""
    return {
        "sender": sender,
        "receiver": receiver,
        "text": text,
        "client_msg_id": str(uuid.uuid4()),
    }

def ws_url_for(token: str) -> str:
    """WebSocket address (no token yet; identity is sent with a hello frame)."""
    return WS_URL


def hello_frame(username: str) -> dict:
    """First frame a WebSocket client sends: log in (the benchmark users are registered first)."""
    return {"type": "login", "username": username, "password": BENCH_PASSWORD}


def auth_headers(token: str) -> dict:
    """No authentication on the server yet. Put 'Authorization' here when it exists."""
    return {}


def is_chat_message(obj: dict) -> bool:
    """Is this incoming WebSocket frame a chat message (not an error)?"""
    return isinstance(obj, dict) and obj.get("type") != "error" and "text" in obj and "seq" in obj


def extract_messages(poll_response) -> list[dict]:
    """The poll endpoint returns a plain JSON list of messages."""
    return poll_response if isinstance(poll_response, list) else []
