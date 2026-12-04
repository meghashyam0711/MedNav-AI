"""Configurable obstacle-avoidance test scenarios inside the reconstructed hospital.

The research reference shows a laser-scanning robot among moving people and
scattered static objects. It is recreated as three scenarios on the
``general_hospital`` layout (coordinates in world metres, x east, y south):

A  Dynamic pedestrians   main hospital street: head-on, same-direction and
                         crossing walkers at different speeds.
B  Static obstacles      south corridor: trolleys, beds, boxes, chairs, a table,
                         cabinets ... and a full blockage that forces a detour.
C  Complex environment   crowd zone + narrow passage + intersections + crossing
                         walkers + a trolley that rolls out unexpectedly.

Obstacles are unknown to the robot until its lidar sees them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ObstaclePlacement:
    type: str
    x: float
    y: float
    yaw: float = 0.0
    length: float | None = None
    width: float | None = None
    fixed: bool = False
    """Fixed placements (e.g. a deliberate blockage) are not moved by 'randomise'."""


@dataclass(frozen=True, slots=True)
class ScriptedWalker:
    role: str
    waypoints: tuple[tuple[float, float], ...]
    speed: float
    label: str
    pause_s: float = 1.0


@dataclass(frozen=True, slots=True)
class ScenarioEvent:
    """Spawn an obstacle when the robot comes within ``trigger_radius`` of a point."""

    label: str
    trigger: tuple[float, float]
    trigger_radius: float
    obstacle: ObstaclePlacement
    velocity: tuple[float, float] = (0.0, 0.0)
    move_time_s: float = 0.0


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    id: str
    name: str
    category: str
    description: str
    start: tuple[float, float, float]
    goal_room_id: str
    walkers: tuple[ScriptedWalker, ...] = ()
    ambient_pedestrians: int = 0
    crowd_zone: tuple[float, float, float, float] | None = None
    obstacles: tuple[ObstaclePlacement, ...] = ()
    events: tuple[ScenarioEvent, ...] = ()
    time_limit_s: float = 300.0
    highlights: tuple[str, ...] = ()


@dataclass(slots=True)
class ScenarioParams:
    pedestrian_count: int | None = None
    """Free-roaming pedestrians (scripted walkers are always added)."""

    obstacle_count: int | None = None
    pedestrian_speed: float = 1.0
    sensor_range_m: float = 6.0
    sensor_fov_deg: float = 240.0
    sensor_rays: int = 121
    robot_speed: float = 1.1
    local_planner: str = "dwa"
    global_planner: str = "astar"
    predictor: str = "cv"
    include_walkers: bool = True
    seed: int = 7
    extra: dict[str, float] = field(default_factory=dict)


PI = math.pi

SCENARIOS: dict[str, ScenarioSpec] = {
    "dynamic_pedestrians": ScenarioSpec(
        id="dynamic_pedestrians",
        name="A · Dynamic pedestrians",
        category="dynamic",
        description=(
            "Main hospital street. People walk towards the robot, ahead of it at a slower pace and "
            "across its route from the waiting hall, the entrance hall and the receptions."
        ),
        start=(60.2, 17.0, PI),
        goal_room_id="clinics_reception",
        walkers=(
            ScriptedWalker("nurse", ((30.0, 16.5), (64.0, 16.5)), 1.35, "head-on, fast"),
            ScriptedWalker("patient", ((40.0, 17.7), (66.0, 17.7)), 0.7, "head-on, slow"),
            ScriptedWalker("visitor", ((54.0, 17.4), (20.0, 17.4)), 0.6, "same direction, slow"),
            ScriptedWalker("doctor", ((37.8, 13.8), (36.6, 20.6)), 1.2, "crossing at the waiting hall"),
            ScriptedWalker("visitor", ((48.2, 13.8), (45.8, 19.8)), 1.4, "crossing at the entrance hall"),
            ScriptedWalker("child", ((12.6, 13.8), (12.2, 20.2)), 1.0, "crossing at the receptions"),
        ),
        ambient_pedestrians=4,
        crowd_zone=(5.0, 10.0, 66.0, 22.0),
        highlights=("moving people", "crossings", "head-on encounters", "different speeds"),
    ),
    "static_obstacles": ScenarioSpec(
        id="static_obstacles",
        name="B · Multiple static obstacles",
        category="static",
        description=(
            "South corridor cluttered with a trolley, a parked bed, boxes, chairs, a table, a cabinet, a "
            "wheelchair and equipment. Beds being moved block the corridor completely further on, so the "
            "robot must find another way round."
        ),
        start=(70.2, 36.4, PI),
        goal_room_id="stay_room_1",
        obstacles=(
            ObstaclePlacement("trolley", 64.0, 35.6),
            ObstaclePlacement("bed", 58.0, 37.05),
            ObstaclePlacement("box", 52.0, 35.55),
            ObstaclePlacement("box", 52.7, 35.6, 0.4),
            ObstaclePlacement("chair", 47.0, 37.2, 0.3),
            ObstaclePlacement("table", 42.9, 35.65),
            ObstaclePlacement("cabinet", 34.0, 37.3),
            ObstaclePlacement("wheelchair", 29.0, 35.6, 0.5),
            ObstaclePlacement("equipment", 26.8, 37.2),
            ObstaclePlacement("bed", 24.6, 36.05, PI / 2, fixed=True),
            ObstaclePlacement("box", 24.6, 37.35, fixed=True),
        ),
        highlights=("collision boundaries", "blocked corridor", "alternative route"),
    ),
    "complex": ScenarioSpec(
        id="complex",
        name="C · Complex multi-obstacle",
        category="complex",
        description=(
            "Crowded entrance area, a narrow passage between equipment in the main street, the spine and "
            "labs-link intersections, people crossing and walking head-on in narrow corridors, and a "
            "trolley that rolls out of the chemistry lab into the labs corridor as the robot approaches."
        ),
        start=(68.0, 17.0, PI),
        goal_room_id="pathology_lab",
        walkers=(
            ScriptedWalker("doctor", ((37.8, 13.8), (39.6, 26.0)), 1.3, "crossing at the spine intersection"),
            ScriptedWalker("visitor", ((20.0, 16.6), (60.0, 16.6)), 1.2, "head-on in the main street"),
            ScriptedWalker("nurse", ((21.6, 33.0), (21.6, 19.5)), 1.0, "head-on in the labs link"),
            ScriptedWalker("patient", ((6.0, 25.2), (19.0, 25.2)), 0.8, "walking in the labs corridor"),
        ),
        ambient_pedestrians=14,
        crowd_zone=(34.0, 11.0, 58.0, 22.0),
        obstacles=(
            # narrow passage: 1.5 m between equipment and a cabinet (robot is 0.7 m wide)
            ObstaclePlacement("equipment", 30.0, 15.925, 0.0, 0.7, 0.65, fixed=True),
            ObstaclePlacement("cabinet", 30.3, 18.075, 0.0, 1.0, 0.65, fixed=True),
            ObstaclePlacement("trolley", 44.0, 15.9),
            ObstaclePlacement("wheelchair", 52.0, 18.0, 1.2),
            ObstaclePlacement("box", 22.0, 21.0),
            ObstaclePlacement("chair", 12.0, 24.8, 0.6),
        ),
        events=(
            ScenarioEvent(
                "trolley rolls out of the chemistry lab", trigger=(21.4, 18.5), trigger_radius=9.0,
                obstacle=ObstaclePlacement("trolley", 17.0, 24.2, PI / 2),
                velocity=(0.0, 0.5), move_time_s=2.2,
            ),
        ),
        highlights=("crowd", "narrow passage", "intersections", "unexpected obstacle", "replanning"),
    ),
}


def get_scenario(scenario_id: str) -> ScenarioSpec:
    try:
        return SCENARIOS[scenario_id]
    except KeyError as exc:
        raise KeyError(f"Unknown scenario '{scenario_id}'") from exc
