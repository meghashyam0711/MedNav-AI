"""Trained PPO policy deployed as a local planner (see ``app.rl``).

Uses exactly the observation/action contract of the training environment. Its
commands go through the decision layer and the SafetyGuard like any other planner.
"""

from __future__ import annotations

from app.navigation.local.base import LocalGoal, LocalScene, RobotLimits, RobotState, VelocityCommand


class PPOPolicyPlanner:
    name = "ppo"

    def __init__(self) -> None:
        from app.rl.ppo import load

        loaded = load()
        if loaded is None:
            raise ValueError("No trained PPO policy found - run `python -m app.rl.ppo` first")
        self.model, self.norm = loaded

    def compute(self, state: RobotState, limits: RobotLimits, goal: LocalGoal, scene: LocalScene,
                dt: float) -> VelocityCommand:
        from app.rl.observation import action_to_command, build_observation
        from app.rl.ppo import act

        v, omega = action_to_command(act(self.model, self.norm, build_observation(state, limits, goal, scene)), limits)
        return VelocityCommand(v, omega, self.name, "learned policy", 1)
