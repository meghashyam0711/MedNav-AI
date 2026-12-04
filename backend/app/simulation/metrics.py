"""Navigation performance metrics per run, plus aggregation for comparisons."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import asdict, dataclass, field


@dataclass(slots=True)
class RunMetrics:
    run_id: int
    scenario_id: str
    scenario_name: str
    global_planner: str
    local_planner: str
    start_time_s: float
    end_time_s: float | None = None
    status: str = "running"
    """running | success | failed | cancelled"""

    failure_reason: str | None = None
    route_length_m: float = 0.0
    path_length_m: float = 0.0
    replans: int = 0
    detected_obstacles: set[str] = field(default_factory=set)
    max_pedestrians: int = 0
    min_obstacle_distance_m: float = math.inf
    min_human_distance_m: float = math.inf
    collisions: int = 0
    safety_overrides: int = 0
    stops: int = 0
    crossing_waits: int = 0
    planning_ms: float = 0.0
    expanded_nodes: int = 0
    _odometer_start: float = 0.0
    _in_contact: bool = False

    @property
    def duration_s(self) -> float | None:
        return None if self.end_time_s is None else self.end_time_s - self.start_time_s

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("_odometer_start")
        data.pop("_in_contact")
        data["detected_obstacles"] = len(self.detected_obstacles)
        data["duration_s"] = round(self.duration_s, 2) if self.duration_s is not None else None
        for key in ("min_obstacle_distance_m", "min_human_distance_m"):
            data[key] = None if math.isinf(self.__getattribute__(key)) else round(self.__getattribute__(key), 3)
        for key in ("route_length_m", "path_length_m", "planning_ms", "start_time_s"):
            data[key] = round(data[key], 2)
        if data["end_time_s"] is not None:
            data["end_time_s"] = round(data["end_time_s"], 2)
        return data


class MetricsRecorder:
    CONTACT_TOLERANCE_M = 0.01

    def __init__(self, history: int = 60) -> None:
        self.current: RunMetrics | None = None
        self.history: deque[RunMetrics] = deque(maxlen=history)
        self._next_id = 1

    def start(self, *, scenario_id: str, scenario_name: str, global_planner: str, local_planner: str,
              time_s: float, odometer: float, route_length: float) -> RunMetrics:
        if self.current is not None and self.current.status == "running":
            self.finish("cancelled", time_s, "superseded by a new run")
        run = RunMetrics(self._next_id, scenario_id, scenario_name, global_planner, local_planner, time_s,
                         route_length_m=route_length)
        run._odometer_start = odometer
        self._next_id += 1
        self.current = run
        return run

    def update(self, *, odometer: float, pedestrians: int, obstacle_gap: float, human_gap: float,
               wall_gap: float, detected: set[str]) -> None:
        run = self.current
        if run is None or run.status != "running":
            return
        run.path_length_m = odometer - run._odometer_start
        run.max_pedestrians = max(run.max_pedestrians, pedestrians)
        # walls are always close in corridors; the reported minimum is to obstacles,
        # but touching a wall still counts as a collision below
        run.min_obstacle_distance_m = min(run.min_obstacle_distance_m, obstacle_gap)
        run.min_human_distance_m = min(run.min_human_distance_m, human_gap)
        run.detected_obstacles |= detected
        contact = min(obstacle_gap, human_gap, wall_gap) < -self.CONTACT_TOLERANCE_M
        if contact and not run._in_contact:
            run.collisions += 1
        run._in_contact = contact

    def finish(self, status: str, time_s: float, reason: str | None = None) -> RunMetrics | None:
        run = self.current
        if run is None or run.status != "running":
            return None
        run.status = status
        run.end_time_s = time_s
        run.failure_reason = reason
        self.history.append(run)
        return run

    def summary(self) -> list[dict]:
        """Aggregate finished runs per scenario and local planner."""

        groups: dict[tuple[str, str, str], list[RunMetrics]] = {}
        for run in self.history:
            if run.status == "cancelled":
                continue
            groups.setdefault((run.scenario_id, run.local_planner, run.global_planner), []).append(run)
        rows = []
        for (scenario_id, local, global_), runs in sorted(groups.items()):
            successes = [r for r in runs if r.status == "success"]
            rows.append(
                {
                    "scenario_id": scenario_id,
                    "local_planner": local,
                    "global_planner": global_,
                    "runs": len(runs),
                    "success_rate": round(len(successes) / len(runs), 3),
                    "mean_time_s": round(sum(r.duration_s or 0 for r in successes) / len(successes), 2) if successes else None,
                    "mean_path_m": round(sum(r.path_length_m for r in successes) / len(successes), 2) if successes else None,
                    "collisions": sum(r.collisions for r in runs),
                    "replans": sum(r.replans for r in runs),
                }
            )
        return rows
