"""Entry point for the Reachy Mini app store / dashboard."""

from __future__ import annotations

import threading

from reachy_mini import ReachyMini, ReachyMiniApp

from . import robot


class ReachySocialGaze(ReachyMiniApp):
    def run(self, reachy_mini: ReachyMini, stop_event: threading.Event) -> None:
        robot.run(reachy_mini, stop_event)


if __name__ == "__main__":
    app = ReachySocialGaze()
    try:
        app.wrapped_run()
    except KeyboardInterrupt:
        app.stop()
