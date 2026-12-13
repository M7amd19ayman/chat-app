# CSEN 503 - Real-Time Client-Server Messaging System

A real-time chat. One laptop runs the server and each phone uses the web client in its browser.
It supports accounts, one-to-one chat, a public room, group chat, history saved in SQLite, and a live metrics page.

## Application-layer protocols
- **WebSocket** (`/ws`): persistent connection, the server pushes messages.
- **HTTP REST + polling** (`/api/register`, `/api/send`, `/api/poll`): one request per action.

Message formats and a comparison are in [`docs/design.pdf`](docs/design.pdf).

## Folder structure
| Folder | Contents |
|---|---|
| `client/` | Web client (`index.html`, `app.js`, `transport.js`, `style.css`) |
| `server/` | `server.py` (routing, login flow), `protocol.py` (message validation), `metrics.py` and `metrics.html` (live metrics) |
| `database/` | `db.py`, `auth.py`, `schema.sql` (SQLite storage, password hashing) |
| `benchmarks/` | Performance measurements |
| `tests/` | Tests |
| `docs/` | Design document (`design.pdf`) |

## How to run (Windows)
1. Install Python 3.11 or newer.
2. In the project folder, create the environment and install the packages:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Start the server:
   ```
   python server/server.py
   ```
   It prints `Running on http://0.0.0.0:8000`. Leave it open.
4. Turn on **Settings > Network & internet > Mobile hotspot** and connect the phones to it.
5. On each phone open `http://192.168.137.1:8000` (run `ipconfig` if the address is different), tap **Register**, then chat.
6. Open `http://localhost:8000/metrics` on the laptop for the live server metrics.

To start with empty data, stop the server and delete `chat.db` (and `chat.db-wal`, `chat.db-shm`).
