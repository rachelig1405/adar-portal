"""אחסון SQLite פשוט וקבוע לשיחות, הודעות וכרטיסי מ.ס.ש פתוחים.

טיפ ל-Render: אם אין Mounted Persistent Disk, להחליף ל-Postgres של הפורטל
כדי שהיסטוריית השיחות לא תתאפס בעת deploy מחדש.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from typing import Any


class AgentStore:
    def __init__(self, db_path: str = "whatsapp_agent.db") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS wa_conversations (
                    phone TEXT PRIMARY KEY,
                    customer_name TEXT,
                    customer_number TEXT,
                    customer_record_id TEXT,
                    mode TEXT NOT NULL DEFAULT 'auto' CHECK (mode IN ('auto', 'human')),
                    session_status TEXT NOT NULL DEFAULT 'idle' CHECK (session_status IN ('idle', 'auto', 'human')),
                    last_message_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wa_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT NOT NULL,
                    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
                    sender TEXT NOT NULL CHECK (sender IN ('customer', 'bot', 'agent', 'mss')),
                    text TEXT NOT NULL,
                    intent TEXT,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_wa_messages_phone_ts ON wa_messages (phone, created_at DESC);
                CREATE TABLE IF NOT EXISTS wa_mss_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    customer_phone TEXT NOT NULL,
                    customer_name TEXT,
                    customer_number TEXT,
                    order_numbers TEXT,
                    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
                    created_at REAL NOT NULL
                );
                """
            )
            # מיגרציה בטוחה עבור מסד נתונים קיים לפני הוספת העמודות החדשות
            cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(wa_conversations)").fetchall()
            }
            if "customer_record_id" not in cols:
                self._conn.execute("ALTER TABLE wa_conversations ADD COLUMN customer_record_id TEXT")
            if "session_status" not in cols:
                self._conn.execute(
                    "ALTER TABLE wa_conversations ADD COLUMN session_status TEXT NOT NULL DEFAULT 'idle'"
                )
            if "pending_clarification" not in cols:
                self._conn.execute(
                    "ALTER TABLE wa_conversations ADD COLUMN pending_clarification TEXT"
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_conversation(self, phone: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, "
                "pending_clarification, last_message_at "
                "FROM wa_conversations WHERE phone = ?",
                (phone,),
            ).fetchone()
            return dict(row) if row else None

    def set_pending_clarification(self, phone: str, value: str | None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE wa_conversations SET pending_clarification = ? WHERE phone = ?",
                (value, phone),
            )
            self._conn.commit()

    def upsert_conversation(
        self,
        phone: str,
        *,
        customer_name: str | None = None,
        customer_number: str | None = None,
        customer_record_id: str | None = None,
        mode: str | None = None,
        session_status: str | None = None,
        touch_timestamp: bool = True,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        now = float(now_ts) if now_ts is not None else time.time()
        with self._lock:
            existing = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, last_message_at "
                "FROM wa_conversations WHERE phone = ?",
                (phone,),
            ).fetchone()
            if not existing:
                eff_mode = mode if mode in {"auto", "human"} else "auto"
                if session_status in {"idle", "auto", "human"}:
                    eff_session = session_status
                else:
                    eff_session = "human" if eff_mode == "human" else "idle"
                self._conn.execute(
                    "INSERT INTO wa_conversations "
                    "(phone, customer_name, customer_number, customer_record_id, mode, session_status, last_message_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (phone, customer_name, customer_number, customer_record_id, eff_mode, eff_session, now),
                )
            else:
                eff_mode = mode if mode in {"auto", "human"} else existing["mode"]
                if session_status in {"idle", "auto", "human"}:
                    eff_session = session_status
                elif mode == "human":
                    eff_session = "human"
                elif mode == "auto" and existing["session_status"] == "human":
                    eff_session = "auto"
                else:
                    eff_session = existing["session_status"]
                eff_ts = now if touch_timestamp else existing["last_message_at"]
                self._conn.execute(
                    "UPDATE wa_conversations SET "
                    "customer_name = COALESCE(?, customer_name), "
                    "customer_number = COALESCE(?, customer_number), "
                    "customer_record_id = COALESCE(?, customer_record_id), "
                    "mode = ?, session_status = ?, "
                    "pending_clarification = CASE WHEN ? = 'human' THEN NULL ELSE pending_clarification END, "
                    "last_message_at = ? WHERE phone = ?",
                    (customer_name, customer_number, customer_record_id, eff_mode, eff_session, eff_mode, eff_ts, phone),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, "
                "pending_clarification, last_message_at "
                "FROM wa_conversations WHERE phone = ?",
                (phone,),
            ).fetchone()
            return dict(row)

    def get_conversation_mode(self, phone: str) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT mode FROM wa_conversations WHERE phone = ?", (phone,)
            ).fetchone()
            return row["mode"] if row else "auto"

    def list_expired_auto_conversations(
        self, inactive_seconds: float, *, now_ts: float | None = None
    ) -> list[dict[str, Any]]:
        cutoff = (float(now_ts) if now_ts is not None else time.time()) - max(1.0, float(inactive_seconds))
        with self._lock:
            rows = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, last_message_at "
                "FROM wa_conversations "
                "WHERE session_status = 'auto' AND mode = 'auto' AND last_message_at <= ? "
                "ORDER BY last_message_at ASC LIMIT 200",
                (cutoff,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_conversation_idle(self, phone: str) -> dict[str, Any] | None:
        with self._lock:
            self._conn.execute(
                "UPDATE wa_conversations SET mode = 'auto', session_status = 'idle', pending_clarification = NULL WHERE phone = ?",
                (phone,),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, "
                "pending_clarification, last_message_at "
                "FROM wa_conversations WHERE phone = ?",
                (phone,),
            ).fetchone()
            return dict(row) if row else None

    def log_message(
        self,
        *,
        phone: str,
        direction: str,
        sender: str,
        text: str,
        intent: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO wa_messages (phone, direction, sender, text, intent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (phone, direction, sender, text[:4000], intent, time.time()),
            )
            self._conn.commit()

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT phone, customer_name, customer_number, customer_record_id, mode, session_status, last_message_at "
                "FROM wa_conversations ORDER BY last_message_at DESC LIMIT ?",
                (min(200, max(1, limit)),),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                last_msg = self._conn.execute(
                    "SELECT direction, sender, text, intent, created_at "
                    "FROM wa_messages WHERE phone = ? ORDER BY created_at DESC LIMIT 1",
                    (r["phone"],),
                ).fetchone()
                d["last_message"] = dict(last_msg) if last_msg else None
                out.append(d)
            return out

    def get_messages(self, phone: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT direction, sender, text, intent, created_at "
                "FROM wa_messages WHERE phone = ? ORDER BY created_at DESC LIMIT ?",
                (phone, min(200, max(1, limit))),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def create_mss_ticket(
        self,
        *,
        customer_phone: str,
        customer_name: str | None,
        customer_number: str | None,
        order_numbers: list[str],
    ) -> str:
        with self._lock:
            cnt = self._conn.execute("SELECT COUNT(*) AS c FROM wa_mss_tickets").fetchone()["c"]
            ticket_id = f"M{int(cnt) + 1:04d}"
            self._conn.execute(
                "INSERT INTO wa_mss_tickets (ticket_id, customer_phone, customer_name, customer_number, order_numbers, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'open', ?)",
                (
                    ticket_id,
                    customer_phone,
                    customer_name,
                    customer_number,
                    ", ".join(order_numbers),
                    time.time(),
                ),
            )
            self._conn.commit()
            return ticket_id

    def resolve_open_mss_ticket(self, ticket_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if ticket_id:
                row = self._conn.execute(
                    "SELECT * FROM wa_mss_tickets WHERE UPPER(ticket_id) = UPPER(?) AND status = 'open'",
                    (ticket_id,),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT * FROM wa_mss_tickets WHERE status = 'open' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
            if not row:
                return None
            return dict(row)

    def close_mss_ticket(self, ticket_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE wa_mss_tickets SET status = 'closed' WHERE ticket_id = ?", (ticket_id,)
            )
            self._conn.commit()

    def list_open_mss_tickets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM wa_mss_tickets WHERE status = 'open' ORDER BY created_at DESC LIMIT 50"
            ).fetchall()
            return [dict(r) for r in rows]
