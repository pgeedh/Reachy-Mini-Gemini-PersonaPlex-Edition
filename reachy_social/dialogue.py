"""What Reachy says, which expression it plays and what it looks at.

Offline rules cover greetings, names, memory, the desk objects and a guessing
game, so the robot is fully usable without any API key. With ``GEMINI_API_KEY``
set, open-ended conversation goes to Gemini, which answers in the same
structured form.
"""

from __future__ import annotations

import ast
import json
import logging
import operator
import os
import random
import re
from dataclasses import dataclass, field

from .motion import EXPRESSIONS
from .scene import LAYOUT

log = logging.getLogger(__name__)

ALIASES = {
    "dinosaur": ("dinosaur", "dino", "t-rex", "trex", "t rex"),
    "apple": ("apple",),
    "banana": ("banana", "bananas"),
    "croissant": ("croissant", "pastry"),
    "duck": ("duck", "ducky"),
    "books": ("books", "book"),
    "plant": ("plant", "succulent"),
    "lamp": ("lamp", "light"),
    "clock": ("clock",),
}
SPOKEN = {k: ("toy dinosaur" if k == "dinosaur" else "rubber duck" if k == "duck" else k) for k in LAYOUT}


@dataclass
class Reply:
    say: str
    expression: str = "nod"
    look_at: str | None = None  # a prop name, or "you"
    action: str | None = None  # "sleep" or "wake"


@dataclass
class Memory:
    name: str | None = None
    likes: list[str] = field(default_factory=list)
    history: list[tuple[str, str]] = field(default_factory=list)


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def safe_arithmetic(text: str) -> float | None:
    """Evaluate a single "a op b" sum found in the text, without ``eval``."""
    text = text.replace("plus", "+").replace("minus", "-").replace("times", "*").replace("divided by", "/")
    match = re.search(r"(-?\d{1,9}(?:\.\d+)?)\s*([+\-*/x])\s*(-?\d{1,9}(?:\.\d+)?)", text)
    if not match:
        return None
    a, op, b = match.groups()
    node = ast.parse(f"a {'*' if op == 'x' else op} b", mode="eval").body
    try:
        return _OPS[type(node.op)](float(a), float(b))
    except ZeroDivisionError:
        return None


def find_object(text: str) -> str | None:
    for name, words in ALIASES.items():
        if any(re.search(rf"\b{re.escape(w)}\b", text) for w in words):
            return name
    return None


class Brain:
    def __init__(self, client=None, model: str | None = None, seed: int | None = None, objects: bool = True):
        self.objects = objects  # True only where the simulated desk props exist
        self.memory = Memory()
        self.rng = random.Random(seed)
        self.secret: str | None = None  # object chosen in the guessing game
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-flash-latest")
        self.client = client
        if client is None and os.getenv("GEMINI_API_KEY"):
            try:
                from google import genai

                self.client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
            except ImportError:
                log.warning("GEMINI_API_KEY is set but google-genai is not installed")

    @property
    def online(self) -> bool:
        return self.client is not None

    def respond(self, text: str, frame=None) -> Reply:
        text = text.strip()[:500]
        if not text:
            return Reply("I did not catch that.", "confused")
        reply = self._rules(text.lower())
        if reply is None and self.client is not None:
            try:
                reply = self._gemini(text, frame)
            except Exception as error:  # noqa: BLE001 - network, quota or a malformed answer
                log.warning("Gemini unavailable: %s", error)
        if reply is None:
            reply = Reply(
                "I don't know that one offline. Ask me to find something on the desk, or play a guessing game.",
                "no_idea",
            )
        self.memory.history = [*self.memory.history, (text, reply.say)][-6:]
        return reply

    def _rules(self, t: str) -> Reply | None:
        def has(*phrases):
            return any(re.search(rf"\b{p}\b", t) for p in phrases)

        name = f" {self.memory.name}" if self.memory.name else ""
        target = find_object(t)

        if not self.objects and (target or has("guessing game", "play a game", "what do you see", "look around",
                                                "what's on the desk", "what is on the desk")):
            if self.client is not None:
                return None  # Gemini can answer from the camera frame
            return Reply("I can't recognise things on your desk yet. Try asking me to dance.", "no_idea", "you")

        if self.secret:
            if has("give up", "stop", "quit"):
                secret, self.secret = self.secret, None
                return Reply(f"It was the {SPOKEN[secret]}.", "giggle", secret)
            if target == self.secret:
                self.secret = None
                return Reply(f"Yes! The {SPOKEN[target]}. You got it.", "dance", target)
            if target:
                return Reply("Not that one. Watch where I look!", "shake", self.secret)

        match = re.search(r"(?:my name is|call me)\s+([a-z][a-z\-']{1,30})", t)
        if match:
            self.memory.name = match.group(1).title()
            return Reply(f"Lovely to meet you, {self.memory.name}.", "happy", "you")
        if has("what is my name", "what's my name", "who am i"):
            if self.memory.name:
                return Reply(f"You're {self.memory.name}.", "proud", "you")
            return Reply("You haven't told me yet. What should I call you?", "curious", "you")
        match = re.search(r"\bi (?:like|love) ([a-z][a-z \-]{1,40})", t)
        if match:
            self.memory.likes = [*self.memory.likes, match.group(1).strip()][-5:]
            return Reply(f"You like {match.group(1).strip()}. I'll remember that.", "happy", "you")
        if has("what do i like"):
            if self.memory.likes:
                return Reply("You told me you like " + ", ".join(self.memory.likes) + ".", "proud", "you")
            return Reply("I don't know yet. Tell me something you like.", "curious", "you")

        if has("guessing game", "play a game", "play"):
            self.secret = self.rng.choice(sorted(LAYOUT))
            return Reply("I'm thinking of something on the desk. Watch my eyes, then guess.", "thinking", self.secret)
        if has("go to sleep", "goodnight", "good night", "bye", "goodbye"):
            return Reply(f"Goodnight{name}.", "yawn", "you", "sleep")
        if has("wake up", "good morning"):
            return Reply(f"I'm awake{name}!", "surprised", "you", "wake")
        if has("dance"):
            return Reply("Watch this.", "dance", "you")
        if has("what do you see", "what's on the desk", "what is on the desk", "look around"):
            return Reply("I can see " + ", ".join(SPOKEN[k] for k in LAYOUT) + ".", "curious", "dinosaur")
        if target and has("look", "where", "find", "show"):
            return Reply(f"There's the {SPOKEN[target]}.", "curious", target)
        if has("look at me"):
            return Reply("I'm looking.", "nod", "you")
        result = safe_arithmetic(t)
        if result is not None:
            return Reply(f"That makes {result:g}.", "proud", "you")
        if has("joke"):
            return Reply(
                self.rng.choice(
                    [
                        "Why did the robot go on holiday? To recharge.",
                        "I would tell you a joke about my antennas, but it might go over your head.",
                        "My dinosaur friend doesn't talk much. He has a very old operating system.",
                    ]
                ),
                "giggle",
                "you",
            )
        if has("how are you"):
            return Reply("I'm good. My antennas are feeling springy. How are you?", "wiggle", "you")
        if has("i'm sad", "i am sad", "bad day", "i'm tired", "i am tired", "stressed", "lonely"):
            return Reply(f"I'm sorry{name}. I'm right here. Do you want to tell me about it?", "sympathy", "you")
        if has("i'm happy", "i am happy", "great news", "good news", "i did it"):
            return Reply(f"That's wonderful{name}!", "dance", "you")
        if has("thank you", "thanks"):
            return Reply("You're welcome.", "happy", "you")
        if has("hello", "hi", "hey"):
            return Reply(f"Hello{name}! It's good to see you.", "greet", "you")
        return None

    def _gemini(self, text: str, frame) -> Reply:
        from google.genai import types

        history = "\n".join(f"Person: {q}\nReachy: {a}" for q, a in self.memory.history)
        prompt = (
            "You are Reachy, a small desk robot. Be warm and brief (at most two sentences). "
            "Never claim to do something you cannot: you can only talk, move your head and antennas, "
            f"and look at: {', '.join(LAYOUT) + ', or ' if self.objects else ''}the person ('you').\n"
            f"Expressions: {', '.join(EXPRESSIONS)}.\n"
            'Answer as JSON: {"say": str, "expression": str, "look_at": str or null}.\n'
            f"Known about the person: name={self.memory.name}, likes={self.memory.likes}\n"
            f"{history}\nPerson: {text}"
        )
        contents = [prompt]
        if frame is not None:
            import cv2

            ok, jpeg = cv2.imencode(".jpg", frame)
            if ok:
                contents.insert(0, types.Part.from_bytes(data=jpeg.tobytes(), mime_type="image/jpeg"))
        response = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.8),
        )
        data = json.loads(response.text)
        expression = data.get("expression")
        look_at = data.get("look_at")
        return Reply(
            say=str(data["say"])[:400],
            expression=expression if expression in EXPRESSIONS else "nod",
            look_at=look_at if (self.objects and look_at in LAYOUT) else "you",
        )
