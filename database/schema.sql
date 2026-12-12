-- =====================================================================
-- CSEN 503 Messaging App - SQLite schema (owner: Student 4)
-- Run automatically by database/db.py the first time the server starts.
-- "IF NOT EXISTS" means it is safe to run again on every start.
-- =====================================================================

-- ---------------------------------------------------------------------
-- USERS: one row per registered account.
-- We NEVER store the password itself, only a salted PBKDF2 hash.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    username       TEXT PRIMARY KEY,          -- login name, unique
    password_hash  TEXT NOT NULL,             -- hex PBKDF2-SHA256 hash
    salt           TEXT NOT NULL,             -- hex random 16-byte salt
    created_at     REAL NOT NULL              -- unix time (seconds)
);

-- ---------------------------------------------------------------------
-- SESSIONS: a random token handed out at login. The client sends it
-- back with every WebSocket hello / HTTP request so the server knows
-- who it is without asking for the password again.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT PRIMARY KEY,
    username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    created_at  REAL NOT NULL
);

-- ---------------------------------------------------------------------
-- GROUPS + GROUP_MEMBERS: a group is a name plus a list of members.
-- ("groups" is a reserved word in some SQL versions, so we use chat_groups)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chat_groups (
    group_id    TEXT PRIMARY KEY,             -- uuid string
    name        TEXT NOT NULL,
    created_by  TEXT NOT NULL REFERENCES users(username),
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    group_id  TEXT NOT NULL REFERENCES chat_groups(group_id) ON DELETE CASCADE,
    username  TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    PRIMARY KEY (group_id, username)          -- a user is in a group once
);

-- ---------------------------------------------------------------------
-- MESSAGES: every accepted message, one row each.
--   seq      = global sequence number given by SQLite (1, 2, 3, ...).
--              It only ever grows, so "give me everything after seq N"
--              is exactly the list of messages a client missed.
--   id       = unique id chosen by the sender (uuid). UNIQUE stops the
--              same message being stored twice if a client retries.
--   receiver = username for one-to-one messages, NULL for group messages
--   group_id = group for group messages, NULL for one-to-one messages
-- A group message is stored ONCE (not one copy per member); members find
-- it through group_members.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    id         TEXT NOT NULL UNIQUE,
    sender     TEXT NOT NULL REFERENCES users(username),
    receiver   TEXT REFERENCES users(username),
    group_id   TEXT REFERENCES chat_groups(group_id),
    text       TEXT NOT NULL,
    timestamp  REAL NOT NULL,
    -- exactly one of receiver / group_id must be set
    CHECK ((receiver IS NULL) <> (group_id IS NULL))
);

-- Indexes make "my messages after seq N" fast even with many rows.
CREATE INDEX IF NOT EXISTS idx_messages_receiver ON messages(receiver, seq);
CREATE INDEX IF NOT EXISTS idx_messages_sender   ON messages(sender, seq);
CREATE INDEX IF NOT EXISTS idx_messages_group    ON messages(group_id, seq);
CREATE INDEX IF NOT EXISTS idx_members_user      ON group_members(username);
