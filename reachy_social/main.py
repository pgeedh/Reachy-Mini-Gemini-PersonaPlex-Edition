"""Entry point for the Reachy Mini dashboard."""

from __future__ import annotations

import threading

from reachy_mini import ReachyMini, ReachyMiniApp

from . import robot
from .speech import Speaker
from .web import add_routes


class ReachySocial(ReachyMiniApp):
    # Settings page with chat and expressions. 0.0.0.0 so it opens from other devices on your network.
    custom_app_url: str | None = "http://0.0.0.0:8042"

    def run(self, reachy_mini: ReachyMini, stop_event: threading.Event) -> None:
        companion, speaker = robot.companion_for_robot(), Speaker()
        if self.settings_app is not None:
            add_routes(self.settings_app, companion, on_say=speaker.speak)
        robot.run(reachy_mini, stop_event, companion, speaker=speaker)


if __name__ == "__main__":
    app = ReachySocial()
    try:
        app.wrapped_run()
    except KeyboardInterrupt:
        app.stop()
