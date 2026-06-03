import sqlite3
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_PATH = Path("data/chat_history.db")


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    # ── Users ─────────────────────────────────────────────────────────────
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    # ── Chats (now owned by a user) ────────────────────────────────────────
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
        """
    )

    # ── Papers ────────────────────────────────────────────────────────────
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS papers (
            id TEXT PRIMARY KEY,
            chat_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY(chat_id) REFERENCES chats(id)
        )
        """
    )

    # ── Messages ──────────────────────────────────────────────────────────
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            chat_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(chat_id) REFERENCES chats(id)
        )
        """
    )

    # Add user_id column to existing chats table if it doesn't exist (migration)
    try:
        cur.execute("ALTER TABLE chats ADD COLUMN user_id TEXT NOT NULL DEFAULT 'legacy'")
        conn.commit()
    except Exception:
        pass  # Column already exists

    conn.commit()
    conn.close()


# ── User CRUD ──────────────────────────────────────────────────────────────

def create_user(user_id: str, username: str, email: str, password_hash: str, created_at: str) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT INTO users (id, username, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, username, email, password_hash, created_at),
    )
    conn.commit()
    conn.close()


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute(
        "SELECT id, username, email, password_hash, created_at FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute(
        "SELECT id, username, email, password_hash, created_at FROM users WHERE email = ?",
        (email,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute(
        "SELECT id, username, email, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# ── Chat CRUD ─────────────────────────────────────────────────────────────

def create_chat(chat_id: str, user_id: str, title: str, created_at: str) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT INTO chats (id, user_id, title, created_at) VALUES (?, ?, ?, ?)",
        (chat_id, user_id, title, created_at),
    )
    conn.commit()
    conn.close()


def update_chat_title(chat_id: str, title: str) -> None:
    conn = get_conn()
    conn.execute(
        "UPDATE chats SET title = ? WHERE id = ?",
        (title, chat_id),
    )
    conn.commit()
    conn.close()


def list_chats(user_id: str) -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, user_id, title, created_at FROM chats WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_chat_owner(chat_id: str) -> Optional[str]:
    conn = get_conn()
    row = conn.execute("SELECT user_id FROM chats WHERE id = ?", (chat_id,)).fetchone()
    conn.close()
    return row["user_id"] if row else None


def delete_chat(chat_id: str) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
    conn.execute("DELETE FROM papers WHERE chat_id = ?", (chat_id,))
    conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    conn.commit()
    conn.close()


def delete_chat_messages(chat_id: str) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
    conn.commit()
    conn.close()


# ── Paper CRUD ────────────────────────────────────────────────────────────

def add_paper(paper_id: str, chat_id: str, filename: str, uploaded_at: str) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT INTO papers (id, chat_id, filename, uploaded_at) VALUES (?, ?, ?, ?)",
        (paper_id, chat_id, filename, uploaded_at),
    )
    conn.commit()
    conn.close()


def list_papers(chat_id: str) -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, chat_id, filename, uploaded_at FROM papers WHERE chat_id = ? ORDER BY uploaded_at ASC",
        (chat_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_paper(paper_id: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute(
        "SELECT id, chat_id, filename FROM papers WHERE id = ?",
        (paper_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_paper(paper_id: str) -> None:
    conn = get_conn()
    conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
    conn.commit()
    conn.close()


# ── Message CRUD ──────────────────────────────────────────────────────────

def add_message(message_id: str, chat_id: str, role: str, content: str, created_at: str) -> None:
    conn = get_conn()
    conn.execute(
        "INSERT INTO messages (id, chat_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
        (message_id, chat_id, role, content, created_at),
    )
    conn.commit()
    conn.close()


def list_messages(chat_id: str) -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, chat_id, role, content, created_at FROM messages WHERE chat_id = ? ORDER BY created_at ASC",
        (chat_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]