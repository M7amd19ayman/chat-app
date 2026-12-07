// Set to true ONLY after Student 4's server handles "register"/"login" and replies "auth_ok".
// Today's server would store an unknown "type" as an empty chat message.
const AUTH_ENABLED = false;

// ---------- STATE ----------
const $ = (id) => document.getElementById(id);
let me = null;
let creds = null;            // kept in memory so we can log in again after a reconnect
const contacts = new Set();  // usernames we can DM (learned from messages or typed in)
const groups = new Set();    // group names
let chats = {};              // key -> [messages].  key = "all" | "group:<name>" | username
let unread = {};
let active = null;
let lastSeq = 0;             // highest server seq received
const seen = new Set();      // message ids already shown (no duplicates)
const pending = {};          // sent but not yet confirmed by the server

// Fallback matters: crypto.randomUUID is missing on phones over plain http
const newId = () => (window.crypto && crypto.randomUUID) ? crypto.randomUUID()
  : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);

const label = (k) => k === "all" ? "Everyone" : k.startsWith("group:") ? k.slice(6) : k;

// The key of a chat is ALSO the "receiver" string the server expects.
function keyOf(m) {
  const r = m.receiver;
  if (r === "all" || r.startsWith("group:")) return r;
  return m.sender === me ? r : m.sender;      // DM: the "other person"
}

// ---------- JOIN / AUTH ----------
if (!AUTH_ENABLED) {                           // no passwords until the server supports them
  $("password").hidden = true;
  $("btn-register").hidden = true;
  $("btn-login").textContent = "Join";
}

function submitAuth(kind) {
  const username = $("username").value.trim();
  const password = $("password").value;
  if (!username || username.length > 20 || username === "all" || username.startsWith("group:")) {
    $("auth-error").textContent = "Pick another username"; return;
  }
  if (!AUTH_ENABLED) { me = username; enterApp(); identify(); return; }
  if (!password) { $("auth-error").textContent = "Fill both fields"; return; }
  creds = { username, password };
  transport.send({ type: kind, ...creds });
}
$("btn-login").onclick = () => submitAuth("login");
$("btn-register").onclick = () => submitAuth("register");

function enterApp() {
  $("auth").hidden = true; $("app").hidden = false;
  renderSidebar();
}

// Runs on EVERY (re)connect: tell the server who we are, then catch up.
function identify() {
  if (AUTH_ENABLED) { if (creds) transport.send({ type: "login", ...creds }); }
  else if (me) { transport.send({ type: "hello", sender: me }); startSession(); }
}
function startSession() {
  transport.send({ type: "sync", last_seq: lastSeq });         // ask for what we missed
  Object.values(pending).forEach((p) => transport.send(p));    // resend unconfirmed messages
}

// ---------- NETWORK EVENTS ----------
transport.onStatus = (s) => {
  const el = $("status");
  el.textContent = s;
  el.className = "status " + (s === "online" ? "on" : s === "connecting" ? "wait" : "off");
};
transport.onOpen = identify;

transport.onMessage = (m) => {
  if (m.type === "auth_ok") { me = m.username || creds.username; enterApp(); startSession(); return; }
  if (m.type === "auth_error") {
    creds = null; $("auth").hidden = false; $("app").hidden = true;
    $("auth-error").textContent = m.reason || "Login failed"; return;
  }
  if (m.id && m.seq !== undefined) addMessage(m);   // server chat messages have no "type" field
};

// ---------- MESSAGES ----------
function addMessage(m) {
  if (seen.has(m.id)) return;                 // already shown: skip duplicate
  seen.add(m.id);
  lastSeq = Math.max(lastSeq, m.seq);
  delete pending[m.client_msg_id];            // the server confirmed it

  const key = keyOf(m);
  if (key.startsWith("group:")) groups.add(key.slice(6));   // we learn about groups from messages
  else if (key !== "all") contacts.add(key);

  (chats[key] ||= []).push(m);
  if (key === active) renderMessages();
  else if (m.sender !== me) unread[key] = (unread[key] || 0) + 1;
  renderSidebar();
}

function sendCurrent(text) {
  if (!active || !text.trim()) return;
  const msg = { client_msg_id: newId(), sender: me, receiver: active, text };
  pending[msg.client_msg_id] = msg;           // stays here until the server echoes it back
  transport.send(msg);                        // if offline, startSession() resends it later
  renderMessages();
}

$("composer").onsubmit = (e) => {
  e.preventDefault();
  sendCurrent($("input").value);
  $("input").value = "";
};
// Desktop: Enter sends, Shift+Enter = new line.  Phone: Enter = new line, button sends.
const isTouch = matchMedia("(pointer: coarse)").matches;
$("input").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !isTouch) { e.preventDefault(); $("composer").requestSubmit(); }
};

// ---------- NEW CHAT / NEW GROUP ----------
$("btn-new-chat").onclick = () => {
  const name = (prompt("Username to chat with?") || "").trim();
  if (!name || name === me || name === "all" || name.startsWith("group:")) return;
  contacts.add(name);
  openChat(name);
};

$("btn-new-group").onclick = () => {
  const name = (prompt("Group name?") || "").trim();
  if (!name) return;
  if (groups.has(name)) { alert("That group name already exists"); return; }
  const list = prompt("Members (comma separated usernames):");
  if (!list) return;
  const members = list.split(",").map((s) => s.trim()).filter(Boolean);
  if (!transport.send({ type: "create_group", name, members })) { alert("You are offline"); return; }
  groups.add(name);
  openChat("group:" + name);
};

// ---------- RENDER (textContent only: never innerHTML with user text) ----------
function renderSidebar() {
  const rooms = $("room-list"); rooms.innerHTML = "";
  rooms.appendChild(item("all"));
  [...groups].sort().forEach((g) => rooms.appendChild(item("group:" + g)));
  const people = $("user-list"); people.innerHTML = "";
  [...contacts].sort().forEach((u) => people.appendChild(item(u)));
}

function item(key) {
  const li = document.createElement("li");
  if (key === active) li.className = "active";
  const name = document.createElement("span");
  name.textContent = label(key);
  li.appendChild(name);
  if (unread[key]) {
    const b = document.createElement("span"); b.className = "badge"; b.textContent = unread[key];
    li.appendChild(b);
  }
  li.onclick = () => openChat(key);
  return li;
}

function openChat(key) {
  active = key; unread[key] = 0;
  $("title").textContent = label(key);
  $("app").classList.add("in-chat");
  renderSidebar(); renderMessages();
}
$("btn-back").onclick = () => {
  active = null;
  $("app").classList.remove("in-chat");
  $("title").textContent = "Chats";
  renderSidebar();
};

function bubble(m, isPending) {
  const d = document.createElement("div");
  const mine = m.sender === me;
  d.className = "msg" + (mine ? " me" : "") + (isPending ? " pending" : "");
  if (!mine && active !== null && !(m.receiver === me)) {   // show sender in rooms
    const s = document.createElement("small"); s.textContent = m.sender; d.appendChild(s);
  }
  d.appendChild(document.createTextNode(m.text));           // exactly what was typed
  return d;
}

function renderMessages() {
  if (!active) return;
  const box = $("messages"); box.innerHTML = "";
  (chats[active] || []).forEach((m) => box.appendChild(bubble(m, false)));
  Object.values(pending)
    .filter((p) => p.receiver === active)
    .forEach((p) => box.appendChild(bubble(p, true)));      // faded = not confirmed yet
  box.scrollTop = box.scrollHeight;
}

// ---------- START ----------
transport.connect();
