"""Message format + validation (Application layer, Student 2).

Client -> server chat message (JSON):
    {"client_msg_id", "sender", "receiver", "text"}
Server adds: id, seq, timestamp (see stamp_message in server.py).
Errors go back as: {"type": "error", "code": ..., "detail": ...}
"""
import json

MAX_TEXT = 2000


class ProtocolError(Exception):
    """Raised when a client sends a malformed message."""
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def parse_json(raw):
    """Raw text -> dict, or raise ProtocolError."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        raise ProtocolError("bad_json", "Message is not valid JSON")
    if not isinstance(data, dict):
        raise ProtocolError("bad_format", "Message must be a JSON object")
    return data


def require_str(data, field):
    """Field must exist and be a non-empty string."""
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ProtocolError("missing_field", f"'{field}' must be a non-empty string")
    return value


def validate_chat(data):
    """Check a chat message (receiver + text)."""
    require_str(data, "receiver")
    text = require_str(data, "text")
    if len(text) > MAX_TEXT:
        raise ProtocolError("too_long", f"text exceeds {MAX_TEXT} characters")
    return data


def make_error(code, detail):
    """Error reply sent back to the client."""
    return {"type": "error", "code": code, "detail": detail}
