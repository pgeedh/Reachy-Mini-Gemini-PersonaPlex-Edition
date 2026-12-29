"""Command line: ``reachy-social web | chat | record | robot``."""

from __future__ import annotations

import argparse
import logging
import threading
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(prog="reachy-social", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    web = sub.add_parser("web", help="simulator with a browser dashboard")
    web.add_argument("--port", type=int, default=8080)
    sub.add_parser("chat", help="text chat in the terminal, no simulator")
    record = sub.add_parser("record", help="render the demo GIFs and screenshot")
    record.add_argument("--out", type=Path, default=Path("docs/media"))
    real = sub.add_parser("robot", help="run on a Reachy Mini or its daemon")
    real.add_argument("--no-voice", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    if args.command == "web":
        import uvicorn

        from .web import create_app

        print(f"Open http://127.0.0.1:{args.port}")
        # A video stream never ends on its own, so bound the shutdown wait.
        uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=2)
    elif args.command == "chat":
        from .dialogue import Brain

        brain = Brain()
        print(f"Reachy ({'Gemini' if brain.online else 'offline'}). Ctrl-D to leave.")
        while True:
            try:
                text = input("you> ")
            except (EOFError, KeyboardInterrupt):
                break
            reply = brain.respond(text)
            look = f", looks at {reply.look_at}" if reply.look_at else ""
            print(f"reachy> {reply.say}   [{reply.expression}{look}]")
    elif args.command == "record":
        from .record import main as record_media

        record_media(args.out)
    else:
        from reachy_mini import ReachyMini

        from . import robot

        stop = threading.Event()
        with ReachyMini() as mini:
            try:
                robot.run(mini, stop, voice=not args.no_voice)
            except KeyboardInterrupt:
                stop.set()


if __name__ == "__main__":
    main()
