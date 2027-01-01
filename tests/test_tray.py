import logging
import socket
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from pakt.tray import PaktTray, _time_until
from pakt.web.server import run_web_ui


@pytest.mark.parametrize("left, shown", [
    (timedelta(seconds=20), "1m"),
    (timedelta(minutes=48), "48m"),
    (timedelta(hours=4), "4h"),
    (timedelta(hours=4, minutes=48), "4h 48m"),
    (timedelta(days=2, hours=3, minutes=10), "2d 3h"),
])
def test_time_until_shows_the_two_largest_units(left, shown):
    """Time left reads in days, hours and minutes, skipping the empty ones."""
    assert _time_until(datetime.now(timezone.utc) + left) == shown


def test_tooltip_and_menu_follow_the_scheduler_and_newer_release():
    """The next sync time and the update item come and go with what they name."""
    scheduler = SimpleNamespace(is_enabled=False, next_run=None)
    newer = []
    paktray = PaktTray(scheduler_getter=lambda: scheduler, update_getter=lambda: newer[0] if newer else None)

    def shown():
        """Each item's label, None for the separator."""
        return [item and item.text for item in paktray._get_menu()]

    assert paktray._tooltip() == "Pakt"
    assert shown() == ["Open Web UI", "Sync Now", None, "Exit"]

    scheduler.is_enabled = True
    scheduler.next_run = datetime.now(timezone.utc) + timedelta(hours=6)
    newer.append("9.9.9")
    assert paktray._tooltip() == "Pakt\nNext sync in 6h"
    assert shown() == ["Open Web UI", "Sync Now", None, "Update available: 9.9.9", "Exit"]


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
