"""Append-only, hash-chained activity log.

Editing or removing a middle entry breaks the chain. Truncating the tail does
not, so record the final hash (shown in the report) somewhere else.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import threading
from pathlib import Path

GENESIS = "0" * 64


def _digest(entry: dict) -> str:
    body = json.dumps(entry, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._size = -1
        self._sync()

    def write(self, event: str, **data) -> None:
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)  # the CLI may run next to the UI
            self._sync()
            entry = {"time": dt.datetime.now(dt.timezone.utc).isoformat(),
                     "event": event, "data": data, "prev": self.head}
            entry["hash"] = _digest(entry)
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()
            self.head, self._size = entry["hash"], self.path.stat().st_size

    def _sync(self) -> None:
        """Re-read the chain if someone else wrote to the file."""
        size = self.path.stat().st_size if self.path.exists() else 0
        if size != self._size:
            _, self.head = self.verify()
            self._size = size

    def verify(self) -> tuple[int, str]:
        """Return (entry count, last hash); raise ValueError if tampered with."""
        count, prev = 0, GENESIS
        if not self.path.exists():
            return count, prev
        with self.path.open(encoding="utf-8") as fh:
            for count, line in enumerate(fh, 1):
                try:
                    entry = json.loads(line)
                    stored = entry.pop("hash")
                    ok = entry["prev"] == prev and _digest(entry) == stored
                except (ValueError, KeyError, TypeError, AttributeError):
                    ok = False
                if not ok:
                    raise ValueError(f"감사 로그가 {count}번째 줄에서 손상되었습니다")
                prev = stored
        return count, prev
