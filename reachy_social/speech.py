"""Optional speech in and out. Both degrade to silence if unsupported."""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading

log = logging.getLogger(__name__)


class Speaker:
    """Offline text to speech with the system voice (``say`` on macOS, ``espeak`` on Linux)."""

    def __init__(self):
        self.command = shutil.which("say") or shutil.which("espeak")
        self.busy = threading.Event()
        self._lock = threading.Lock()

    def speak(self, text: str) -> None:
        if not self.command or not text:
            return
        self.busy.set()  # set before the thread starts so the microphone mutes at once
        threading.Thread(target=self._run, args=(text,), daemon=True).start()

    def _run(self, text: str) -> None:
        with self._lock:
            try:
                # Text goes in on stdin, so it can never be read as an option or by a shell.
                args = [self.command] if self.command.endswith("say") else [self.command, "--stdin"]
                subprocess.run(args, input=text, text=True, timeout=60, check=False)
            finally:
                self.busy.clear()


WAKE_WORDS = ("reachy", "richie", "ritchie", "hello", "hey")


def listen_forever(on_text, speaker: Speaker, stop: threading.Event) -> None:
    """Call ``on_text`` for each phrase addressed to the robot.

    Audio is sent to Google's web speech API for transcription. After a wake
    word the conversation stays open for 30 seconds of follow-ups.
    """
    import time

    try:
        import speech_recognition as sr

        microphone = sr.Microphone()
    except (ImportError, AttributeError, OSError) as error:
        log.warning("Voice input unavailable (install the 'voice' extra): %s", error)
        return
    recognizer = sr.Recognizer()
    open_until = 0.0
    with microphone as source:
        recognizer.adjust_for_ambient_noise(source, duration=1.0)
        while not stop.is_set():
            try:
                audio = recognizer.listen(source, timeout=2, phrase_time_limit=8)
                if speaker.busy.is_set():
                    continue  # do not answer our own voice
                text = recognizer.recognize_google(audio)
            except (sr.WaitTimeoutError, sr.UnknownValueError):
                continue
            except sr.RequestError as error:
                log.warning("Speech service error: %s", error)
                stop.wait(5)
                continue
            if time.time() < open_until or any(w in text.lower().split() for w in WAKE_WORDS):
                open_until = time.time() + 30
                on_text(text)
