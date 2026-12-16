
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "powergame.db")

os.makedirs(DATA_DIR, exist_ok=True)


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    with get_connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT 'New chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (chat_id) REFERENCES chats(id)
                    ON DELETE CASCADE
            )
        """)


def create_chat():
    now = datetime.now().isoformat(timespec="seconds")

    with get_connection() as db:
        cursor = db.execute(
            "INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
            ("New chat", now, now)
        )
        return cursor.lastrowid


def get_chats():
    with get_connection() as db:
        rows = db.execute("""
            SELECT id, title, created_at, updated_at
            FROM chats
            ORDER BY updated_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def get_chat(chat_id):
    with get_connection() as db:
        row = db.execute(
            "SELECT * FROM chats WHERE id = ?",
            (chat_id,)
        ).fetchone()

        return dict(row) if row else None


def get_messages(chat_id):
    with get_connection() as db:
        rows = db.execute("""
            SELECT id, chat_id, role, content, created_at
            FROM messages
            WHERE chat_id = ?
            ORDER BY id ASC
        """, (chat_id,)).fetchall()

        return [dict(row) for row in rows]


def save_message(chat_id, role, content):
    now = datetime.now().isoformat(timespec="seconds")

    with get_connection() as db:
        db.execute("""
            INSERT INTO messages (chat_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
        """, (chat_id, role, content, now))

        db.execute("""
            UPDATE chats SET updated_at = ?
            WHERE id = ?
        """, (now, chat_id))


def update_chat_title(chat_id, title):
    now = datetime.now().isoformat(timespec="seconds")

    with get_connection() as db:
        db.execute("""
            UPDATE chats
            SET title = ?, updated_at = ?
            WHERE id = ?
        """, (title[:80], now, chat_id))


def delete_chat(chat_id):
    with get_connection() as db:
        db.execute(
            "DELETE FROM messages WHERE chat_id = ?",
            (chat_id,)
        )
        db.execute(
            "DELETE FROM chats WHERE id = ?",
            (chat_id,)
        )
