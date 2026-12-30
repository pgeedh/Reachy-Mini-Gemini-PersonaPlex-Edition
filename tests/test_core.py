import numpy as np
import pytest

from reachy_social.companion import Companion, angles_to
from reachy_social.dialogue import Brain, safe_arithmetic
from reachy_social.gaze import CONTROLLERS, Predictive, Stamped
from reachy_social.motion import EXPRESSIONS, Animator
from reachy_social.perception import pixel_to_offset
from reachy_social.pose import LIMITS, Pose
from reachy_social.scene import LAYOUT, object_position
from reachy_social.study import Condition, run_trial, trajectory


@pytest.fixture(scope="module")
def robot():
    from reachy_social.sim import SimRobot

    return SimRobot(furnished=False)


@pytest.mark.parametrize("yaw,pitch", [(0, 0), (30, 0), (-30, 0), (0, 20), (0, -20)])
def test_sim_head_reaches_commanded_gaze(robot, yaw, pitch):
    robot.apply(Pose(yaw=yaw, pitch=pitch))
    robot.step(1.5)
    assert robot.gaze() == pytest.approx([yaw, pitch], abs=1.5)


def test_furnished_scene_compiles_with_every_prop():
    from reachy_social.scene import build_model

    model = build_model()
    for name in LAYOUT:
        assert model.body(f"prop_{name}").id > 0


def test_every_expression_stays_in_limits_and_returns_to_rest():
    animator = Animator(seed=0)
    for name in EXPRESSIONS:
        assert animator.play(name)
        for _ in range(int(animator.duration(name) / 0.02) + 20):
            pose = animator.step(0.02, Pose(yaw=40))
            for key, (low, high) in LIMITS.items():
                assert low <= getattr(pose, key) <= high
        assert animator.current is None
        assert pose.yaw == pytest.approx(40, abs=1)


def test_interrupting_an_expression_does_not_jump():
    animator = Animator(seed=0)
    animator.play("sad")
    previous = None
    for i in range(200):
        if i == 40:
            animator.play("surprised")
        pose = animator.step(0.02, Pose())
        if previous:
            assert abs(pose.left - previous.left) < 30
        previous = pose


def test_pose_stamping_compensates_for_head_motion():
    controller = Stamped()
    controller.sense(0.0, np.array([0.0, 0.0]))
    controller.sense(0.5, np.array([20.0, 0.0]))
    controller.observe(np.array([20.0, 0.0]), captured_at=0.0, now=0.5)
    assert controller.goal == pytest.approx([20, 0])


def test_prediction_leads_a_moving_target():
    controller = Predictive(accel=40, lead=1.0)
    for i in range(40):
        captured = i * 0.1
        controller.sense(captured, np.zeros(2))
        controller.observe(np.array([10 * captured, 0]), captured, captured + 0.3)
    assert controller.target(3.9 + 0.3)[0] == pytest.approx(42, abs=1.5)


def test_trials_are_deterministic_and_latency_hurts(robot):
    base = {"controller": "stamped", "scenario": "smooth", "seed": 3, "duration": 8.0}
    fast = run_trial(Condition(latency=0.0, **base), robot)
    assert run_trial(Condition(latency=0.0, **base), robot) == pytest.approx(fast)
    slow = run_trial(Condition(latency=0.8, **base), robot)
    assert slow["mean_error_deg"] > fast["mean_error_deg"]


def test_trajectories_depend_only_on_scenario_and_seed():
    assert np.array_equal(trajectory("jumps", 4, 5), trajectory("jumps", 4, 5))
    assert not np.array_equal(trajectory("jumps", 4, 5), trajectory("jumps", 5, 5))


@pytest.mark.parametrize("name", CONTROLLERS)
def test_controllers_respect_the_speed_limit(name):
    controller = CONTROLLERS[name]()
    controller.sense(0, np.zeros(2))
    controller.observe(np.array([30.0, 0]), 0, 0)
    assert np.abs(controller.command(0.02, 0.02)).max() <= 4.0 + 1e-9


def test_image_coordinates_map_to_robot_angles():
    assert pixel_to_offset((320, 240), (640, 480), (35, 22)) == pytest.approx([0, 0])
    yaw, pitch = pixel_to_offset((640, 480), (640, 480), (35, 22))
    assert (yaw, pitch) == pytest.approx((-35, 22))


def test_offline_conversation_remembers_and_points():
    brain = Brain(seed=0)
    brain.client = None
    assert "Sam" in brain.respond("My name is Sam").say
    assert "Sam" in brain.respond("what's my name?").say
    assert brain.respond("this is interesting").expression == "no_idea"  # "this" is not "hi"
    assert brain.respond("where is the t-rex?").look_at == "dinosaur"
    assert brain.respond("go to sleep").action == "sleep"


def test_guessing_game_can_be_won():
    brain = Brain(seed=0)
    brain.client = None
    secret = brain.respond("let's play a guessing game").look_at
    wrong = next(n for n in LAYOUT if n != secret)
    assert brain.respond(f"is it the {wrong}?").expression == "shake"
    assert brain.respond(f"the {secret}!").expression == "dance"
    assert brain.secret is None


@pytest.mark.parametrize("text,value", [("what is 6 x 7", 42), ("10 divided by 4", 2.5), ("1 / 0", None)])
def test_arithmetic_without_eval(text, value):
    assert safe_arithmetic(text) == value


class FakeModels:
    def __init__(self, text):
        self.text = text

    def generate_content(self, **_):
        return type("Response", (), {"text": self.text})()


@pytest.mark.parametrize(
    "answer,expected",
    [
        ('{"say": "Hmm", "expression": "curious", "look_at": "apple"}', ("curious", "apple")),
        ('{"say": "Hmm", "expression": "backflip", "look_at": "moon"}', ("nod", "you")),
        ("not json", ("no_idea", None)),
    ],
)
def test_model_answers_are_validated(answer, expected):
    pytest.importorskip("google.genai")
    client = type("Client", (), {"models": FakeModels(answer)})()
    reply = Brain(client=client).respond("tell me about the universe")
    assert (reply.expression, reply.look_at) == expected


def test_companion_looks_at_objects_then_returns_to_the_person():
    brain = Brain(seed=0)
    brain.client = None
    companion = Companion(brain, seed=0)
    person, gaze = np.array([0.55, 0.0, 0.3]), np.zeros(2)
    companion.hear("find the dinosaur")
    for _ in range(100):
        companion.tick(gaze, person)
    assert companion.controller.output == pytest.approx(angles_to(object_position("dinosaur")), abs=1)
    for _ in range(200):
        companion.tick(gaze, person)
    assert companion.focus == "you"


def test_web_dashboard_api():
    from fastapi.testclient import TestClient

    from reachy_social.web import create_app

    client = TestClient(create_app())  # not entered, so no simulator thread starts
    assert "Reachy social gaze" in client.get("/").text
    assert client.post("/chat", json={"text": "hello"}).json()["expression"] == "greet"
    assert client.post("/settings", json={"controller": "naive", "latency_ms": 400}).status_code == 200
    assert client.get("/state").json()["latency_ms"] == 400
    assert client.post("/settings", json={"latency_ms": 1e9}).status_code == 422
    assert client.post("/express", json={"name": "nope"}).status_code == 404
    assert client.get("/state", headers={"host": "evil.example"}).status_code == 400


def test_real_robot_never_points_at_simulated_props():
    brain = Brain(objects=False)
    brain.client = None
    for text in ("find the dinosaur", "let's play a guessing game", "what do you see"):
        assert brain.respond(text).look_at == "you"
    assert brain.secret is None


def test_robot_settings_page_api():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from reachy_social.web import add_routes

    spoken = []
    app = FastAPI()
    add_routes(app, Companion(Brain(objects=False), seed=0), on_say=spoken.append)
    client = TestClient(app)
    assert client.get("/state").json()["simulated"] is False
    client.post("/chat", json={"text": "hello"})
    assert spoken
    assert client.post("/settings", json={"latency_ms": 400}).status_code == 200


def test_a_slow_startup_move_does_not_crash_the_app():
    from reachy_social import robot

    calls = []

    class SlowMini:
        def goto_target(self, **kwargs):
            calls.append(kwargs)
            raise TimeoutError("Task did not complete in time.")

    robot.ease_to_neutral(SlowMini())
    assert len(calls) == 1  # the move was really attempted


@pytest.mark.parametrize("side", [34, -34])
def test_web_playground_turns_to_a_visitor_who_jumps(side):
    import json

    from reachy_social.browser import Playground

    playground = Playground(seed=0)
    for yaw in (-side, side):
        for _ in range(150):
            pose = json.loads(playground.step(yaw))
    assert pose["yaw"] == pytest.approx(side, abs=4)
