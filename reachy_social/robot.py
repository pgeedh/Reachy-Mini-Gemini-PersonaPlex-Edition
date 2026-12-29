"""Drive a real Reachy Mini (or the official daemon) with the companion loop."""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from .companion import Companion
from .dialogue import Brain
from .perception import FaceDetector
from .pose import CONTROL_DT, Pose
from .speech import Speaker, listen_forever

log = logging.getLogger(__name__)


def measured_gaze(mini) -> np.ndarray:
    forward = mini.get_current_head_pose()[:3, 0]
    return np.rad2deg([np.arctan2(forward[1], forward[0]), -np.arcsin(np.clip(forward[2], -1, 1))])


def send(mini, pose: Pose) -> None:
    mini.set_target(
        head=pose.head_matrix(),
        antennas=np.deg2rad([pose.right, pose.left]),
        body_yaw=float(np.deg2rad(pose.body)),
    )


def ease_to_neutral(mini) -> None:
    """A smooth move to neutral. Never fatal: a cold start can exceed the SDK's short timeout."""
    try:
        mini.goto_target(head=Pose().head_matrix(), antennas=[0.0, 0.0], duration=1.0)
    except Exception as error:  # noqa: BLE001 - the control loop works without this move
        log.warning("Could not ease to the neutral pose: %s", error)


def companion_for_robot() -> Companion:
    return Companion(Brain(objects=False))


def run(
    mini,
    stop: threading.Event,
    companion: Companion | None = None,
    voice: bool = True,
    speaker: Speaker | None = None,
) -> None:
    companion = companion or companion_for_robot()
    companion.latency = 0.0  # real detections carry their own delay
    speaker = speaker or Speaker()

    def see():
        detector = FaceDetector()
        while not stop.is_set():
            captured_at = companion.time
            frame = mini.media.get_frame()
            offset = None if frame is None else detector.offset(frame)
            if offset is not None:
                with companion.lock:
                    companion.detect(offset, captured_at)
            stop.wait(0.05)

    def heard(text: str) -> None:
        frame = mini.media.get_frame()
        speaker.speak(companion.hear(text, frame).say)

    ease_to_neutral(mini)  # before the camera thread, so nothing competes with the move
    threading.Thread(target=see, daemon=True).start()
    if voice:
        threading.Thread(target=listen_forever, args=(heard, speaker, stop), daemon=True).start()

    while not stop.is_set():
        started = time.perf_counter()
        send(mini, companion.tick(measured_gaze(mini)))
        time.sleep(max(0.0, CONTROL_DT - (time.perf_counter() - started)))
    ease_to_neutral(mini)
