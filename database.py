
import os
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "powergame.db")

os.makedirs(DATA_DIR, exist_ok=True)


# ============================================================
# TIME UTILITIES
# ============================================================

def now_utc():
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ============================================================
# DATABASE CONNECTION
# ============================================================

@contextmanager
def get_connection():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 30000")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# ============================================================
# DATABASE INITIALIZATION AND MIGRATIONS
# ============================================================

def init_db():

    with get_connection() as db:

        # ----------------------------------------------------
        # EXISTING TABLES — PRESERVED
        # ----------------------------------------------------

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

        # ----------------------------------------------------
        # TOPICS
        # ----------------------------------------------------

        db.execute("""
            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL UNIQUE,
                description TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_topics (
                chat_id INTEGER NOT NULL,
                topic_id INTEGER NOT NULL,
                relevance REAL DEFAULT 1.0,
                created_at TEXT NOT NULL,

                PRIMARY KEY (chat_id, topic_id),

                FOREIGN KEY (chat_id) REFERENCES chats(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (topic_id) REFERENCES topics(id)
                    ON DELETE CASCADE
            )
        """)

        # ----------------------------------------------------
        # LONG-TERM MEMORY
        # ----------------------------------------------------

        db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_type TEXT NOT NULL DEFAULT 'general',
                content TEXT NOT NULL,
                source_chat_id INTEGER,
                confidence REAL DEFAULT 1.0,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY (source_chat_id) REFERENCES chats(id)
                    ON DELETE SET NULL
            )
        """)

        # ----------------------------------------------------
        # PROJECTS
        # ----------------------------------------------------

        db.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT NOT NULL,
                completed_at TEXT,
                estimated_remaining_minutes INTEGER,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS project_chats (
                project_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,

                PRIMARY KEY (project_id, chat_id),

                FOREIGN KEY (project_id) REFERENCES projects(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (chat_id) REFERENCES chats(id)
                    ON DELETE CASCADE
            )
        """)

        # ----------------------------------------------------
        # PROJECT ACTIVITY AND MILESTONES
        # ----------------------------------------------------

        db.execute("""
            CREATE TABLE IF NOT EXISTS project_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                chat_id INTEGER,
                activity_type TEXT NOT NULL DEFAULT 'note',
                description TEXT NOT NULL,
                duration_minutes INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,

                FOREIGN KEY (project_id) REFERENCES projects(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (chat_id) REFERENCES chats(id)
                    ON DELETE SET NULL
            )
        """)

        # ----------------------------------------------------
        # ACTIVE WORK SESSIONS
        # ----------------------------------------------------

        db.execute("""
            CREATE TABLE IF NOT EXISTS work_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                chat_id INTEGER,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                notes TEXT DEFAULT '',

                FOREIGN KEY (project_id) REFERENCES projects(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (chat_id) REFERENCES chats(id)
                    ON DELETE SET NULL
            )
        """)

        # ----------------------------------------------------
        # INDEXES
        # ----------------------------------------------------

        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_messages_chat "
            "ON messages(chat_id, id)",

            "CREATE INDEX IF NOT EXISTS idx_chats_updated "
            "ON chats(updated_at)",

            "CREATE INDEX IF NOT EXISTS idx_topics_title "
            "ON topics(title)",

            "CREATE INDEX IF NOT EXISTS idx_memories_type "
            "ON memories(memory_type, status)",

            "CREATE INDEX IF NOT EXISTS idx_memories_source "
            "ON memories(source_chat_id)",

            "CREATE INDEX IF NOT EXISTS idx_projects_status "
            "ON projects(status)",

            "CREATE INDEX IF NOT EXISTS idx_project_activity "
            "ON project_activity(project_id, created_at)",

            "CREATE INDEX IF NOT EXISTS idx_work_sessions "
            "ON work_sessions(project_id, started_at)"
        ]

        for statement in indexes:
            db.execute(statement)

        # ----------------------------------------------------
        # FULL-TEXT SEARCH
        # ----------------------------------------------------

        try:

            db.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS chat_search
                USING fts5(
                    chat_id UNINDEXED,
                    title,
                    content
                )
            """)

            db.execute("""
                CREATE TRIGGER IF NOT EXISTS messages_search_insert
                AFTER INSERT ON messages
                BEGIN
                    INSERT INTO chat_search(rowid, chat_id, title, content)
                    SELECT
                        NEW.id,
                        NEW.chat_id,
                        chats.title,
                        NEW.content
                    FROM chats
                    WHERE chats.id = NEW.chat_id;
                END
            """)

            db.execute("""
                CREATE TRIGGER IF NOT EXISTS messages_search_delete
                AFTER DELETE ON messages
                BEGIN
                    DELETE FROM chat_search
                    WHERE rowid = OLD.id;
                END
            """)

            db.execute("""
                CREATE TRIGGER IF NOT EXISTS messages_search_update
                AFTER UPDATE OF content ON messages
                BEGIN
                    DELETE FROM chat_search
                    WHERE rowid = OLD.id;

                    INSERT INTO chat_search(rowid, chat_id, title, content)
                    SELECT
                        NEW.id,
                        NEW.chat_id,
                        chats.title,
                        NEW.content
                    FROM chats
                    WHERE chats.id = NEW.chat_id;
                END
            """)

            db.execute("""
                CREATE TRIGGER IF NOT EXISTS chats_search_title_update
                AFTER UPDATE OF title ON chats
                BEGIN
                    UPDATE chat_search
                    SET title = NEW.title
                    WHERE chat_id = NEW.id;
                END
            """)

            db.execute("""
                CREATE TRIGGER IF NOT EXISTS chats_search_delete
                AFTER DELETE ON chats
                BEGIN
                    DELETE FROM chat_search
                    WHERE chat_id = OLD.id;
                END
            """)

            # Populate the search index for existing conversations.
            if db.execute(
                "SELECT COUNT(*) FROM chat_search"
            ).fetchone()[0] == 0:

                db.execute("""
                    INSERT INTO chat_search(rowid, chat_id, title, content)
                    SELECT
                        messages.id,
                        messages.chat_id,
                        chats.title,
                        messages.content
                    FROM messages
                    JOIN chats ON chats.id = messages.chat_id
                """)

        except sqlite3.OperationalError as error:

            # The rest of the database remains usable if this
            # SQLite installation does not support FTS5.
            print(f"FTS5 unavailable; using basic search: {error}")

    print("POWERGAME AI database initialized.")


# ============================================================
# CHAT MANAGEMENT — EXISTING API PRESERVED
# ============================================================

def create_chat():

    now = now_utc()

    with get_connection() as db:

        cursor = db.execute("""
            INSERT INTO chats (title, created_at, updated_at)
            VALUES (?, ?, ?)
        """, ("New chat", now, now))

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

        row = db.execute("""
            SELECT *
            FROM chats
            WHERE id = ?
        """, (chat_id,)).fetchone()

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

    now = now_utc()

    with get_connection() as db:

        cursor = db.execute("""
            INSERT INTO messages (
                chat_id, role, content, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (chat_id, role, content, now))

        db.execute("""
            UPDATE chats
            SET updated_at = ?
            WHERE id = ?
        """, (now, chat_id))

        return cursor.lastrowid


def update_chat_title(chat_id, title):

    now = now_utc()

    with get_connection() as db:

        db.execute("""
            UPDATE chats
            SET title = ?, updated_at = ?
            WHERE id = ?
        """, (title[:80], now, chat_id))


def delete_chat(chat_id):

    with get_connection() as db:

        db.execute("""
            DELETE FROM chats
            WHERE id = ?
        """, (chat_id,))


# ============================================================
# CHAT SEARCH AND RETRIEVAL
# ============================================================

def search_chats(query, limit=20):

    query = str(query).strip()

    if not query:
        return []

    limit = max(1, min(int(limit), 100))

    with get_connection() as db:

        try:

            # FTS5 phrase/prefix search.
            terms = [
                '"' + term.replace('"', '""') + '"'
                for term in query.split()
            ]

            fts_query = " AND ".join(terms)

            rows = db.execute("""
                SELECT DISTINCT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at
                FROM chat_search s
                JOIN chats c ON c.id = CAST(s.chat_id AS INTEGER)
                WHERE chat_search MATCH ?
                ORDER BY c.updated_at DESC
                LIMIT ?
            """, (fts_query, limit)).fetchall()

        except sqlite3.OperationalError:

            # Fallback if FTS5 is unavailable or the query
            # cannot be processed by the full-text engine.
            pattern = f"%{query}%"

            rows = db.execute("""
                SELECT DISTINCT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at
                FROM chats c
                LEFT JOIN messages m ON m.chat_id = c.id
                WHERE c.title LIKE ?
                   OR m.content LIKE ?
                ORDER BY c.updated_at DESC
                LIMIT ?
            """, (pattern, pattern, limit)).fetchall()

        return [dict(row) for row in rows]


def get_full_chat(chat_id):

    chat = get_chat(chat_id)

    if not chat:
        return None

    return {
        "chat": chat,
        "messages": get_messages(chat_id)
    }


# ============================================================
# TOPIC MANAGEMENT
# ============================================================

def create_topic(title, description=""):

    now = now_utc()
    title = str(title).strip()

    if not title:
        raise ValueError("Topic title cannot be empty.")

    with get_connection() as db:

        db.execute("""
            INSERT INTO topics (
                title, description, created_at, updated_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(title) DO UPDATE SET
                description = CASE
                    WHEN excluded.description != ''
                    THEN excluded.description
                    ELSE topics.description
                END,
                updated_at = excluded.updated_at
        """, (title, description, now, now))

        row = db.execute("""
            SELECT *
            FROM topics
            WHERE title = ?
        """, (title,)).fetchone()

        return dict(row)


def link_chat_topic(chat_id, topic_id, relevance=1.0):

    now = now_utc()

    with get_connection() as db:

        db.execute("""
            INSERT INTO chat_topics (
                chat_id, topic_id, relevance, created_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id, topic_id)
            DO UPDATE SET relevance = excluded.relevance
        """, (chat_id, topic_id, relevance, now))


def get_chat_topics(chat_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT t.*, ct.relevance
            FROM topics t
            JOIN chat_topics ct ON ct.topic_id = t.id
            WHERE ct.chat_id = ?
            ORDER BY ct.relevance DESC, t.title
        """, (chat_id,)).fetchall()

        return [dict(row) for row in rows]


def search_topics(query, limit=20):

    pattern = f"%{str(query).strip()}%"

    with get_connection() as db:

        rows = db.execute("""
            SELECT *
            FROM topics
            WHERE title LIKE ?
               OR description LIKE ?
            ORDER BY updated_at DESC
            LIMIT ?
        """, (pattern, pattern, limit)).fetchall()

        return [dict(row) for row in rows]


def get_topic_chats(topic_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT c.*
            FROM chats c
            JOIN chat_topics ct ON ct.chat_id = c.id
            WHERE ct.topic_id = ?
            ORDER BY c.updated_at DESC
        """, (topic_id,)).fetchall()

        return [dict(row) for row in rows]


# ============================================================
# LONG-TERM MEMORY
# ============================================================

def save_memory(
    content,
    memory_type="general",
    source_chat_id=None,
    confidence=1.0
):

    content = str(content).strip()

    if not content:
        raise ValueError("Memory content cannot be empty.")

    now = now_utc()

    with get_connection() as db:

        cursor = db.execute("""
            INSERT INTO memories (
                memory_type,
                content,
                source_chat_id,
                confidence,
                status,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, 'active', ?, ?)
        """, (
            memory_type,
            content,
            source_chat_id,
            confidence,
            now,
            now
        ))

        return cursor.lastrowid


def get_memories(memory_type=None, limit=100):

    with get_connection() as db:

        if memory_type:

            rows = db.execute("""
                SELECT *
                FROM memories
                WHERE status = 'active'
                  AND memory_type = ?
                ORDER BY updated_at DESC
                LIMIT ?
            """, (memory_type, limit)).fetchall()

        else:

            rows = db.execute("""
                SELECT *
                FROM memories
                WHERE status = 'active'
                ORDER BY updated_at DESC
                LIMIT ?
            """, (limit,)).fetchall()

        return [dict(row) for row in rows]


def search_memories(query, limit=20):

    pattern = f"%{str(query).strip()}%"

    with get_connection() as db:

        rows = db.execute("""
            SELECT *
            FROM memories
            WHERE status = 'active'
              AND content LIKE ?
            ORDER BY updated_at DESC
            LIMIT ?
        """, (pattern, limit)).fetchall()

        return [dict(row) for row in rows]


def update_memory(memory_id, content=None, status=None):

    now = now_utc()

    with get_connection() as db:

        if content is not None:
            db.execute("""
                UPDATE memories
                SET content = ?, updated_at = ?
                WHERE id = ?
            """, (content, now, memory_id))

        if status is not None:
            db.execute("""
                UPDATE memories
                SET status = ?, updated_at = ?
                WHERE id = ?
            """, (status, now, memory_id))


def delete_memory(memory_id):

    with get_connection() as db:

        db.execute("""
            DELETE FROM memories
            WHERE id = ?
        """, (memory_id,))


# ============================================================
# PROJECT MANAGEMENT
# ============================================================

def create_project(
    name,
    description="",
    estimated_remaining_minutes=None
):

    now = now_utc()

    name = str(name).strip()

    if not name:
        raise ValueError("Project name cannot be empty.")

    with get_connection() as db:

        cursor = db.execute("""
            INSERT INTO projects (
                name,
                description,
                status,
                started_at,
                estimated_remaining_minutes,
                created_at,
                updated_at
            )
            VALUES (?, ?, 'active', ?, ?, ?, ?)
        """, (
            name,
            description,
            now,
            estimated_remaining_minutes,
            now,
            now
        ))

        return cursor.lastrowid


def get_projects(status=None):

    with get_connection() as db:

        if status:

            rows = db.execute("""
                SELECT *
                FROM projects
                WHERE status = ?
                ORDER BY updated_at DESC
            """, (status,)).fetchall()

        else:

            rows = db.execute("""
                SELECT *
                FROM projects
                ORDER BY updated_at DESC
            """).fetchall()

        return [dict(row) for row in rows]


def get_project(project_id):

    with get_connection() as db:

        row = db.execute("""
            SELECT *
            FROM projects
            WHERE id = ?
        """, (project_id,)).fetchone()

        return dict(row) if row else None


def update_project(
    project_id,
    name=None,
    description=None,
    status=None,
    estimated_remaining_minutes=None,
    notes=None
):

    allowed = {
        "name": name,
        "description": description,
        "status": status,
        "estimated_remaining_minutes": estimated_remaining_minutes,
        "notes": notes
    }

    updates = {
        key: value
        for key, value in allowed.items()
        if value is not None
    }

    if not updates:
        return

    now = now_utc()

    if status == "completed":
        updates["completed_at"] = now

    with get_connection() as db:

        assignments = ", ".join(
            f"{column} = ?" for column in updates
        )

        values = list(updates.values())
        values.extend([now, project_id])

        db.execute(f"""
            UPDATE projects
            SET {assignments}, updated_at = ?
            WHERE id = ?
        """, values)


def link_project_chat(project_id, chat_id):

    with get_connection() as db:

        db.execute("""
            INSERT OR IGNORE INTO project_chats (
                project_id, chat_id, created_at
            )
            VALUES (?, ?, ?)
        """, (project_id, chat_id, now_utc()))


def get_project_chats(project_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT c.*
            FROM chats c
            JOIN project_chats pc ON pc.chat_id = c.id
            WHERE pc.project_id = ?
            ORDER BY c.updated_at DESC
        """, (project_id,)).fetchall()

        return [dict(row) for row in rows]


# ============================================================
# PROJECT ACTIVITY AND MILESTONES
# ============================================================

def record_project_activity(
    project_id,
    description,
    activity_type="note",
    chat_id=None,
    duration_minutes=0
):

    with get_connection() as db:

        cursor = db.execute("""
            INSERT INTO project_activity (
                project_id,
                chat_id,
                activity_type,
                description,
                duration_minutes,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            project_id,
            chat_id,
            activity_type,
            description,
            max(0, int(duration_minutes)),
            now_utc()
        ))

        return cursor.lastrowid


def get_project_activity(project_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT *
            FROM project_activity
            WHERE project_id = ?
            ORDER BY created_at ASC
        """, (project_id,)).fetchall()

        return [dict(row) for row in rows]


# ============================================================
# WORK SESSION TRACKING
# ============================================================

def start_work_session(project_id, chat_id=None, notes=""):

    now = now_utc()

    with get_connection() as db:

        # Prevent multiple simultaneously active sessions
        # for the same project.
        active = db.execute("""
            SELECT id
            FROM work_sessions
            WHERE project_id = ?
              AND ended_at IS NULL
            ORDER BY id DESC
            LIMIT 1
        """, (project_id,)).fetchone()

        if active:
            return active["id"]

        cursor = db.execute("""
            INSERT INTO work_sessions (
                project_id,
                chat_id,
                started_at,
                notes
            )
            VALUES (?, ?, ?, ?)
        """, (project_id, chat_id, now, notes))

        return cursor.lastrowid


def end_work_session(session_id, notes=None):

    now = now_utc()

    with get_connection() as db:

        if notes is None:

            db.execute("""
                UPDATE work_sessions
                SET ended_at = ?
                WHERE id = ?
                  AND ended_at IS NULL
            """, (now, session_id))

        else:

            db.execute("""
                UPDATE work_sessions
                SET ended_at = ?, notes = ?
                WHERE id = ?
                  AND ended_at IS NULL
            """, (now, notes, session_id))


def get_work_sessions(project_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT *
            FROM work_sessions
            WHERE project_id = ?
            ORDER BY started_at ASC
        """, (project_id,)).fetchall()

        return [dict(row) for row in rows]


def get_project_time_summary(project_id):

    with get_connection() as db:

        rows = db.execute("""
            SELECT started_at, ended_at
            FROM work_sessions
            WHERE project_id = ?
        """, (project_id,)).fetchall()

    now = datetime.now(timezone.utc)
    total_seconds = 0
    active_sessions = 0

    for row in rows:

        try:
            start = datetime.fromisoformat(row["started_at"])

            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)

            if row["ended_at"]:
                end = datetime.fromisoformat(row["ended_at"])

                if end.tzinfo is None:
                    end = end.replace(tzinfo=timezone.utc)

            else:
                end = now
                active_sessions += 1

            total_seconds += max(
                0,
                int((end - start).total_seconds())
            )

        except (ValueError, TypeError):
            continue

    return {
        "project_id": project_id,
        "total_active_seconds": total_seconds,
        "total_active_minutes": round(total_seconds / 60, 2),
        "active_sessions": active_sessions,
        "session_count": len(rows)
    }
