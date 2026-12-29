"""Render the demo media used in the README."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .companion import Companion, angles_to
from .sim import CONTROL_DT, SimRobot, hero_camera

EVERY = 4  # control ticks per video frame (12.5 fps)


def _font(size: int):
    return ImageFont.load_default(size)


def _caption(frame: np.ndarray, text: str) -> Image.Image:
    image = Image.fromarray(frame)
    draw = ImageDraw.Draw(image, "RGBA")
    w, h = image.size
    draw.rectangle([0, h - 44, w, h], fill=(0, 0, 0, 150))
    draw.text((w / 2, h - 22), text, font=_font(20), fill="white", anchor="mm")
    return image


def _save_gif(frames: list[Image.Image], path: Path) -> None:
    # One shared palette, sampled across the whole clip so small colourful props survive.
    samples = frames[:: max(1, len(frames) // 6)]
    sheet = Image.new("RGB", (samples[0].width, samples[0].height * len(samples)))
    for i, sample in enumerate(samples):
        sheet.paste(sample, (0, i * sample.height))
    palette = sheet.quantize(255, method=Image.MEDIANCUT)
    quantised = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    quantised[0].save(
        path,
        save_all=True,
        append_images=quantised[1:],
        duration=int(EVERY * CONTROL_DT * 1000),
        loop=0,
        optimize=True,
    )


def _visitor(t: float) -> np.ndarray:
    yaw = np.deg2rad(30 * np.sin(2 * np.pi * 0.16 * t))
    return np.array([0.55 * np.cos(yaw), 0.55 * np.sin(yaw), 0.30])


def interaction(out: Path, robot: SimRobot) -> None:
    script = {
        0.5: "hello",
        3.5: "my name is Sam",
        6.5: "find the dinosaur",
        10.0: "where is the duck?",
        13.5: "good news",
    }
    companion = Companion(seed=1)
    frames, caption, tick = [], "", 0
    while tick * CONTROL_DT < 18.0:
        now = tick * CONTROL_DT
        for at, line in list(script.items()):
            if now >= at:
                reply = companion.hear(line)
                caption = f"“{line}”  ->  {reply.say}"
                del script[at]
        person = _visitor(now * 0.5)
        robot.set_visitor(person)
        robot.apply(companion.tick(robot.gaze(), person))
        robot.step()
        if tick % EVERY == 0:
            frames.append(_caption(robot.render(720, 405, hero_camera(168, -18, 0.8)), caption))
        tick += 1
    _save_gif(frames, out / "interaction.gif")


def _trace(width: int, height: int, person: list[float], head: list[float], total: int) -> Image.Image:
    """Person and head yaw over time: the gap between the lines is the gaze error."""
    image = Image.new("RGB", (width, height), (24, 22, 19))
    draw = ImageDraw.Draw(image)
    for values, colour in ((person, (255, 140, 51)), (head, (240, 240, 240))):
        points = [
            (i / total * width, height / 2 - v / 45 * (height / 2 - 6)) for i, v in enumerate(values)
        ]
        if len(points) > 1:
            draw.line(points, fill=colour, width=2)
    draw.text((8, 4), "person", font=_font(14), fill=(255, 140, 51))
    draw.text((70, 4), "head", font=_font(14), fill=(240, 240, 240))
    return image


def latency(out: Path, robot: SimRobot) -> None:
    """Side by side: the same visitor, 400 ms latency, two controllers."""
    import mujoco

    ticks = int(14.0 / CONTROL_DT)
    sides = []
    for name, label in (("stamped", "Pose-stamped"), ("predictive", "With prediction")):
        mujoco.mj_resetData(robot.model, robot.data)
        companion = Companion(controller=name, seed=1)
        companion.latency = 0.4
        frames, person_yaw, head_yaw = [], [], []
        for tick in range(ticks):
            person = _visitor(tick * CONTROL_DT)
            robot.set_visitor(person)
            gaze = robot.gaze()
            person_yaw.append(angles_to(person)[0])
            head_yaw.append(gaze[0])
            robot.apply(companion.tick(gaze, person))
            robot.step()
            if tick % EVERY == 0:
                canvas = Image.new("RGB", (480, 440))
                view = robot.render(480, 300, hero_camera(180, -30, 0.95))
                canvas.paste(_caption(view, f"{label} (400 ms latency)"), (0, 0))
                canvas.paste(_trace(480, 140, person_yaw, head_yaw, ticks), (0, 300))
                frames.append(canvas)
        sides.append(frames)
    joined = []
    for left, right in zip(*sides):
        canvas = Image.new("RGB", (964, 440), "white")
        canvas.paste(left, (0, 0))
        canvas.paste(right, (484, 0))
        joined.append(canvas)
    _save_gif(joined, out / "latency.gif")


def main(out: Path = Path("docs/media")) -> None:
    out.mkdir(parents=True, exist_ok=True)
    robot = SimRobot()
    Image.fromarray(robot.render(1600, 900)).save(out / "scene.png", optimize=True)
    interaction(out, robot)
    latency(out, robot)
    robot.close()
    print(f"media written to {out}")
