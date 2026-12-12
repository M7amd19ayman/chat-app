"""
Unit tests for the database layer (owner: Student 4).
Run from the repo root:   python -m pytest tests -v

Each test maps to something the TA checks in the grading rubric.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import Database  # noqa: E402


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test_chat.db")


@pytest.fixture
def db(db_path):
    d = Database(db_path)
    for u in ("alice", "bob", "carol", "dave"):
        d.register(u, "pass1234")
    yield d
    d.close()


# ---------------- Rubric: Registration check 1 ----------------
def test_register_and_login(db):
    assert db.login("alice", "pass1234") is not None


def test_wrong_password_rejected(db):
    assert db.login("alice", "WRONG") is None
    assert db.login("nobody", "pass1234") is None


def test_password_not_stored_in_plain_text(db):
    row = db.conn.execute("SELECT * FROM users WHERE username='alice'").fetchone()
    assert "pass1234" not in str(dict(row))
    assert len(row["password_hash"]) == 64          # sha256 hex


def test_same_password_different_hash(db):
    rows = db.conn.execute("SELECT password_hash FROM users").fetchall()
    assert len({r[0] for r in rows}) == 4           # salts make them differ


def test_duplicate_username_rejected(db):
    with pytest.raises(ValueError):
        db.register("alice", "other")


def test_invalid_registration(db):
    with pytest.raises(ValueError):
        db.register("a", "pass1234")                # name too short
    with pytest.raises(ValueError):
        db.register("eve", "12")                    # password too short


def test_token_identifies_user(db):
    token = db.login("bob", "pass1234")
    assert db.user_from_token(token) == "bob"
    db.logout(token)
    assert db.user_from_token(token) is None


# ---------------- Rubric: Registration check 2 (second device) ----------------
def test_full_history_on_second_device(db):
    for i in range(1, 6):
        db.save_message({"sender": "alice", "receiver": "bob", "text": f"msg {i}"})
    t1, t2 = db.login("bob", "pass1234"), db.login("bob", "pass1234")
    assert t1 != t2                                  # two devices, two sessions
    texts = [m["text"] for m in db.history("bob")]
    assert texts == [f"msg {i}" for i in range(1, 6)]


# ---------------- Rubric: Registration check 3 (server restart) ----------------
def test_messages_survive_restart(db_path):
    d = Database(db_path)
    d.register("alice", "pass1234")
    d.register("bob", "pass1234")
    for i in range(50):
        d.save_message({"sender": "alice", "receiver": "bob", "text": str(i)})
    d.close()                                        # "server process stops"
    d2 = Database(db_path)                           # "server restarts"
    assert [m["text"] for m in d2.history("bob")] == [str(i) for i in range(50)]
    assert d2.login("alice", "pass1234")             # accounts survive too
    d2.close()


# ---------------- Rubric: No loss / no duplication ----------------
def test_sequence_numbers_have_no_gaps(db):
    seqs = [db.save_message({"sender": "alice", "receiver": "bob", "text": str(i)})["seq"]
            for i in range(20)]
    assert seqs == list(range(seqs[0], seqs[0] + 20))


def test_resent_message_not_duplicated(db):
    m = {"id": "fixed-id-1", "sender": "alice", "receiver": "bob", "text": "hello"}
    first = db.save_message(m)
    again = db.save_message(m)                       # client retried
    assert first["duplicate"] is False and again["duplicate"] is True
    assert again["seq"] == first["seq"]
    assert db.count_messages() == 1


def test_reconnect_sync_returns_only_missed(db):
    for i in range(1, 4):
        db.save_message({"sender": "alice", "receiver": "bob", "text": f"before {i}"})
    last_seen = db.last_seq()                        # bob goes offline here
    for i in range(1, 4):
        db.save_message({"sender": "alice", "receiver": "bob", "text": f"missed {i}"})
    missed = db.messages_since("bob", last_seen)
    assert [m["text"] for m in missed] == ["missed 1", "missed 2", "missed 3"]


# ---------------- Rubric: Correct encapsulation ----------------
def test_special_characters_stored_exactly(db):
    nasty = 'مرحبا "quotes" {braces} | pipe \\ backslash \\n \\t literal\nreal newline\ttab \'; DROP TABLE users;--'
    db.save_message({"sender": "alice", "receiver": "bob", "text": nasty})
    assert db.history("bob")[-1]["text"] == nasty
    assert db.user_exists("alice")                   # SQL injection did nothing


# ---------------- Rubric: Separate chat logs ----------------
def test_conversation_only_contains_that_pair(db):
    db.save_message({"sender": "alice", "receiver": "bob", "text": "a->b"})
    db.save_message({"sender": "bob", "receiver": "alice", "text": "b->a"})
    db.save_message({"sender": "alice", "receiver": "carol", "text": "a->c"})
    assert [m["text"] for m in db.conversation("alice", "bob")] == ["a->b", "b->a"]
    assert "a->b" not in [m["text"] for m in db.history("carol")]


# ---------------- Rubric: Group chat checks 1-3 ----------------
def test_group_message_reaches_every_member(db):
    gid = db.create_group("team", "alice", ["bob", "carol"])
    stored = db.save_message({"sender": "alice", "group_id": gid, "text": "hi all"})
    assert sorted(db.recipients_of(stored)) == ["bob", "carol"]
    for u in ("alice", "bob", "carol"):
        assert "hi all" in [m["text"] for m in db.history(u)]
    assert "hi all" not in [m["text"] for m in db.history("dave")]   # not a member


def test_offline_member_gets_missed_group_messages_once(db):
    gid = db.create_group("team", "alice", ["bob", "carol"])
    last_seen = db.last_seq()                        # carol goes offline
    for i in range(3):
        db.save_message({"id": f"g{i}", "sender": "alice", "group_id": gid, "text": f"g{i}"})
        db.save_message({"id": f"g{i}", "sender": "alice", "group_id": gid, "text": f"g{i}"})  # retry
    missed = [m["text"] for m in db.messages_since("carol", last_seen)]
    assert missed == ["g0", "g1", "g2"]              # all, each exactly once


def test_group_messages_not_in_one_to_one(db):
    gid = db.create_group("team", "alice", ["bob", "carol"])
    db.save_message({"sender": "alice", "group_id": gid, "text": "group only"})
    db.save_message({"sender": "alice", "receiver": "bob", "text": "private"})
    assert [m["text"] for m in db.conversation("alice", "bob")] == ["private"]
    assert [m["text"] for m in db.group_history(gid)] == ["group only"]


def test_group_with_unknown_user_rejected(db):
    with pytest.raises(ValueError):
        db.create_group("bad", "alice", ["ghost"])


def test_groups_for_user(db):
    gid = db.create_group("team", "alice", ["bob"])
    assert [g["group_id"] for g in db.groups_for_user("bob")] == [gid]
    assert db.groups_for_user("carol") == []


# ---------------- Malformed input ----------------
@pytest.mark.parametrize("bad", [
    {"sender": "alice", "receiver": "bob", "text": ""},
    {"sender": "alice", "receiver": "bob", "text": 123},
    {"sender": "alice", "text": "no receiver"},
    {"sender": "alice", "receiver": "bob", "group_id": "x", "text": "both"},
    {"sender": "alice", "receiver": "bob", "text": "x" * 10_001},
    {"sender": "alice", "receiver": "ghost", "text": "unknown receiver"},
    {"sender": "ghost", "receiver": "bob", "text": "unknown sender"},
])
def test_malformed_messages_rejected(db, bad):
    with pytest.raises(ValueError):
        db.save_message(bad)
