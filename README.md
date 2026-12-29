# Reachy Mini Social Gaze

How much perception latency can a robot's gaze tolerate? A reproducible MuJoCo study, plus a companion app
that uses the answer, for [Reachy Mini](https://github.com/pollen-robotics/reachy_mini).

![The simulated desk](docs/media/scene.png)

![400 ms latency, two controllers](docs/media/latency.gif)

## What we found

| Situation | Best of the controllers tested |
|---|---|
| Person moving smoothly, 50 to 400 ms latency | Kalman prediction |
| Person moving suddenly, up to 800 ms | Pose-stamping |
| Slow (3 Hz) or noisy detector | Pose-stamping or naive; prediction gets much worse |
| Smooth motion, 800 ms or more | None beats standing still |

Simulation only, with a modelled detector and no user study. Method, numbers and limits are in the
[report](docs/REPORT.md).

## How it works

One loop runs 50 times a second. The same code drives the simulator and the robot.

```mermaid
flowchart TD
    person(["Person"]) --> detect["Detector<br/>sim: modelled, 10 Hz with noise<br/>robot: camera + face detection"]
    detect -- "offset from view centre,<br/>arrives late" --> gaze["Gaze controller<br/>looks up where the head was<br/>when the frame was taken"]

    words(["Speech or text"]) --> brain["Dialogue<br/>offline rules, optional Gemini"]
    brain -- "reply" --> voice(["Voice or chat"])
    brain -- "look at an object" --> gaze
    brain -- "expression" --> anim["Animator<br/>gaze + expression + breathing"]

    gaze -- "head yaw and pitch" --> anim
    anim -- "safety limits" --> pose["Head, antenna and body pose"]
    pose --> sim["Simulator<br/>official IK + MuJoCo"]
    pose --> real["Reachy Mini<br/>SDK / daemon"]
    sim -. "measured head pose" .-> gaze
    real -. "measured head pose" .-> gaze
```

The dotted feedback is what makes latency manageable: a detection describes the past, so the controller
adds its offset to where the head pointed **then**, not where it points now. The prediction controller goes
one step further and estimates where the person has moved since.

## Quick start

No robot and no API key needed. Python 3.10 or newer.

```bash
git clone https://github.com/pgeedh/Reachy-Mini-Gemini-PersonaPlex-Edition.git reachy-mini-social-gaze
cd reachy-mini-social-gaze
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
reachy-social web        # open http://127.0.0.1:8080
```

In the dashboard you can talk to the robot, trigger expressions, move the visitor, and change the latency
and controller while watching the gaze error. On a headless Linux machine set `MUJOCO_GL=egl`.

## Talking to it

![An interaction](docs/media/interaction.gif)

Works offline:

| Say | Reachy |
|---|---|
| "hello", "my name is Sam", "what's my name?" | greets you and remembers |
| "find the dinosaur", "where is the duck?" | looks at it |
| "let's play a guessing game" | picks an object and gives it away with its gaze |
| "dance", "tell me a joke", "good night", "wake up" | does that |
| "I had a bad day", "good news" | responds with matching body language |
| "what is 6 x 7" | answers |

There are 18 expressions, blended on top of the gaze so the robot can nod without looking away, with idle
breathing and antenna flicks. For open-ended chat, `pip install -e ".[llm]"` and set `GEMINI_API_KEY`
(see `.env.example`). Your text, and camera frames on a real robot, are then sent to Google.

`reachy-social chat` runs the conversation in the terminal without the simulator.

## On a real robot

```bash
pip install -e ".[voice]"
reachy-social robot      # add --no-voice to disable the microphone
```

It follows the largest face, using pose-stamping by default. Voice input sends audio to Google's web speech
service. This path has been tested against the official daemon in simulation, **not on physical hardware**,
and the camera field of view in `perception.py` is approximate. Keep the area around the robot clear.

## Reproduce the study

```bash
pip install -e ".[research]"
python research/benchmark.py && python research/analyze.py
```

## Layout

| Path | Contents |
|---|---|
| `reachy_social/` | scene, simulator, gaze controllers, expressions, dialogue, web and robot front ends |
| `research/` | benchmark, analysis, raw trial data and figures |
| `docs/REPORT.md` | the write-up |
| `tools/fetch_assets.py` | rebuilds the 3D props from their sources |
| `tests/` | `pip install -e ".[dev,llm]" && pytest` |

## Upgrading from 1.x

2.0 is a rewrite. The `empath/` and `reachy_mini_empath/` packages and the launch scripts are replaced by
`reachy_social` and the `reachy-social` command. The "PersonaPlex" name was dropped: the old code did not run
the PersonaPlex-7B model. See the [release notes](docs/release-notes/v2.0.0.md).

## Credits and licences

Code: MIT ([LICENSE](LICENSE)). 3D props: see [ASSETS.md](ASSETS.md). The robot model is loaded from the
`reachy_mini` package by Pollen Robotics under its own licence.

Built by Pruthvi Geedh.
