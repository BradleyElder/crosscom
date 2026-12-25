"""Read-only local Codex activity check. No daemon, transcript or queue mutation."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID


def _local_path(value):
    """Normalize only Windows extended drive paths. Reject UNC and device paths before I/O."""
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("relative desktop path")
    if os.name == "nt":
        prefix = "\\\\?\\"
        drive = path.drive.removeprefix(prefix)
        if len(drive) != 2 or not drive[0].isascii() or not drive[0].isalpha() or drive[1] != ":":
            raise ValueError("unsupported desktop path")
        path = Path(str(path).removeprefix(prefix))
    return path


def _home(home=None):
    """The Codex home a route reads: its own codex_home, or the personal folder by default."""
    return _local_path(home) if home else _local_path(os.environ["USERPROFILE"]) / ".codex"


def _one(path, query, thread):
    # Read committed WAL data. immutable=1 would miss recent updates.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
        db.execute("PRAGMA query_only=ON")
        return db.execute(query, (thread,)).fetchone()


def schema_matches(home=None):
    """True or False for the tables and columns read here, or None while a database is locked."""
    home = _home(home)
    for name, query in (
            ("state_5.sqlite", "SELECT id, cwd, rollout_path, archived, history_mode FROM threads"),
            ("queue_1.sqlite", "SELECT id, thread_id FROM queued_items"),
            ("thread_history_1.sqlite", "SELECT thread_id, rollout_ordinal, status, started_at, "
             "completed_at, rollout_byte_offset, rollout_end_byte_offset FROM thread_turns"),
            ("thread_history_1.sqlite", "SELECT thread_id, next_rollout_byte_offset "
             "FROM thread_history_projection_state")):
        try:
            _one(home / name, query + " WHERE ? IS NULL LIMIT 1", "probe")
        except sqlite3.Error as exc:
            if getattr(exc, "sqlite_errorcode", 0) & 0xFF in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return None
            return False
    return True


def pending_notices(ids, home=None):
    """Return which of these queue ids Codex still holds. Raises when the queue cannot be read."""
    path = _home(home) / "queue_1.sqlite"
    return {item for item in ids if _one(path, "SELECT 1 FROM queued_items WHERE id=?", item)}


def activity(thread, folder, home=None):
    """Return idle, busy or unknown. Only idle permits a fresh delivery check."""
    try:
        if not isinstance(thread, str) or str(UUID(thread)) != thread:
            return "unknown"
        home = _home(home)  # Same as queue_desktop_notice.
        target = _one(home / "state_5.sqlite", """
            SELECT cwd, rollout_path FROM threads
            WHERE id=? AND archived=0 AND history_mode='paginated'
        """, thread)
        if not target:
            return "unknown"
        cwd, path = map(_local_path, target)
        if not cwd.is_dir() or (folder and not cwd.samefile(_local_path(folder))):
            return "unknown"
        if not path.name.endswith(f"-{thread}.jsonl"):
            return "unknown"
        rollout = _local_path(path.resolve(strict=True))
        if not rollout.is_relative_to(_local_path((home / "sessions").resolve(strict=True))):
            return "unknown"
        if _one(home / "queue_1.sqlite",
                "SELECT 1 FROM queued_items WHERE thread_id=? LIMIT 1", thread):
            return "busy"
        turn = _one(home / "thread_history_1.sqlite", """
            SELECT status, started_at, completed_at, rollout_byte_offset,
                   rollout_end_byte_offset, next_rollout_byte_offset
            FROM thread_turns JOIN thread_history_projection_state USING (thread_id)
            WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1
        """, thread)
        if not turn:
            return "unknown"
        status, start, end, first, last, projected = turn
        if not (0 <= first < projected == rollout.stat().st_size) or not start:
            return "unknown"
        if status == "inProgress" and end is None and last is None:
            return "busy"
        if (status in {"completed", "interrupted", "failed"}
                and end >= start and first < last <= projected):
            return "idle"
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        pass  # Missing, locked or incompatible metadata cannot establish idleness.
    return "unknown"
