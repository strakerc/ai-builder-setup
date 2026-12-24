"""Retry a file write that Windows refuses because another program has the file open.

An antivirus scan, the search indexer or another installer can hold a file for
a moment, and replacing or opening it then raises PermissionError. Only that
error is retried, only on Windows, for about a second. Before each retry the
caller's check runs again, so a write someone else made in the meantime wins.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

WAITS = (0.05, 0.1, 0.2, 0.3, 0.4)   # seconds before each retry


def retry_locked(write, unchanged=lambda: True, windows: bool | None = None, sleep=time.sleep) -> bool:
    """Run write(), again if Windows says the file is in use.

    Returns False, without writing, when unchanged() says the file isn't what
    the caller read any more. Raises the last PermissionError when every retry
    fails, and any other error at once.
    """
    windows = (os.name == "nt") if windows is None else windows
    for wait in (*WAITS, None):
        try:
            write()
            return True
        except PermissionError:
            if not windows or wait is None:
                raise
        sleep(wait)
        try:
            same = unchanged()
        except PermissionError:
            continue        # still locked, so it can't be read either; the next write says so
        if not same:
            return False
    return False            # not reached: the last try returns or raises


def _content(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def write_text(path: Path, text: str, unchanged=None) -> bool:
    """Write text to path as it is (no newline changes). False, with nothing
    written, when the file was locked and changed before the lock cleared.
    unchanged() says whether it did; by default, compared with now.

    Only opening the file is retried: opening it for writing empties it, so once
    that has worked, the check could no longer tell what was there.
    """
    if unchanged is None:
        before = _content(path)

        def unchanged() -> bool:
            return _content(path) == before
    opened = []
    if not retry_locked(lambda: opened.append(open(path, "w", encoding="utf-8", newline="")), unchanged):
        return False
    with opened[0] as f:
        f.write(text)
    return True
