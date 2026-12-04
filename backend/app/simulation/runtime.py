"""Real-time driver for the simulation engine and WebSocket fan-out.

The engine is stepped at a fixed 20 Hz on the server's event loop; every tick the
latest snapshot is pushed to all subscribed WebSocket clients. Each subscriber has
a tiny queue that drops stale frames, so a slow client never delays the
simulation or other clients. REST command handlers run on the same event loop, so
no locking is needed.
"""

from __future__ import annotations

import asyncio
import contextlib
from functools import lru_cache

from app.core.config import get_settings
from app.decision.store import DecisionStore
from app.environment.service import get_environment_service
from app.navigation.service import get_navigation_service
from app.simulation.engine import DT, SimulationEngine


class SimulationRuntime:
    def __init__(self, engine: SimulationEngine) -> None:
        self.engine = engine
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._task: asyncio.Task[None] | None = None
        self._accumulator = 0.0
        self.benchmark: dict = {"status": "idle"}
        self._benchmark_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------- benchmark
    async def start_benchmark(self, scenarios: list[str] | None, local_planners: list[str], global_planner: str,
                              time_limit_s: float, seed: int) -> dict:
        """Run the headless benchmark in a worker thread (fresh engines; the live one is untouched)."""

        from app.simulation.benchmark import run_benchmark

        if self._benchmark_task is not None and not self._benchmark_task.done():
            return self.benchmark
        self.benchmark = {"status": "running", "scenarios": scenarios, "local_planners": local_planners}

        async def job() -> None:
            try:
                result = await asyncio.to_thread(
                    run_benchmark, self.engine.hospital_map, self.engine.costmap, scenarios, local_planners,
                    global_planner, seed, time_limit_s,
                )
                self.benchmark = {
                    "status": "completed",
                    "runs": result.runs,
                    "global_planners": result.global_planners,
                    "wall_time_s": result.wall_time_s,
                }
            except Exception as exc:  # pragma: no cover - surfaced to the client
                self.benchmark = {"status": "failed", "error": str(exc)}

        self._benchmark_task = asyncio.create_task(job())
        return self.benchmark

    # -------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop(), name="mednav-simulation")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    # ------------------------------------------------------------ pub / sub
    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=2)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.discard(queue)

    def broadcast(self) -> None:
        if not self._subscribers:
            return
        payload = self.engine.snapshot().model_dump_json()
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()  # drop the stale frame
            queue.put_nowait(payload)

    # ------------------------------------------------------------------ loop
    def advance(self) -> int:
        """Run the engine steps owed for one real-time tick (honours time scale)."""

        self._accumulator += self.engine.time_scale
        steps = 0
        while self._accumulator >= 1.0:
            self.engine.step(DT)
            self._accumulator -= 1.0
            steps += 1
        return steps

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        next_tick = loop.time()
        while True:
            if self.engine.running:
                self.advance()
            self.broadcast()
            next_tick += DT
            delay = next_tick - loop.time()
            if delay < -0.5:  # fell far behind (debugger, sleep): resynchronise
                next_tick = loop.time()
                delay = 0.0
            await asyncio.sleep(max(0.0, delay))


@lru_cache(maxsize=1)
def get_simulation_runtime() -> SimulationRuntime:
    settings = get_settings()
    navigation = get_navigation_service()
    costmap = navigation.costmap(settings.simulation_layout_id)
    engine = SimulationEngine(
        get_environment_service().get_hospital_map(settings.simulation_layout_id),
        costmap=costmap,
        pedestrian_count=settings.simulation_pedestrians,
        seed=settings.simulation_seed,
        decision_strategy=settings.decision_strategy,
        decision_store=DecisionStore(settings.decision_db_path),
        predictor=settings.predictor,
        local_planner=settings.local_planner,
    )
    return SimulationRuntime(engine)
