"""Gymnasium environment around the MedNav simulator (no external robotics simulator).

The policy acts as the *local planner*: every control step (0.1 s = 2 simulation
ticks) it outputs (v, omega). Everything else is the unchanged simulator: A* global
route, pedestrians, runtime obstacles, lidar, prediction, the decision layer and the
independent SafetyGuard, which validates and may override every policy command.

Reward per control step:
  + 1.0 * metres of route progress
  - 0.01 time penalty
  - 0.05 if the SafetyGuard had to override the command
  - 0.10 * (1 - human_gap / 1 m) when a person is closer than 1 m
  - 0.05 when wall clearance is below robot radius + 0.1 m
  - 5    on a collision (episode ends)
  + 10   on arrival
"""

from __future__ import annotations

import functools
import math
import random

import gymnasium as gym
import numpy as np

from app.navigation.local.base import VelocityCommand
from app.rl.observation import OBS_DIM, action_to_command, build_observation
from app.simulation.engine import DT, SimulationEngine
from app.simulation.scenarios import ScenarioParams

SCENARIOS = ("dynamic_pedestrians", "static_obstacles", "complex")


@functools.cache
def _world(layout: str):
    from app.core.config import get_settings
    from app.environment.repository import LayoutRepository
    from app.environment.service import EnvironmentService
    from app.navigation.costmap import CostMap

    s = get_settings()
    hm = EnvironmentService(LayoutRepository(s.layout_dir), s).get_hospital_map(layout)
    return hm, CostMap(hm)


class ExternalPlanner:
    """Local planner whose command is set from outside (by the RL agent)."""

    name = "ppo"

    def __init__(self) -> None:
        self.command = (0.0, 0.0)

    def compute(self, state, limits, goal, scene, dt) -> VelocityCommand:
        return VelocityCommand(self.command[0], self.command[1], self.name, "policy", 1)


class HospitalNavEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, layout: str = "general_hospital", mode: str = "mixed", ticks_per_step: int = 2,
                 max_people: int = 20, seed: int | None = None) -> None:
        super().__init__()
        self.layout, self.mode, self.ticks = layout, mode, ticks_per_step
        self.max_people = max_people
        self.observation_space = gym.spaces.Box(-1.5, 1.5, (OBS_DIM,), np.float32)
        self.action_space = gym.spaces.Box(-1.0, 1.0, (2,), np.float32)
        self.rng = random.Random(seed)
        self.engine: SimulationEngine | None = None
        self.planner = ExternalPlanner()

    # ------------------------------------------------------------------ gym API
    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        if seed is not None:
            self.rng = random.Random(seed)
        options = options or {}
        hm, cm = _world(self.layout)
        for _ in range(20):
            try:
                self.engine = self._new_episode(hm, cm, options)
                break
            except Exception:  # unreachable random destination etc.: draw again
                continue
        eng = self.engine
        eng.local_planner = self.planner
        self._remaining = eng.robot.remaining_distance()
        self._collisions = 0
        self._steps = 0
        self._limit = int((60.0 + 2.5 * eng.route_length) / (DT * self.ticks))
        return self._obs(), {"route_length_m": eng.route_length, "task": self._task}

    def step(self, action):
        try:
            return self._step(action)
        except Exception as exc:  # a simulator error must end the episode, not kill the training worker
            import logging
            import traceback

            logging.getLogger("mednav.rl").error("env step failed (%s): %s\n%s", self._task, exc, traceback.format_exc())
            self.errors = getattr(self, "errors", 0) + 1
            obs = np.zeros(self.observation_space.shape, np.float32)
            info = {"arrived": False, "collided": False, "overridden": False, "time_s": 0.0,
                    "path_length_m": 0.0, "route_length_m": 0.0, "error": str(exc)}
            return obs, 0.0, False, True, info

    def _step(self, action):
        eng = self.engine
        self.planner.command = action_to_command(np.asarray(action), eng.robot.limits())
        overridden = False
        for _ in range(self.ticks):
            eng.step(DT)
            overridden |= bool(eng.guard_decision and eng.guard_decision.overridden
                               and eng.guard_decision.proposed_v - eng.guard_decision.v > 0.05)
            if eng.mission_status != "executing":
                break
        self._steps += 1
        run = eng.metrics.current or (eng.metrics.history[-1] if eng.metrics.history else None)
        remaining = eng.robot.remaining_distance() if eng.mission_status == "executing" else 0.0
        reward = (self._remaining - remaining) - 0.01
        self._remaining = remaining
        if overridden:
            reward -= 0.05
        gap = min((d.gap_m for d in eng.detections), default=9.0)
        if gap < 1.0:
            reward -= 0.10 * (1.0 - max(gap, 0.0))
        if eng.costmap.clearance_at_point(eng.robot.x, eng.robot.y) < eng.robot.params.radius_m + 0.1:
            reward -= 0.05
        collided = run is not None and run.collisions > self._collisions
        if run is not None:
            self._collisions = run.collisions
        arrived = eng.mission_status == "arrived"
        terminated = arrived or collided
        truncated = not terminated and (self._steps >= self._limit or eng.mission_status in ("failed", "cancelled"))
        if collided:
            reward -= 5.0
        if arrived:
            reward += 10.0
        info = {"arrived": arrived, "collided": collided, "overridden": overridden,
                "time_s": eng.time_s, "path_length_m": eng.robot.odometer_m, "route_length_m": eng.route_length}
        return self._obs(), float(reward), terminated, truncated, info

    # ------------------------------------------------------------------ helpers
    def _obs(self) -> np.ndarray:
        eng = self.engine
        r = eng.robot
        if not r.has_path:
            from app.navigation.local.base import LocalGoal

            goal = LocalGoal((r.x, r.y), (r.x, r.y), 0.0, [])
        else:
            goal = r.local_goal()
        return build_observation(r.state(), r.limits(), goal, eng._scene())

    def _new_episode(self, hm, cm, options) -> SimulationEngine:
        rng = self.rng
        seed = rng.randrange(1_000_000)
        mode = options.get("mode", self.mode)
        use_scenario = mode == "scenario" or (mode == "mixed" and self.layout == "general_hospital" and rng.random() < 0.5)
        if use_scenario:
            scenario = options.get("scenario") or rng.choice(SCENARIOS)
            eng = SimulationEngine(hm, costmap=cm, pedestrian_count=0, seed=seed)
            eng.load_scenario(scenario, ScenarioParams(local_planner="pure_pursuit", seed=seed))
            if options.get("randomise", True):
                eng.randomise_obstacles()
            eng.start_mission()
            self._task = scenario
            return eng
        people = options.get("people", rng.randint(0, self.max_people))
        eng = SimulationEngine(hm, costmap=cm, pedestrian_count=people, seed=seed)
        # start on open floor: the pedestrian corridor pool only guarantees room for a 0.26 m person
        need = eng.robot.params.radius_m + 0.15
        cells = [c for c in eng.pedestrians._corridor_cells if cm.clearance_at(*c) >= need]
        for _ in range(50):
            cx, cy = rng.choice(cells)
            x, y = cm.cell_to_world(cx, cy)
            if all(math.hypot(p.x - x, p.y - y) > 1.0 for p in eng.pedestrians.pedestrians):
                break
        eng.robot.x, eng.robot.y = x, y
        eng.robot.heading = rng.uniform(-math.pi, math.pi)
        rooms = [r for r in hm.rooms if not r.restricted and r.type not in ("circulation", "utility")]
        room = options.get("room") or rng.choice(rooms).id
        eng.set_destination(room, auto_start=True)
        if not 6.0 <= eng.route_length <= 45.0:
            raise ValueError("route length out of curriculum range")
        self._task = f"random:{room}"
        return eng
