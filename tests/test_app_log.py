"""
test_app_log.py

``lib.LIB_app_log``: each window's log file, and what reaches it.

Run with:  python -m pytest tests/test_app_log.py -v
"""

import logging
import sys
import threading

import pytest

from lib import LIB_app_log as L


@pytest.fixture(autouse=True)
def _restore():
    """Leave the process's logging and hooks as they were."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    hooks = sys.excepthook, threading.excepthook
    levels = {name: logging.getLogger(name).level for name in L.OURS}
    yield
    for handler in [h for h in root.handlers if h not in handlers]:
        root.removeHandler(handler)
        handler.close()
    sys.excepthook, threading.excepthook = hooks
    for name, level in levels.items():
        logging.getLogger(name).setLevel(level)


def test_our_messages_and_library_warnings_are_kept(tmp_path):
    path = L.start_logging("w", tmp_path / "logs")
    logging.getLogger("lib.LIB_x").info("ours")
    logging.getLogger("other").info("chatter")
    logging.getLogger("other").warning("theirs")
    text = path.read_text(encoding="utf-8")
    assert "w started" in text and "ours" in text and "theirs" in text
    assert "chatter" not in text


def test_a_caught_error_keeps_its_traceback(tmp_path):
    path = L.start_logging("w", tmp_path)
    try:
        raise ValueError("bad coast")
    except ValueError:
        logging.getLogger("lib.LIB_x").exception("Save failed")
    text = path.read_text(encoding="utf-8")
    assert "Save failed" in text and "Traceback" in text and "bad coast" in text


def test_an_uncaught_error_is_logged_and_still_printed(tmp_path, monkeypatch):
    printed = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: printed.append(a))
    path = L.start_logging("w", tmp_path)
    try:
        raise RuntimeError("nobody caught me")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    assert "nobody caught me" in path.read_text(encoding="utf-8")
    assert len(printed) == 1


def test_a_folder_that_cannot_be_made_costs_only_the_log(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("")
    assert L.start_logging("w", blocked / "logs") is None


def test_an_error_in_a_qt_slot_is_logged(tmp_path, qtbot, monkeypatch):
    """PySide hands a slot's error to ``sys.excepthook``, which is why the
    hook reaches the windows at all."""
    from PySide6.QtCore import QTimer
    monkeypatch.setattr(sys, "excepthook", lambda *a: None)
    path = L.start_logging("w", tmp_path)

    def slot():
        raise RuntimeError("slot broke")

    QTimer.singleShot(0, slot)
    qtbot.waitUntil(lambda: "slot broke" in path.read_text(encoding="utf-8"),
                    timeout=2000)
