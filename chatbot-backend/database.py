"""Lớp làm việc với SQLite (dùng thư viện sqlite3 có sẵn của Python, viết SQL thuần).

Mọi câu lệnh đều dùng tham số `?` (không ghép chuỗi) để tránh SQL injection.
"""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# File database nằm cạnh main.py (đổi bằng biến môi trường DATABASE_PATH nếu muốn)
DB_PATH = os.getenv("DATABASE_PATH") or str(Path(__file__).resolve().parent / "chatbot.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id         TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_user ON conversations(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT    NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT    NOT NULL CHECK (role IN ('user', 'bot')),
    content         TEXT    NOT NULL,
    sources         TEXT,   -- danh sách nguồn tham khảo dạng JSON
    doc_scope       TEXT,   -- mã file PDF nếu câu này hỏi/đáp về 1 file
    created_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, id);
"""


@contextmanager
def db():
    """Mở 1 kết nối ngắn cho mỗi thao tác; tự commit, lỗi thì rollback, xong thì đóng."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # bắt buộc để ON DELETE CASCADE hoạt động
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db():
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
    with db() as conn:
        conn.executescript(SCHEMA)


def _dict(row):
    return dict(row) if row is not None else None


# ----------------------------------------------------------------- users
def create_user(username, display_name, password_hash):
    """Trả về user mới, hoặc None nếu tên đăng nhập đã tồn tại (không phân biệt hoa/thường)."""
    try:
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, display_name, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (username, display_name, password_hash, now_iso()),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _dict(row)
    except sqlite3.IntegrityError:
        return None


def get_user_by_username(username):
    with db() as conn:
        return _dict(conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone())


def get_user_by_id(user_id):
    with db() as conn:
        return _dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def update_display_name(user_id, display_name):
    with db() as conn:
        conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (display_name, user_id))
        return _dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def update_password(user_id, password_hash):
    """Đổi mật khẩu và tăng token_version để mọi token cũ hết hiệu lực."""
    with db() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
            (password_hash, user_id),
        )
        return _dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def delete_user(user_id):
    """Xóa tài khoản; các cuộc trò chuyện và tin nhắn bị xóa theo (ON DELETE CASCADE)."""
    with db() as conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


# --------------------------------------------------------- conversations
def create_conversation(user_id, title):
    conv_id = uuid.uuid4().hex
    now = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO conversations (id, user_id, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (conv_id, user_id, title, now, now),
        )
    return {"id": conv_id, "title": title, "updated_at": now}


def get_conversation(user_id, conv_id):
    """Chỉ trả về cuộc trò chuyện nếu nó thuộc về user_id."""
    with db() as conn:
        return _dict(
            conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations "
                "WHERE id = ? AND user_id = ?",
                (conv_id, user_id),
            ).fetchone()
        )


def list_conversations(user_id, limit=100):
    with db() as conn:
        rows = conn.execute(
            "SELECT id, title, updated_at FROM conversations "
            "WHERE user_id = ? ORDER BY updated_at DESC, rowid DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def delete_conversation(user_id, conv_id):
    with db() as conn:
        cur = conn.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?", (conv_id, user_id)
        )
        return cur.rowcount > 0


def delete_all_conversations(user_id):
    with db() as conn:
        cur = conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
        return cur.rowcount


# -------------------------------------------------------------- messages
def add_exchange(conv_id, user_text, bot_text, sources=None, doc_scope=None):
    """Lưu 1 lượt hỏi - đáp trong cùng 1 giao dịch và cập nhật thời gian cuộc trò chuyện."""
    now = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, sources, doc_scope, created_at) "
            "VALUES (?, 'user', ?, NULL, ?, ?)",
            (conv_id, user_text, doc_scope, now),
        )
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, sources, doc_scope, created_at) "
            "VALUES (?, 'bot', ?, ?, ?, ?)",
            (conv_id, bot_text, json.dumps(sources or [], ensure_ascii=False), doc_scope, now),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
    return now


def get_messages(conv_id):
    """Trả về tin nhắn theo đúng dạng frontend đang dùng: role / text / sources / docId."""
    with db() as conn:
        rows = conn.execute(
            "SELECT role, content, sources, doc_scope FROM messages "
            "WHERE conversation_id = ? ORDER BY id",
            (conv_id,),
        ).fetchall()
    out = []
    for r in rows:
        msg = {"role": r["role"], "text": r["content"], "docId": r["doc_scope"]}
        if r["sources"]:
            msg["sources"] = json.loads(r["sources"])
        out.append(msg)
    return out
