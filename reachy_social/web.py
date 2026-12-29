"""Browser dashboard for the simulator: live view, chat and the latency playground."""

from __future__ import annotations

import io
import math
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field

from .companion import Companion, angles_to
from .gaze import CONTROLLERS
from .motion import EXPRESSIONS
from .pose import CONTROL_DT

PAGE = Path(__file__).parent / "static" / "index.html"


class Chat(BaseModel):
    text: str = Field(max_length=500)


class Settings(BaseModel):
    controller: str | None = None
    latency_ms: float | None = Field(None, ge=0, le=2000)
    person_yaw: float | None = Field(None, ge=-45, le=45)
    walking: bool | None = None


class Name(BaseModel):
    name: str


class World:
    """Owns the simulator. All MuJoCo calls happen on one thread, as OpenGL requires."""

    def __init__(self):
        self.companion = Companion()
        self.walking = True
        self.person_yaw = 0.0
        self.jpeg = b""
        self.error_deg = 0.0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _person(self, t: float) -> np.ndarray:
        if self.walking:
            self.person_yaw = 32 * math.sin(2 * math.pi * 0.11 * t)
        yaw = math.radians(self.person_yaw)
        return np.array([0.55 * math.cos(yaw), 0.55 * math.sin(yaw), 0.30])

    def _run(self) -> None:
        from .sim import SimRobot, hero_camera

        robot = SimRobot()
        tick = 0
        next_time = time.perf_counter()
        while not self.stop.is_set():
            person = self._person(robot.time)
            robot.set_visitor(person)
            gaze = robot.gaze()
            robot.apply(self.companion.tick(gaze, person))
            robot.step()
            error = float(np.hypot(*(angles_to(person) - gaze)))
            self.error_deg += 0.05 * (error - self.error_deg)
            tick += 1
            if tick % 3 == 0:
                buffer = io.BytesIO()
                Image.fromarray(robot.render(960, 540, hero_camera(135, -24, 1.0))).save(buffer, "JPEG", quality=82)
                self.jpeg = buffer.getvalue()
            next_time += CONTROL_DT
            delay = next_time - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_time = time.perf_counter()  # rendering fell behind; do not spiral
        robot.close()


def add_routes(app: FastAPI, companion: Companion, world: World | None = None, on_say=None) -> None:
    """Chat, expression and settings endpoints. ``world`` is None on a real robot."""
    c = companion

    @app.get("/state")
    def state():
        data = {
            "simulated": world is not None,
            "controller": c.controller_name,
            "controllers": {k: v.label for k, v in CONTROLLERS.items()},
            "focus": c.focus,
            "expression": c.animator.current,
            "expressions": list(EXPRESSIONS),
            "online": c.brain.online,
            "transcript": list(c.transcript),
        }
        if world is not None:
            data |= {
                "latency_ms": c.latency * 1000,
                "walking": world.walking,
                "person_yaw": world.person_yaw,
                "error_deg": world.error_deg,
            }
        return data

    @app.post("/chat")
    def chat(body: Chat):
        reply = c.hear(body.text)
        if on_say:
            on_say(reply.say)
        return reply.__dict__

    @app.post("/express")
    def express(body: Name):
        with c.lock:
            if not c.animator.play(body.name):
                raise HTTPException(404, "unknown expression")
        return {"ok": True}

    @app.post("/settings")
    def settings(body: Settings):
        if body.controller is not None:
            if body.controller not in CONTROLLERS:
                raise HTTPException(404, "unknown controller")
            c.set_controller(body.controller)
        if world is None:
            return {"ok": True}  # latency and the visitor exist only in simulation
        if body.latency_ms is not None:
            c.latency = body.latency_ms / 1000
        if body.walking is not None:
            world.walking = body.walking
        if body.person_yaw is not None:
            world.walking, world.person_yaw = False, body.person_yaw
        return {"ok": True}


def create_app(world: World | None = None) -> FastAPI:
    world = world or World()

    @asynccontextmanager
    async def lifespan(_):
        world.thread.start()
        yield
        world.stop.set()
        world.thread.join(timeout=5)

    app = FastAPI(title="Reachy social gaze", lifespan=lifespan)
    # Local tool: reject other Host headers so web pages cannot reach it by DNS rebinding.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    add_routes(app, world.companion, world)

    @app.get("/video")
    def video():
        def frames():
            while not world.stop.is_set():
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + world.jpeg + b"\r\n"
                time.sleep(0.06)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    return app
