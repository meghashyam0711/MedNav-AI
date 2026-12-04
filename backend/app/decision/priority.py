"""Delivery priority scheduling.

score = base[priority] + aging * waiting_s - time_weight * est_travel_s - risk_weight * route_risk

The highest score is dispatched when the robot is free. An emergency task may
preempt a lower-priority active delivery (configurable). Priority never changes
safety behaviour: it only orders tasks and biases action choice among actions
the safety gate already allows.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.decision.schemas import DeliveryTask, Priority


@dataclass
class PriorityConfig:
    base: dict[Priority, float] = field(default_factory=lambda: {
        Priority.NORMAL: 1.0, Priority.HIGH: 3.0, Priority.EMERGENCY: 10.0})
    aging_per_s: float = 0.01
    time_weight: float = 0.005
    risk_weight: float = 1.0
    emergency_preempts: bool = True


class DeliveryScheduler:
    def __init__(self, config: PriorityConfig | None = None) -> None:
        self.config = config or PriorityConfig()
        self.tasks: list[DeliveryTask] = []
        self._next_id = 1

    def add(self, room_id: str, room_name: str, priority: Priority, now_s: float,
            estimated_time_s: float | None = None, route_risk: float | None = None) -> DeliveryTask:
        task = DeliveryTask(task_id=self._next_id, room_id=room_id, room_name=room_name, priority=priority,
                            created_s=now_s, estimated_time_s=estimated_time_s, route_risk=route_risk)
        self._next_id += 1
        self.tasks.append(task)
        return task

    def score(self, task: DeliveryTask, now_s: float) -> float:
        c = self.config
        return (c.base[task.priority] + c.aging_per_s * (now_s - task.created_s)
                - c.time_weight * (task.estimated_time_s or 0.0) - c.risk_weight * (task.route_risk or 0.0))

    def queued(self, now_s: float) -> list[DeliveryTask]:
        items = [t for t in self.tasks if t.status == "queued"]
        for t in items:
            t.score = round(self.score(t, now_s), 3)
        return sorted(items, key=lambda t: (-(t.score or 0.0), t.created_s))

    def next_task(self, now_s: float) -> DeliveryTask | None:
        queue = self.queued(now_s)
        return queue[0] if queue else None

    def should_preempt(self, active: DeliveryTask | None, now_s: float) -> DeliveryTask | None:
        top = self.next_task(now_s)
        if (top and active and self.config.emergency_preempts and top.priority is Priority.EMERGENCY
                and active.priority is not Priority.EMERGENCY):
            return top
        return None

    def active(self) -> DeliveryTask | None:
        return next((t for t in self.tasks if t.status == "active"), None)
