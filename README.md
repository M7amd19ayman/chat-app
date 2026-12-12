# CSEN 503 – Real-Time Messaging System

A client–server chat app for phones on the same Wi-Fi. Python server, mobile web client, two
application-layer protocols (**WebSocket** and **HTTP REST + polling**), and a **SQLite** database.

**Additional features:** (1) registration and persistent storage, (2) group chat.
**Design description (3 pages):** [`docs/design.pdf`](docs/design.pdf)

## Repository layout

| Folder | What it contains | Owner |
|---|---|---|
| `server/` | `server.py` (routing, ids/seq, sync), `protocol.py` (message format), `metrics.py` | Students 1 + 2 |
| `client/` | Mobile web client (HTML/CSS/JS): login, chats, groups, auto-reconnect | Student 3 |
| `database/` | SQLite schema, password hashing, users/messages/groups storage | Student 4 |
| `tests/` | Automated tests (`pytest`) | Student 4 |
| `benchmarks/` | Performance scripts (latency, WS vs HTTP, scalability, DB vs memory) | Student 4 |
| `docs/` | Design PDF, its build script, and charts | Student 4 (+ everyone's sections) |

## How to run

**1. Setup (once per laptop, Python 3.11 or 3.12)**
```bash
git clone <repo-url> && cd <repo>
python -m venv venv
# Windows: venv\Scripts\activate      macOS/Linux: source venv/bin/activate
pip install -r requirements.txt          # server libraries
pip install -r requirements-dev.txt      # tests, benchmarks, PDF tools
```

**2. Start the server**
```bash
python server/server.py        # run from the repo root (it serves client/ by relative path)
```
The server listens on `0.0.0.0:8000`.

**3. Connect the phones**
- Connect every phone and the laptop to the same hotspot.
- Find the laptop's IP address (`ipconfig` on Windows, `ifconfig` / `ip a` on macOS/Linux).
- On each phone, open `http://<laptop-ip>:8000`.
- Metrics page: `http://<laptop-ip>:8000/metrics` (raw numbers: `/metrics.json`)

**4. Run the tests**
```bash
python -m pytest tests -v
```

**5. Reproduce the performance numbers**
```bash
# with the server running (use the laptop IP to measure over Wi-Fi):
python benchmarks/run_all.py --host <server-ip> --port 8000
python docs/build_design_pdf.py        # rebuilds docs/design.pdf with the new numbers
```
The benchmark clients follow the protocol in `benchmarks/bench_config.py`; change that one file if the server's endpoints or message fields change.

## Database API (for the server code)

All SQL lives in `database/`. The server creates one `Database` object and calls it:

```python
from database import Database
db = Database("chat.db")

db.register(username, password)          # raises ValueError("Username already taken") etc.
token = db.login(username, password)     # token string, or None if wrong
user  = db.user_from_token(token)        # username, or None

stored = db.save_message(msg_dict)       # store BEFORE ack/forward; returns msg + "seq"
if not stored["duplicate"]:              # True = this id was already saved (client retry)
    for u in db.recipients_of(stored):   # receiver, or every group member except sender
        ...send to u's open connections...

db.messages_since(username, last_seq)    # reconnect sync: everything the client missed
db.history(username)                     # full history (login on a new device)
db.conversation(user_a, user_b)          # one-to-one chat log
db.create_group(name, creator, members)  # -> group_id
db.groups_for_user(username)             # groups + member lists
db.group_history(group_id)
db.list_users()
```

> **Integration note:** `server/server.py` currently keeps messages and groups in Python lists. To use
> the database, `save_message` replaces `stamp_message`, and the server's `all` / `group:<name>` receivers
> must be mapped to the database's `receiver` / `group_id` fields.

`save_message` expects `sender`, `text`, and exactly one of `receiver` / `group_id`; `id` and
`timestamp` are optional. Invalid input raises `ValueError`, which the server should turn into
an `error` reply instead of crashing.

## Message format

```json
{"id": "uuid", "seq": 42, "client_msg_id": "uuid", "sender": "ali",
 "receiver": "mona", "text": "hi", "timestamp": 1733838000.0}
```
The field meanings and protocol rules are in `docs/design.pdf`, section 2.
