"""Command history / audit log with thread-safe file I/O."""

import json
import logging
import os
import threading
from datetime import datetime, timezone

from .atomic_io import atomic_write_json

_lock = threading.Lock()
_MAX_ENTRIES = 200


def _read(history_file: str) -> list:
    """Read the history file; an unparseable one is set aside, never overwritten.

    Raises OSError if the file exists but can't be read, so record() can tell
    "no history" apart from "history is there but unavailable right now".
    """
    if not os.path.exists(history_file):
        return []
    try:
        with open(history_file, "r") as f:
            entries = json.load(f)
        if not isinstance(entries, list):
            raise ValueError(f"expected a JSON list, got {type(entries).__name__}")
        return entries
    except ValueError as e:
        corrupt_path = history_file + ".corrupt"
        logging.error(f"History file {history_file} is corrupted ({e}). Starting a new one; original kept at {corrupt_path}.")
        os.replace(history_file, corrupt_path)
        return []


def load(history_file: str) -> list:
    """Load command history from disk."""
    with _lock:
        try:
            return _read(history_file)
        except OSError as e:
            logging.error(f"Could not read history file {history_file}: {e}")
            return []


def save(history_file: str, entries: list):
    """Save command history to disk (capped at MAX_ENTRIES)."""
    hist_dir = os.path.dirname(history_file)
    if hist_dir:
        os.makedirs(hist_dir, exist_ok=True)
    entries = entries[-_MAX_ENTRIES:]
    atomic_write_json(history_file, entries, indent=2)


def record(history_file: str, user, command: str, container: str = ""):
    """Append a command entry to the history file. Thread-safe."""
    with _lock:
        try:
            entries = _read(history_file)
        except OSError as e:
            # Saving now would replace the whole log with this one entry.
            logging.error(f"Could not read history file {history_file}; not recording {command!r}: {e}")
            return
        entries.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "user": str(user),
                "command": command,
                "container": container,
            }
        )
        save(history_file, entries)
