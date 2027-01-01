from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """تخزين محلي خفيف (SQLite) للمستخدمين واللاعبين وسجل العمليات."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings.db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")

    def _run(self, fn, *args):
        with self._lock:
            try:
                result = fn(*args)
                self._conn.commit()
                return result
            except Exception:
                self._conn.rollback()
                raise

    async def init(self) -> None:
        await asyncio.to_thread(self._init_sync)

    def _init_sync(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                is_admin INTEGER NOT NULL DEFAULT 0,
                is_owner INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_seen TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                login TEXT,
                email TEXT,
                player_id TEXT NOT NULL,
                bot_account_id TEXT NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(telegram_id, player_id)
            );
            CREATE INDEX IF NOT EXISTS idx_players_tg ON players(telegram_id);
            CREATE TABLE IF NOT EXISTS operations (
                id TEXT PRIMARY KEY,
                telegram_id INTEGER NOT NULL,
                bot_account_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                amount REAL NOT NULL,
                player_id TEXT NOT NULL,
                status TEXT NOT NULL,
                relay_status INTEGER,
                upstream_status INTEGER,
                note TEXT DEFAULT '',
                response TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ops_tg ON operations(telegram_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    # ---------------- المستخدمون والصلاحيات ----------------

    async def ensure_user(self, telegram_id: int, username: str | None, first_name: str | None) -> dict[str, Any]:
        return await asyncio.to_thread(self._ensure_user_sync, telegram_id, username, first_name)

    def _ensure_user_sync(self, telegram_id: int, username: str | None, first_name: str | None) -> dict[str, Any]:
        now = utc_now()
        row = self._conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        count = self._conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        admin_configured = bool(settings.admin_ids)

        if row is None:
            # أول مستخدم يرسل /start يصبح المالك تلقائياً فقط إذا لم تُضبط ADMIN_IDS
            bootstrap_owner = (not admin_configured) and count == 0
            is_admin = 1 if (bootstrap_owner or settings.is_admin(telegram_id)) else 0
            self._conn.execute(
                "INSERT INTO users (telegram_id, username, first_name, is_admin, is_owner, created_at, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (telegram_id, username or "", first_name or "", is_admin, int(bootstrap_owner), now, now),
            )
            if bootstrap_owner:
                settings.admin_ids.add(telegram_id)
            row = self._conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        else:
            is_admin = 1 if (row["is_admin"] or settings.is_admin(telegram_id)) else 0
            self._conn.execute(
                "UPDATE users SET username = ?, first_name = ?, is_admin = ?, last_seen = ? WHERE telegram_id = ?",
                (username or "", first_name or "", is_admin, now, telegram_id),
            )
            if is_admin:
                settings.admin_ids.add(telegram_id)
            row = self._conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        return dict(row)

    async def get_user(self, telegram_id: int) -> dict[str, Any] | None:
        def _get():
            row = self._conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
            return dict(row) if row else None
        return await asyncio.to_thread(_get)

    async def is_admin(self, telegram_id: int) -> bool:
        if settings.is_admin(telegram_id):
            return True
        user = await self.get_user(telegram_id)
        return bool(user and user["is_admin"])

    async def set_admin(self, telegram_id: int, value: bool) -> None:
        def _set():
            self._conn.execute(
                "UPDATE users SET is_admin = ? WHERE telegram_id = ?",
                (int(value), telegram_id),
            )
            if value:
                settings.admin_ids.add(telegram_id)
            else:
                settings.admin_ids.discard(telegram_id)
        await asyncio.to_thread(_set)

    async def list_admins(self) -> list[dict[str, Any]]:
        def _list():
            rows = self._conn.execute("SELECT * FROM users WHERE is_admin = 1 ORDER BY created_at").fetchall()
            return [dict(r) for r in rows]
        return await asyncio.to_thread(_list)

    async def count_users(self) -> int:
        def _count():
            return self._conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        return await asyncio.to_thread(_count)

    # ---------------- الإعدادات التشغيلية ----------------

    async def get_setting(self, key: str, default: str | None = None) -> str | None:
        def _get():
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default
        return await asyncio.to_thread(_get)

    async def set_setting(self, key: str, value: str) -> None:
        def _set():
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        await asyncio.to_thread(_set)

    async def maintenance_enabled(self) -> bool:
        value = await self.get_setting("maintenance")
        return settings.maintenance if value is None else value == "1"

    async def admins_only_enabled(self) -> bool:
        value = await self.get_setting("admins_only")
        return settings.admins_only if value is None else value == "1"

    # ---------------- اللاعبون ----------------

    async def add_player(
        self,
        telegram_id: int,
        player_id: str,
        login: str | None = None,
        email: str | None = None,
        bot_account_id: str | None = None,
        note: str = "",
    ) -> None:
        def _add():
            self._conn.execute(
                "INSERT INTO players (telegram_id, login, email, player_id, bot_account_id, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(telegram_id, player_id) DO UPDATE SET login = excluded.login, email = excluded.email",
                (telegram_id, login or "", email or "", str(player_id), bot_account_id or f"telegram:{telegram_id}", note, utc_now()),
            )
        await asyncio.to_thread(_add)

    async def list_players(self, telegram_id: int) -> list[dict[str, Any]]:
        def _list():
            rows = self._conn.execute(
                "SELECT * FROM players WHERE telegram_id = ? ORDER BY id DESC", (telegram_id,)
            ).fetchall()
            return [dict(r) for r in rows]
        return await asyncio.to_thread(_list)

    async def get_player(self, telegram_id: int, player_id: str) -> dict[str, Any] | None:
        def _get():
            row = self._conn.execute(
                "SELECT * FROM players WHERE telegram_id = ? AND player_id = ?", (telegram_id, str(player_id))
            ).fetchone()
            return dict(row) if row else None
        return await asyncio.to_thread(_get)

    async def delete_player(self, telegram_id: int, player_id: str) -> bool:
        def _del():
            cur = self._conn.execute(
                "DELETE FROM players WHERE telegram_id = ? AND player_id = ?", (telegram_id, str(player_id))
            )
            return cur.rowcount > 0
        return await asyncio.to_thread(_del)

    # ---------------- العمليات المالية ----------------

    async def add_operation(
        self,
        op_id: str,
        telegram_id: int,
        bot_account_id: str,
        kind: str,
        amount: float,
        player_id: str,
        note: str = "",
    ) -> None:
        def _add():
            now = utc_now()
            self._conn.execute(
                "INSERT INTO operations (id, telegram_id, bot_account_id, kind, amount, player_id, status, note, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
                (op_id, telegram_id, bot_account_id, kind, amount, str(player_id), note, now, now),
            )
        await asyncio.to_thread(_add)

    async def update_operation(
        self,
        op_id: str,
        status: str,
        relay_status: int | None = None,
        upstream_status: int | None = None,
        note: str | None = None,
        response: str | None = None,
    ) -> None:
        def _update():
            parts = ["status = ?", "updated_at = ?"]
            values: list[Any] = [status, utc_now()]
            if relay_status is not None:
                parts.append("relay_status = ?")
                values.append(relay_status)
            if upstream_status is not None:
                parts.append("upstream_status = ?")
                values.append(upstream_status)
            if note is not None:
                parts.append("note = ?")
                values.append(note[:400])
            if response is not None:
                parts.append("response = ?")
                values.append(response[:1500])
            values.append(op_id)
            self._conn.execute(f"UPDATE operations SET {', '.join(parts)} WHERE id = ?", values)
        await asyncio.to_thread(_update)

    async def get_operation_local(self, op_id: str) -> dict[str, Any] | None:
        def _get():
            row = self._conn.execute("SELECT * FROM operations WHERE id = ?", (op_id,)).fetchone()
            return dict(row) if row else None
        return await asyncio.to_thread(_get)

    async def list_operations(self, telegram_id: int, limit: int = 10) -> list[dict[str, Any]]:
        def _list():
            rows = self._conn.execute(
                "SELECT * FROM operations WHERE telegram_id = ? ORDER BY created_at DESC LIMIT ?",
                (telegram_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        return await asyncio.to_thread(_list)

    async def count_operations(self) -> int:
        def _count():
            return self._conn.execute("SELECT COUNT(*) FROM operations").fetchone()[0]
        return await asyncio.to_thread(_count)

    async def count_players(self) -> int:
        def _count():
            return self._conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
        return await asyncio.to_thread(_count)

    async def close(self) -> None:
        await asyncio.to_thread(self._conn.close)


db = Database()
