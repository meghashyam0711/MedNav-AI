# Phase 7 – Decision-Making and Risk Assessment Engine

The decision layer sits **between perception/prediction and the existing navigation stack**. It does
not replace A*/Dijkstra, the local planners (Pure Pursuit, DWA, ORCA) or the safety layers; it
decides *how* the robot should proceed each cycle and explains why.

```
lidar + perception ─┐
prediction (CV)  ───┼─► DecisionContext ─► WeightedRiskModel ─► (fuzzy | weighted) speed policy
route / obstacles ──┘                         │ TTC, factors          │
                                              ▼                       ▼
                                   ActionEvaluator: safety gate ─► ranked candidates ─► DecisionRecord
                                              │                                         │ (log, SQLite, WS)
                                              ▼
                       speed factor / replan request ─► local planner ─► SafetyGuard (final authority) ─► robot
```

Code: `backend/app/decision/` (`schemas.py`, `risk.py`, `fuzzy.py`, `actions.py`, `priority.py`,
`store.py`, `engine.py`, `evaluation.py`). The engine runs at 10 Hz (every second 20 Hz tick)
inside `SimulationEngine._run_decision`.

![Decision panel](images/phase7-decision-panel.jpg)

## 1. Risk assessment (`risk.py`)

For every perceived human *i* the model computes seven normalised factors (0–1) and keeps the
maximum of each over all humans:

| factor | formula | weight |
|---|---|---|
| distance | `1 − gap / 2.5 m` (gap = centre distance − both radii) | 0.25 |
| relative velocity | `closing_speed / 2.0 m/s` | 0.12 |
| collision probability | `exp(−d_min² / 2σ²)`, σ = 0.35 m (×0.3 when moving apart) | 0.20 |
| TTC | `1 − TTC / 5 s` (0 when no contact is predicted) | 0.20 |
| obstacle density | lidar hits within 1.5 m / (25 % of rays) | 0.06 |
| congestion | people within 4 m / 6 | 0.09 |
| route clearance | `1 − clearance_ahead / 1.0 m` (1.0 when the route is blocked) | 0.08 |

`score = Σ wᵢ·fᵢ / Σ wᵢ`. Levels: **LOW** < 0.30 ≤ **MODERATE** < 0.55 ≤ **HIGH** < 0.75 ≤ **CRITICAL**
(configurable via `PUT /api/decision/config`, validated `moderate < high < critical`).

**Imminent-collision floor.** A weighted average lets calm surroundings dilute an imminent contact
(with no clutter or crowd, the human terms max out near 0.77). So when a contact is predicted, the
score is raised to at least *critical* for TTC ≤ 1.0 s and *high* for TTC ≤ 2.5 s. These are the same
thresholds the SafetyController uses. Records show this as `risk.floor_applied`.

### Time to collision
* **Analytic**: solve `|p + v·t| = R` with relative position `p`, relative velocity `v` and
  `R = r_robot + r_human`. The result is 0 when the two already overlap, and `None` when they are
  diverging or pass each other.
* **Predicted**: when the robot moves at 0.3 m/s or more and the predictor supplied a trajectory, the
  robot's own timeline along the route is sampled against the predicted human positions (0.25 s
  steps). The first sample with an overlap gives the TTC.

## 2. Fuzzy controller (`fuzzy.py`)

Mamdani inference: trapezoid membership functions, AND = min, implication = clipping,
aggregation = max, centroid defuzzification over 101 samples.

* Inputs:
  * distance: near / medium / far;
  * relative speed: slow / moderate / fast;
  * risk: low / medium / high;
  * congestion: low / medium / high;
  * route clearance: blocked / narrow / open.
* Outputs:
  * speed factor: stop / slow / cautious / normal;
  * urgency;
  * avoidance strength.
* 14 rules, for example:
  * R1 high risk → stop;
  * R2 near ∧ fast → stop;
  * R6 medium ∧ moderate → cautious;
  * R12 blocked route → stop;
  * R14 open ∧ low risk → normal.

  Each record lists the rules that fired and their strengths.

The **weighted** strategy instead maps the risk level to a speed factor
(LOW 1.0, MODERATE 0.8, HIGH 0.35, CRITICAL 0).

## 3. Multi-action evaluation (`actions.py`)

Candidates: CONTINUE, REDUCE_SPEED, STOP, WAIT, RECALCULATE_ROUTE, ALTERNATIVE_ROUTE, RESUME.

**Safety gate.** This step does not depend on priority. It decides which actions are *allowed*:
* CRITICAL allows only STOP. RECALCULATE (an in-place replan at 0 speed) is also allowed once the
  route is blocked or the robot has waited longer than the priority's maximum wait.
* HIGH risk or a blocked route rules out CONTINUE and RESUME.
* RESUME is only allowed after a stop, and only once risk is LOW or the maximum wait has passed. This
  hysteresis prevents creeping into a person.
* WAIT is ruled out after the maximum wait: normal 8 s, high 5 s, emergency 3 s.
* ALTERNATIVE_ROUTE needs a route with a detour ratio of 2.5 or less, and is only allowed at HIGH or
  CRITICAL risk or when the current route is blocked.

**Ranking.** Allowed actions are scored as `total = (1 − w_p)·safety + w_p·progress`. The priority
weight `w_p` is 0.30 for normal, 0.42 for high and 0.55 for emergency. Priority can only reorder
actions the gate already allows; it can never unlock a blocked one. This is tested exhaustively in
`test_priority_never_bypasses_safety_gate`.

**Navigation response.**
* STOP or WAIT: speed factor 0.
* REDUCE_SPEED: the fuzzy or weighted speed, with a floor of 0.35.
* RECALCULATE: 0.5, or 0 at CRITICAL risk, plus a replan request.
* ALTERNATIVE: adopts the cached alternative route (planned with human cells blocked, every 2 s while
  people are near).
* Otherwise: 1.0. Proximity slowing during CONTINUE is left to the existing SafetyController, so it is
  not applied twice.

## 4. Delivery priority (`priority.py`)

`score = base[p] + 0.01·waiting_s − 0.005·est_travel_s − 1.0·route_risk`, where base is 1 for normal,
3 for high and 10 for emergency. The highest score is dispatched when the robot is free; aging stops
normal tasks from starving.

An emergency task preempts a non-emergency active delivery. Priority affects only dispatch order, the
maximum wait and the action weighting. It never changes the safety gate, the SafetyController or the
SafetyGuard.

## 5. Independent safety layer

There are three layers, and the lowest one always has the final say:
1. **Decision gate**: the action restrictions above.
2. **SafetyController**: human stop and slow zones scaled with speed, and TTC near-miss checks.
3. **SafetyGuard**: validates every velocity command. It applies the human zones and the crossing
   rule, then a forward collision check against walls, furniture, lidar points and predicted humans.
   The wall margin grows with speed so that the arc model never allows contact.

   When the robot is standing still next to a person, the guard accepts only slow moves (0.25 m/s or
   less) that open the gap to *everyone* nearby (an escape move). This breaks local-planner deadlocks
   without ever closing on a person.

Overrides are logged as `SafetyEvent`s (`emergency_stop`, `command_override`, `collision_risk`).

## 6. Explainable logs and persistence

Each `DecisionRecord` is a Pydantic model. It holds:
* the timestamp, strategy and robot state;
* a summary of the observations;
* the risk breakdown (factors, weights, TTC, floor);
* the fuzzy output and the rules that fired;
* every candidate with its safety, progress, total score and reason;
* the selected action and a human-readable reason;
* the navigation response, the priority and the decision latency.

Records go to an in-memory history, which is appended only when the action or risk level changes.
They are also persisted to SQLite through stdlib `sqlite3`: `MEDNAV_DB_PATH`, default
`backend/data/mednav.db`, or `:memory:` in tests. The `decisions` and `safety_events` tables keep
only the records that matter: anything other than CONTINUE, plus all HIGH and CRITICAL records.

## 7. API

| method | path | purpose |
|---|---|---|
| GET | `/api/decision/status` | strategy, priority, latest record, history, safety events, queue, alternative route |
| GET | `/api/decision/risk` | current `RiskAssessment` |
| GET | `/api/decision/action` | current action, reason, navigation response |
| GET | `/api/decision/history?limit=` | recent (memory) + persisted records + counts |
| GET | `/api/decision/safety-events` | recent + persisted safety events |
| GET/POST | `/api/decision/deliveries` | queue a delivery `{room_id, priority}` / list the queue |
| PUT | `/api/decision/config` | `{strategy, moderate, high, critical}` |
| POST | `/api/simulation/destination` | now accepts `priority` |

Live updates: every WebSocket snapshot carries `decision` (`DecisionSnapshot`).

## 8. Frontend

* **Decision panel** (top left):
  * a risk gauge showing the score and level colour;
  * the chosen action and speed factor;
  * nearest human, TTC and decision latency;
  * the priority badge and a fuzzy/weighted strategy toggle;
  * the reason text;
  * "Why this action?", which shows factor bars, the candidate table (blocked actions struck through,
    with the reason on hover), the fired fuzzy rules and the floor notice;
  * "History", which shows decision changes and safety overrides.
* **Mission panel**: a Normal / High / Emergency priority selector. While a delivery is running,
  choosing another room *queues* it, and the queue is listed.
* **3D view**:
  * a floor halo under the robot coloured by risk level;
  * the alternative route as a dashed terracotta line;
  * runtime obstacles (ghosted until the lidar discovers them).
* **Minimap**: the alternative route (dashed), obstacles, and a safety ring coloured by risk.

## 9. Evaluation (`python -m app.decision.evaluation`)

**TTC accuracy**: 3000 random encounters, velocity noise σ = 0.1 m/s, ground truth from 10 ms
straight-line stepping.

| method | MAE | contacts ≤ 5 s matched | missed | false alarms (< 2 s) |
|---|---|---|---|---|
| analytic | 0.15 s | 250 | 51 | 13 |
| predicted trajectory | 0.22 s | 246 | 55 | 9 |

Misses are mostly grazing encounters where the noisy velocity changes whether the paths touch at all.

**Risk classification**: 3000 random encounters. An oracle labels each one from the true future:
CRITICAL if contact comes in under 1.5 s, HIGH if under 3.5 s, MODERATE if contact comes in under
6 s or the closest gap is under 0.8 m within 4 s.
* Exact accuracy: **0.87**. Within one level: **1.00**.
* Confusion (rows are truth): LOW 2355/4/0/0 · MODERATE 281/141/0/0 · HIGH 0/66/57/0 ·
  CRITICAL 0/0/35/61.
* The model is conservative at LOW. Even with the TTC floor, it rates 101 of 219 HIGH or CRITICAL
  cases (46 %) exactly one level too low, and never two levels. Before the floor, that figure was 27
  of 29 cases in a 400-sample run. The SafetyController and SafetyGuard act on raw distance and TTC,
  independently of this score.

**Closed loop**: Pure Pursuit, seed 7, 300 s limit.

| scenario | strategy | result | time | path | collisions | min human gap | guard overrides | decision latency mean / p95 |
|---|---|---|---|---|---|---|---|---|
| dynamic pedestrians | weighted | success | 115.5 s | 52.8 m | 0 | 0.03 m | 901 | 0.05 / 0.07 ms |
| dynamic pedestrians | fuzzy | success | 99.9 s | 62.4 m | 0 | 0.07 m | 740 | 0.21 / 0.27 ms |
| static obstacles | weighted | success | 110.1 s | 117.1 m | 0 | – | 33 | 0.05 / 0.06 ms |
| static obstacles | fuzzy | success | 110.1 s | 117.1 m | 0 | – | 33 | 0.19 / 0.21 ms |
| complex | weighted | success | 152.5 s | 82.8 m | 0 | 0.09 m | 1412 | 0.07 / 0.14 ms |
| complex | fuzzy | success | 224.6 s | 85.3 m | 0 | 0.03 m | 1811 | 0.23 / 0.30 ms |

"Guard overrides" counts proposals the safety layer rejected or cut (unsafe actions prevented).
Across the full matrix of 3 scenarios × 3 local planners × 2 strategies, all 9 default (fuzzy) runs
succeed with zero collisions. These are asserted in `test_scenarios.py`.

**Weighted vs fuzzy.**
* Fuzzy keeps a slightly larger human gap in the pedestrian scenario and needs fewer REDUCE/STOP
  switches there.
* Weighted is faster in the complex scenario, and its decisions are about 4× cheaper (both are well
  under 1 ms).
* Neither dominates. Fuzzy is the default because its outputs vary smoothly and it explains itself
  through the fired rules.

## 10. Tests

`backend/tests/test_decision.py` covers the 10 required scenarios, each parametrised over both
strategies:
1. empty corridor;
2. a single approaching pedestrian (TTC value checked);
3. multiple crossing pedestrians;
4. high congestion;
5. a sudden obstacle blocking the route;
6. a high-priority delivery (shorter wait, no unsafe motion);
7. an emergency with a blocked route (takes the alternative);
8. alternative route selection within the detour limit;
9. critical risk (only STOP is allowed);
10. a safety override in the full simulation during an emergency delivery.

It also tests that priority never bypasses the gate, that critical risk never commands motion, the
analytic TTC, fuzzy membership and inference, monotonic risk, scheduler ordering, aging and
preemption, SQLite persistence and decision latency.

API tests are in `test_simulation_api.py`.

## 11. Known limitations

* All perception is simulated ground truth; the risk numbers are heuristics, not validated safety
  measures.
* The robot cannot reverse. In a doorway, a slow patient walking head-on can create a standoff that
  only resolves when they reroute. One of the 18 matrix runs (dynamic pedestrians, DWA, *weighted*)
  times out this way.
* The fuzzy strategy can be slow in the complex scenario: 224 s with Pure Pursuit, and up to about
  270 s with DWA, against a 300 s limit.
