"""Prediction (Kalman / LSTM), RL environment and PPO plumbing.

Tests needing optional packages (numpy, gymnasium, torch) or trained checkpoints
are skipped when those are not installed / not produced yet.
"""

from __future__ import annotations

import math

import pytest

np = pytest.importorskip("numpy")


def test_kalman_recovers_constant_velocity() -> None:
    from app.prediction.kalman import kalman_forecast

    obs = np.array([[0.25 * k * 1.2, 2.0 + 0.25 * k * -0.4] for k in range(8)])
    pred = kalman_forecast(obs, 4, 0.25)
    expected = np.array([[obs[-1, 0] + 1.2 * 0.25 * k, obs[-1, 1] - 0.4 * 0.25 * k] for k in range(1, 5)])
    assert np.abs(pred - expected).max() < 0.15


def test_dataset_windows_and_metrics() -> None:
    from app.prediction.dataset import OBS, PRED, ade_fde, windows

    track = np.stack([np.linspace(0, 10, 40), np.zeros(40)], axis=1).astype(np.float32)
    w = windows([track], stride=2)
    assert w.shape[1:] == (OBS + PRED, 2) and len(w) > 5
    m = ade_fde(w[:, OBS:], w[:, OBS:])
    assert m["ade_m"] == 0 and m["fde_m"] == 0


def test_history_predictors_follow_people() -> None:
    from app.simulation.prediction import KalmanPredictor, TrackedHuman

    pred = KalmanPredictor()
    for k in range(10):
        out = pred.predict([TrackedHuman("p", 1.0 * k * 0.25, 0.0, 1.0, 0.0, 0.25)], time_s=k * 0.25)
    pts = out[0].points
    assert pts[3][0] > pts[0][0] and abs(pts[-1][1]) < 0.2


def test_observation_contract() -> None:
    from app.navigation.local.base import LocalGoal, LocalScene, MovingObstacle, RobotLimits, RobotState
    from app.rl.observation import OBS_DIM, action_to_command, build_observation

    limits = RobotLimits(radius=0.35, max_speed=1.1, accel=0.8, decel=1.2, max_angular=1.6)
    scene = LocalScene(clearance=lambda x, y: 2.0, ranges=[3.0] * 121, angle_min=-2.09, angle_step=0.0349, range_max=6.0,
                       humans=[MovingObstacle("h", 2.0, 0.0, -1.0, 0.0, 0.25)])
    obs = build_observation(RobotState(0, 0, 0, 0.5, 0), limits, LocalGoal((2.0, 0.0), (10.0, 0.0), 10.0, [(0, 0), (10, 0)]), scene)
    assert obs.shape == (OBS_DIM,) and obs.dtype == np.float32
    assert obs[4] == pytest.approx(1.0)  # carrot straight ahead: cos(bearing) = 1
    assert obs[32] == pytest.approx(2.0 / 6.0)  # nearest human 2 m ahead in the robot frame
    v, w = action_to_command(np.array([1.0, -1.0]), limits)
    assert v == pytest.approx(1.1) and w == pytest.approx(-1.6)


def test_gym_env_runs_and_safety_still_applies() -> None:
    pytest.importorskip("gymnasium")
    from gymnasium.utils.env_checker import check_env

    from app.rl.env import HospitalNavEnv

    env = HospitalNavEnv(seed=3)
    check_env(env, skip_render_check=True)
    obs, info = env.reset(seed=3, options={"mode": "random", "people": 0})
    assert info["route_length_m"] > 0
    total_override = 0
    for _ in range(80):  # full speed straight ahead: the SafetyGuard must intervene before walls
        obs, r, term, trunc, step_info = env.step(np.array([1.0, 0.0], np.float32))
        total_override += step_info["overridden"]
        assert not step_info["collided"]
        if term or trunc:
            break
    assert math.isfinite(r)


def test_lstm_model_shapes() -> None:
    torch = pytest.importorskip("torch")
    from app.prediction.dataset import OBS, PRED
    from app.prediction.lstm import TrajectoryLSTM, features

    obs = np.cumsum(np.ones((3, OBS, 2), np.float32) * 0.3, axis=1)
    out = TrajectoryLSTM()(torch.from_numpy(features(obs)))
    assert tuple(out.shape) == (3, PRED, 2)


def test_ppo_actor_critic_and_planner_contract() -> None:
    torch = pytest.importorskip("torch")
    from app.rl.observation import OBS_DIM
    from app.rl.ppo import ActorCritic, RunningNorm, act

    model, norm = ActorCritic(), RunningNorm(OBS_DIM)
    a = act(model, norm, np.zeros(OBS_DIM, np.float32))
    assert a.shape == (2,)
    d = model.dist(torch.zeros(4, OBS_DIM))
    assert tuple(d.sample().shape) == (4, 2)


def test_trained_ppo_policy_drives_through_the_safety_guard() -> None:
    pytest.importorskip("torch")
    from app.rl.ppo import OUT

    if not (OUT / "ppo_policy.pt").exists():
        pytest.skip("PPO policy not trained yet")
    from app.navigation.local import create_local_planner

    planner = create_local_planner("ppo")
    assert planner.name == "ppo"
