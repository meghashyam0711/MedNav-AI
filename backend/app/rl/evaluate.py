"""Evaluate PPO against the classical local planners on identical episodes.

Every controller drives the same seeded episodes (same start, goal, pedestrians,
obstacles). Splits:
  * validation  - general_hospital, seeds 10000+ (not used for training updates)
  * unseen      - standard_hospital layout, never seen during training

Run:  python -m app.rl.evaluate --episodes 40
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.navigation.local import create_local_planner

OUT = Path(__file__).resolve().parents[2] / "models" / "ppo"


def run_episodes(policy: Callable[[np.ndarray], np.ndarray] | None, episodes: int, seed: int,
                 layout: str = "general_hospital", classical: str | None = None) -> dict:
    from app.rl.env import HospitalNavEnv

    env = HospitalNavEnv(layout=layout, seed=seed)
    rows = []
    for ep in range(episodes):
        obs, info0 = env.reset(seed=seed + ep)
        if classical:
            env.engine.local_planner = create_local_planner(classical)
        done, ret, overrides, steps = False, 0.0, 0, 0
        while not done:
            action = np.zeros(2, np.float32) if classical else policy(obs)
            obs, r, term, trunc, info = env.step(action)
            ret += r
            overrides += int(info["overridden"])
            steps += 1
            done = term or trunc
        rows.append({"task": info0["task"], "arrived": info["arrived"], "collided": info["collided"],
                     "time_s": round(info["time_s"], 2), "path_m": round(info["path_length_m"], 2),
                     "route_m": round(info["route_length_m"], 2), "return": round(ret, 2),
                     "override_rate": round(overrides / max(1, steps), 4)})
    ok = [r for r in rows if r["arrived"]]
    return {
        "episodes": episodes,
        "success_rate": round(len(ok) / episodes, 3),
        "collision_rate": round(sum(r["collided"] for r in rows) / episodes, 3),
        "mean_time_s": round(float(np.mean([r["time_s"] for r in ok])), 2) if ok else None,
        "path_efficiency": round(float(np.mean([r["route_m"] / max(r["path_m"], 1e-6) for r in ok])), 3) if ok else None,
        "override_rate": round(float(np.mean([r["override_rate"] for r in rows])), 4),
        "mean_return": round(float(np.mean([r["return"] for r in rows])), 2),
        "rows": rows,
    }


def evaluate_policy(policy, episodes: int = 20, seed: int = 10_000, layout: str = "general_hospital") -> dict:
    return run_episodes(policy, episodes, seed, layout)


def compare(episodes: int = 40, checkpoint: Path = OUT / "ppo_policy.pt") -> dict:
    from app.rl.ppo import act, load

    loaded = load(checkpoint)
    results: dict = {}
    # validation seeds (10 000+) were used for checkpoint selection; these test seeds were never seen
    for split, layout, seed in (("test", "general_hospital", 30_000), ("unseen", "standard_hospital", 20_000)):
        results[split] = {}
        if loaded:
            model, norm = loaded
            results[split]["ppo"] = run_episodes(lambda o: act(model, norm, o), episodes, seed, layout)
        for name in ("pure_pursuit", "pid", "dwa", "orca"):
            results[split][name] = run_episodes(None, episodes, seed, layout, classical=name)
    (OUT / "evaluation.json").parent.mkdir(parents=True, exist_ok=True)
    (OUT / "evaluation.json").write_text(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--episodes", type=int, default=40)
    args = p.parse_args()
    res = compare(args.episodes)
    for split, by in res.items():
        for name, r in by.items():
            print(split, name, {k: v for k, v in r.items() if k != "rows"})
