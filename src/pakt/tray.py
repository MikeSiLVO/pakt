"""The tray menu: its items, their labels and what a click on each runs."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING, Callable, NamedTuple

from pakt import updates

if TYPE_CHECKING:
    from pakt.scheduler import SyncScheduler
    from pakt.wintray import TrayIcon

ICON_PATH = Path(__file__).parent / "assets" / "icon.ico"


class MenuItem(NamedTuple):
    """Menu label with what a click on it runs; without an action it shows gray."""

    text: str
    action: Callable[[], None] | None = None


class PaktTray:
    """Tray icon; it looks up the scheduler and newer release on demand, as both come later."""

    def __init__(
        self,
        web_url: str = "http://localhost:8080",
        sync_callback: Callable[[], None] | None = None,
        shutdown_callback: Callable[[], None] | None = None,
        scheduler_getter: Callable[[], "SyncScheduler | None"] | None = None,
        update_getter: Callable[[], str | None] | None = None,
    ) -> None:
        self.web_url = web_url
        self.sync_callback = sync_callback
        self.shutdown_callback = shutdown_callback
        self.scheduler_getter = scheduler_getter
        self.update_getter = update_getter
        self._icon: TrayIcon | None = None

    def _open_web_ui(self) -> None:
        """Open the web UI in the default browser."""
        webbrowser.open(self.web_url)

    def _trigger_sync(self) -> None:
        """Trigger a sync through the callback the app supplied."""
        if self.sync_callback:
            self.sync_callback()

    def _exit(self) -> None:
        """Exit the application: remove the icon, then run the shutdown callback."""
        self.stop()
        if self.shutdown_callback:
            self.shutdown_callback()

    def _next_sync_text(self) -> str | None:
        """Menu label showing when the next scheduled sync lands, or None without one."""
        scheduler = self.scheduler_getter() if self.scheduler_getter else None
        next_run = scheduler.next_run if scheduler and scheduler.is_enabled else None
        return f"Next sync: {next_run.astimezone():%H:%M}" if next_run else None

    def _newer_version(self) -> str | None:
        """Newer pakt release the update check found, or None."""
        return self.update_getter() if self.update_getter else None

    def _open_release(self) -> None:
        """Open the newer release's notes in the default browser."""
        newer = self._newer_version()
        if newer:
            webbrowser.open(updates.release_url(newer))

    def _get_menu(self) -> list[MenuItem | None]:
        """Get the menu as it stands now, None marking a separator."""
        next_sync = self._next_sync_text()
        newer = self._newer_version()
        return [
            MenuItem("Open Web UI", self._open_web_ui),
            MenuItem("Sync Now", self._trigger_sync),
            None,
            *([MenuItem(next_sync)] if next_sync else []),
            *([MenuItem(f"Update available: {newer}", self._open_release)] if newer else []),
            MenuItem("Exit", self._exit),
        ]

    def start(self) -> None:
        """Start the tray icon, which runs on a thread of its own; Windows only."""
        from pakt.wintray import TrayIcon

        icon = TrayIcon(ICON_PATH, "Pakt - Plex/Trakt Sync", self._get_menu)
        icon.start()
        self._icon = icon

    def notify(self, message: str) -> None:
        """Notify the user with a Windows notification titled Pakt, when the icon is up."""
        if self._icon:
            self._icon.notify(message, "Pakt")

    def stop(self) -> None:
        """Stop the tray icon and take it off the taskbar."""
        if self._icon:
            self._icon.stop()
            self._icon = None
