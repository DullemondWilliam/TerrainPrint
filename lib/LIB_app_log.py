"""
LIB_app_log.py

A log file for each window, so a failure leaves more behind than the one line
a dialog shows.

``start_logging("terrain_editor")`` writes ``logs/terrain_editor.log`` in the
repository: what the project's own code logs, every library's warnings, and
the full traceback of any error nothing caught.  The file is capped at 1 MB
with two older ones kept, and ``*.log`` is not tracked by git.

Only a window's ``main()`` calls this.  Importing a library or running the
tests writes no file.
"""

import logging
import platform
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
MAX_BYTES = 1_000_000
KEPT = 2

#: The loggers whose INFO is worth keeping: ours, by the name each goes under
#: when it is run and when it is imported.
OURS = ("__main__", "lib", "UI_terrainprint", "UI_island_editor",
        "UI_terrain_editor")

log = logging.getLogger(__name__)


def start_logging(name: str, folder=None):
    """
    Log to ``<folder>/<name>.log`` and return its path, or None if it cannot
    be written: a read-only folder costs the log, never the session.
    """
    path = Path(folder or LOG_DIR) / f"{name}.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES,
                                      backupCount=KEPT, encoding="utf-8")
    except OSError as exc:
        log.warning("no log file: %s", exc)
        return None
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    # A handler on the root silences Python's own fallback, which printed
    # warnings to the terminal: keep them there too.
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    root.addHandler(console)
    for ours in OURS:
        logging.getLogger(ours).setLevel(logging.INFO)
    _log_uncaught()
    log.info("%s started: Python %s on %s", name, platform.python_version(),
             platform.platform())
    return path


def _log_uncaught() -> None:
    """Log what nothing caught, on the UI thread and off it, to file only:
    Python's own hooks still print it."""
    before, before_thread = sys.excepthook, threading.excepthook

    def hook(kind, exc, trace):
        if not issubclass(kind, KeyboardInterrupt):
            _to_file(kind, exc, trace)
        before(kind, exc, trace)

    def thread_hook(args):
        if args.exc_type is not SystemExit:
            _to_file(args.exc_type, args.exc_value, args.exc_traceback)
        before_thread(args)

    sys.excepthook, threading.excepthook = hook, thread_hook


def _to_file(kind, exc, trace) -> None:
    record = log.makeRecord(log.name, logging.CRITICAL, __file__, 0,
                            "uncaught error", (), (kind, exc, trace))
    for handler in logging.getLogger().handlers:
        if isinstance(handler, RotatingFileHandler):
            handler.handle(record)


__all__ = ["LOG_DIR", "start_logging"]
