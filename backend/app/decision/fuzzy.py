"""Mamdani fuzzy controller.

Inputs : human distance (m), closing speed (m/s), collision risk (0-1),
         corridor congestion (0-1), route clearance (m)
Outputs: speed factor (0-1), movement urgency (0-1), avoidance intensity (0-1)

Membership functions are triangles/trapezoids; AND = min, rule aggregation =
max, implication = min (clipping); defuzzification = centroid over a sampled
universe. All sets and rules are plain data and can be replaced.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MF = tuple[float, float, float, float]  # trapezoid (a, b, c, d); triangle when b == c


def membership(x: float, mf: MF) -> float:
    a, b, c, d = mf
    if x < a or x > d:
        return 0.0
    if b <= x <= c:
        return 1.0
    if x < b:
        return (x - a) / (b - a) if b > a else 1.0
    return (d - x) / (d - c) if d > c else 1.0


INPUTS: dict[str, dict[str, MF]] = {
    "distance": {"near": (0, 0, 0.6, 1.4), "medium": (0.9, 1.8, 1.8, 3.2), "far": (2.6, 3.8, 99, 99)},
    "rel_speed": {"slow": (-9, -9, 0.3, 0.8), "moderate": (0.4, 1.0, 1.0, 1.6), "fast": (1.2, 2.0, 99, 99)},
    "risk": {"low": (0, 0, 0.2, 0.4), "medium": (0.25, 0.5, 0.5, 0.75), "high": (0.6, 0.8, 1, 1)},
    "congestion": {"low": (0, 0, 0.2, 0.45), "medium": (0.3, 0.55, 0.55, 0.8), "high": (0.65, 0.85, 1, 1)},
    "clearance": {"blocked": (0, 0, 0.15, 0.4), "narrow": (0.3, 0.6, 0.6, 1.0), "open": (0.8, 1.2, 99, 99)},
}
OUTPUTS: dict[str, dict[str, MF]] = {
    "speed": {"stop": (0, 0, 0.05, 0.2), "slow": (0.08, 0.3, 0.3, 0.5), "cautious": (0.4, 0.6, 0.6, 0.8),
              "normal": (0.7, 0.9, 1, 1)},
    "urgency": {"low": (0, 0, 0.2, 0.4), "medium": (0.3, 0.5, 0.5, 0.7), "high": (0.6, 0.8, 1, 1)},
    "avoidance": {"none": (0, 0, 0.1, 0.3), "mild": (0.2, 0.5, 0.5, 0.8), "strong": (0.7, 0.9, 1, 1)},
}

Rule = tuple[str, list[tuple[str, str]], dict[str, str]]
RULES: list[Rule] = [
    ("R1 high risk -> stop", [("risk", "high")], {"speed": "stop", "urgency": "high", "avoidance": "strong"}),
    ("R2 near & fast -> stop", [("distance", "near"), ("rel_speed", "fast")],
     {"speed": "stop", "urgency": "high", "avoidance": "strong"}),
    ("R3 near & moderate -> slow", [("distance", "near"), ("rel_speed", "moderate")],
     {"speed": "slow", "urgency": "high", "avoidance": "strong"}),
    ("R4 near & slow -> slow", [("distance", "near"), ("rel_speed", "slow")],
     {"speed": "slow", "urgency": "medium", "avoidance": "mild"}),
    ("R5 medium & fast -> slow", [("distance", "medium"), ("rel_speed", "fast")],
     {"speed": "slow", "urgency": "medium", "avoidance": "mild"}),
    ("R6 medium & moderate -> cautious", [("distance", "medium"), ("rel_speed", "moderate")],
     {"speed": "cautious", "urgency": "medium", "avoidance": "mild"}),
    ("R7 medium & slow -> cautious", [("distance", "medium"), ("rel_speed", "slow")],
     {"speed": "cautious", "urgency": "low", "avoidance": "none"}),
    ("R8 far & low risk -> normal", [("distance", "far"), ("risk", "low")],
     {"speed": "normal", "urgency": "low", "avoidance": "none"}),
    ("R9 medium risk -> cautious", [("risk", "medium")], {"speed": "cautious", "urgency": "medium", "avoidance": "mild"}),
    ("R10 high congestion -> slow", [("congestion", "high")], {"speed": "slow", "urgency": "medium", "avoidance": "mild"}),
    ("R11 medium congestion & medium distance -> cautious", [("congestion", "medium"), ("distance", "medium")],
     {"speed": "cautious"}),
    ("R12 blocked route -> stop", [("clearance", "blocked")], {"speed": "stop", "urgency": "high", "avoidance": "strong"}),
    ("R13 narrow route -> slow", [("clearance", "narrow")], {"speed": "slow", "avoidance": "mild"}),
    ("R14 open & low risk -> normal", [("clearance", "open"), ("risk", "low")], {"speed": "normal", "avoidance": "none"}),
]


@dataclass
class FuzzyController:
    inputs: dict[str, dict[str, MF]] = field(default_factory=lambda: dict(INPUTS))
    outputs: dict[str, dict[str, MF]] = field(default_factory=lambda: dict(OUTPUTS))
    rules: list[Rule] = field(default_factory=lambda: list(RULES))
    resolution: int = 101

    def infer(self, values: dict[str, float]) -> tuple[dict[str, float], list[str]]:
        clip: dict[str, dict[str, float]] = {o: {} for o in self.outputs}
        fired: list[str] = []
        for name, antecedents, consequents in self.rules:
            strength = min(membership(values[var], self.inputs[var][term]) for var, term in antecedents)
            if strength <= 0:
                continue
            fired.append(f"{name} ({strength:.2f})")
            for out, term in consequents.items():
                clip[out][term] = max(clip[out].get(term, 0.0), strength)
        result: dict[str, float] = {}
        for out, sets in self.outputs.items():
            num = den = 0.0
            for i in range(self.resolution):
                x = i / (self.resolution - 1)
                mu = max((min(level, membership(x, sets[t])) for t, level in clip[out].items()), default=0.0)
                num += x * mu
                den += mu
            result[out] = num / den if den > 0 else (1.0 if out == "speed" else 0.0)
        return result, fired
