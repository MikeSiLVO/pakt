import logging
import socket
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pakt.tray import PaktTray
from pakt.web.server import run_web_ui

NEXT_RUN = datetime(2026, 11, 17, 6, 19, tzinfo=timezone.utc)


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time zones are switched with tzset")
def test_next_sync_label_is_in_local_time(monkeypatch):
    """The scheduler's UTC run time shows in the machine's own time zone."""
    paktray = PaktTray(scheduler_getter=lambda: SimpleNamespace(is_enabled=True, next_run=NEXT_RUN))
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        assert paktray._next_sync_text() == "Next sync: 01:19"
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()


def test_menu_follows_the_scheduler_and_newer_release():
    """The next sync and update items come and go with what they name; the next sync is gray."""
    scheduler = SimpleNamespace(is_enabled=False, next_run=None)
    newer = []
    paktray = PaktTray(scheduler_getter=lambda: scheduler, update_getter=lambda: newer[0] if newer else None)

    def shown():
        """Each item's label and whether it can be clicked, None for the separator."""
        return [item and (item.text, item.action is not None) for item in paktray._get_menu()]

    fixed = [("Open Web UI", True), ("Sync Now", True), None]
    assert shown() == [*fixed, ("Exit", True)]

    scheduler.is_enabled, scheduler.next_run = True, NEXT_RUN
    newer.append("9.9.9")
    label = f"Next sync: {NEXT_RUN.astimezone():%H:%M}"
    assert shown() == [*fixed, (label, False), ("Update available: 9.9.9", True), ("Exit", True)]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows starts the tray")
def test_tray_off_windows_is_refused_aloud(caplog):
    """Asking for the tray off Windows warns and leaves the console on."""
    stdout = sys.stdout
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        with caplog.at_level(logging.WARNING):
            run_web_ui("127.0.0.1", taken.getsockname()[1], tray=True)
    assert "Windows only" in caplog.text
    assert sys.stdout is stdout
