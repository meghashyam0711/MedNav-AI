# MedNav AI – Complete System

A software-only autonomous hospital delivery robot. The robot, people, sensors and hospital are all
simulated by this project's own code. No ROS, Gazebo, Unity, Unreal or other robotics simulator is
used.

Every number in this document was measured in this repository. Where something was not measured,
or only partly, the document says so.

![Simulation](images/phase7-decision-panel.jpg)

## 1. Architecture

```
Next.js 16 + React Three Fiber (frontend)            FastAPI (backend, Python 3.13)
┌────────────────────────────────────────┐          ┌──────────────────────────────────────────────┐
│ 3D hospital (merged, chunked geometry) │◄──WS────►│ SimulationEngine 20 Hz fixed step            │
│ top-right 2D map (same coordinates)    │  10 Hz   │  ├ pedestrians (A*, social forces, yielding) │
│ robot camera → JPEG ─────────REST──────┼─────────►│  ├ lidar 121 rays / 240° / 6 m / 10 Hz       │
│ panels: delivery, controls, decision,  │          │  ├ perception (ground truth, LOS-limited)    │
│ camera, status, pipeline               │          │  ├ prediction: CV | Kalman | LSTM            │
│ pages: algorithms, scenarios,          │◄──REST──►│  ├ global: A* | Dijkstra, event replanning   │
│ monitoring, analytics, reports,        │          │  ├ decision: risk + TTC + fuzzy + gate       │
│ settings                               │          │  ├ local: PurePursuit|PID|DWA|ORCA|PPO       │
└────────────────────────────────────────┘          │  ├ SafetyController + SafetyGuard (final)    │
                                                    │  └ differential-drive robot model            │
                                                    │ vision: YOLOv8n + IoU tracker (threadpool)   │
                                                    │ analytics / reports, SQLite decision log     │
                                                    │ rl: Gymnasium env + PPO (offline training)   │
                                                    └──────────────────────────────────────────────┘
```

* **Coordinates.** Grid cells are 0.4 m. World coordinates are in metres with x pointing east and y
  pointing south. A heading of 0 means east. The scene maps x → X and y → Z, so the 3D view, the 2D
  map and the backend share one frame (`frontend/src/lib/sim/coords.ts`).
* **Timing.**
  * The simulation runs at a fixed 20 Hz.
  * The WebSocket sends snapshots at about 10 Hz. The renderer interpolates between the two most
    recent snapshots, so motion stays smooth at any frame rate.
  * React panels update at most about 10 times per second. Everything that changes every frame (the
    robot, people, lidar rays and predicted paths) is read from `liveFrame` inside `useFrame`, not
    from React state.
* **Expensive work stays off the simulation loop.**
  * YOLO runs in a worker thread (`run_in_threadpool`), and the client drops frames while the
    detector is busy.
  * Benchmarks run in a separate thread with fresh engines.
  * PPO and LSTM training are offline scripts.

## 2. Modules and algorithms

| Stage | Implementation | Code |
|---|---|---|
| Hospital | Reconstruction of the reference plan: rooms, emergency department, wards, pharmacy, labs, radiology, CT/X-ray, reception, corridors, entrances, doors, windows, furniture and equipment | `backend/app/config/layouts/general_hospital.json`, `frontend/src/lib/three/*` |
| Robot | Differential-drive (unicycle) model with acceleration and angular limits; the body can never intersect walls or obstacles | `simulation/robot.py`, `scene/Robot3D.tsx` |
| People | Procedural figures with walking animation and role-dependent speed; A* routes with a corridor preference; social slowing, keep-right, yielding to the robot, sliding along furniture | `simulation/pedestrians.py`, `scene/Humans.tsx` |
| Lidar | 121 rays, 240°, 6 m, 10 Hz, classified as wall, furniture, obstacle or human; the 3D rays are drawn from the actual measured ranges | `simulation/sensors.py`, `scene/SensorOverlays.tsx` |
| Camera detection | Robot camera (1.1 m mast, 70° FOV) rendered off-screen at 4 Hz → JPEG → YOLOv8n (pretrained on COCO) → greedy IoU tracker → precision/recall against projected ground truth | `vision/service.py`, `scene/RobotCamera.tsx` |
| Prediction | Constant velocity (baseline), constant-velocity Kalman filter (q and r tuned on validation), LSTM (2 layers, 96 units; 2 s history → 3 s horizon) | `prediction/*`, `simulation/prediction.py` |
| Global planning | Clearance-aware A* and Dijkstra with line-of-sight smoothing; replanning on discovered obstacles, blocked routes, long stops and stalls | `navigation/*`, `simulation/engine.py` |
| Local control | Pure Pursuit, **PID** (cross-track and heading error, anti-windup), DWA, ORCA, **PPO policy** | `navigation/local/*` |
| Decision | Weighted risk from 7 factors with an imminent-collision floor, TTC, Mamdani fuzzy controller (14 rules), 7 candidate actions with a safety gate that ignores priority, priority scheduling | `decision/*`, [phase7-decision-engine.md](phase7-decision-engine.md) |
| Safety | SafetyController (stop and slow zones, TTC checks) and SafetyGuard (validates *every* command, from every planner including PPO: human zones, crossing rule, forward collision check); escape moves only when they increase the gap to every person | `simulation/safety.py` |
| Learning | Gymnasium environment around the unchanged simulator; own PPO implementation (clipped objective, GAE, observation normalisation, 16 parallel environments) | `rl/*` |

## 3. Trained models and evaluation

### 3.1 Trajectory prediction (LSTM vs Kalman vs constant velocity)

**Data.** 4 Hz trajectories of people walking through the simulator (`python -m app.prediction.dataset`),
cut into 2 s + 3 s windows:

| split | data | windows |
|---|---|---|
| train | 6 seeds | 151,535 |
| validation | 1 seed | 25,503 |
| test | 2 unseen seeds | 50,860 |
| unseen | a *different hospital layout* (`standard_hospital`) | 23,559 |

**Training.** Adam with MSE loss on an RTX 4060. 47 epochs (early stopping on validation ADE),
107 s.

| split | model | ADE (m) | FDE (m) | RMSE (m) |
|---|---|---|---|---|
| test | **LSTM** | **0.334** | **0.753** | **0.601** |
| test | Kalman | 0.359 | 0.827 | 0.764 |
| test | constant velocity | 0.356 | 0.819 | 0.759 |
| unseen layout | **LSTM** | **0.430** | **0.929** | **0.711** |
| unseen layout | Kalman | 0.492 | 1.110 | 0.880 |
| unseen layout | constant velocity | 0.487 | 1.099 | 0.873 |
| test + 5 cm observation noise | LSTM | 0.900 | 1.644 | 1.186 |
| test + 5 cm observation noise | Kalman | 0.871 | 1.666 | 1.168 |
| test + 5 cm observation noise | constant velocity | **0.806** | **1.544** | **1.091** |

**Results.**
* On clean data the LSTM beats the constant-velocity baseline by 6 % ADE on the test seeds and by
  12 % on the unseen layout.
* With observation noise it is the worst of the three, because it was trained only on noise-free
  tracks. Training with noise augmentation is the obvious next step.
* The Kalman filter matches constant velocity on clean data, as expected on noise-free inputs.

**Inference cost** in the live loop with 30 people: 0.72 ms per tick for the LSTM, against 0.51 ms
for constant velocity and Kalman.

### 3.2 Camera detection (YOLOv8n)

* **Model.** Pretrained COCO `yolov8n.pt`, no fine-tuning. No labelled hospital dataset exists in
  this project.
* **Classes.** COCO has `person`, `chair`, `bed` and `couch`, but no wheelchair or trolley class, so
  those cannot be detected.
* **Latency.**
  * 56 ms warm per 640×360 frame on the RTX 4060 in a standalone test.
  * 19–31 ms mean inside the running server (p95 49 ms).
* **Accuracy.** One full run of Scenario A (326 frames, person class, IoU 0.5). Ground truth is
  everyone in the camera frustum within 20 m who is not behind a wall.

  | precision | recall | mean IoU | TP | FP | FN |
  |---|---|---|---|---|---|
  | **0.941** | **0.399** | 0.779 | 144 | 9 | 217 |

  Detections are reliable (few false alarms, tight boxes), but most misses are distant or partly
  visible people. Ground truth does not model furniture occlusion or partial out-of-frame bodies,
  which pushes recall down. An earlier 65-frame run with a 6 m ground-truth radius (precision 0.31)
  was a ground-truth bug and is superseded.

  To reproduce: open the simulation, keep "Camera detections" on, load a scenario, then read
  `GET /api/perception/stats` or the Analytics page.
* **Separation from planning.** Camera detections are displayed and evaluated, but the planners use
  the simulator's ground-truth perception. The two are deliberately kept apart.

### 3.3 PPO

**Environment** (`rl/env.py`).
* Each episode is one of the three scenarios (obstacles re-randomised), or a random corridor start
  with a random destination room and 0–20 roaming people.
* Observation: 45 values (velocities, look-ahead point on the A* route, next turn, 24 lidar sectors,
  3 nearest people in the robot frame).
* Action: (v, ω) in [−1, 1]², executed for 0.1 s (2 simulation ticks).
* Reward per step:
  * + metres of route progress;
  * − 0.01 per step;
  * − 0.05 when the SafetyGuard overrides the command;
  * a penalty when a person is within 1 m or the robot is near a wall;
  * − 5 on collision, + 10 on arrival.

**Training.**
* 2.0 M environment steps, 16 parallel environments, RTX 4060: 96 min of wall time. The run crashed
  once at 1.42 M steps when a worker process died, and was resumed from the 1.33 M checkpoint.
* The log is in `models/ppo/train_log.csv` and plotted on the Analytics page. Mean return rose from
  −87 to about −15 and the training success rate from 0 to 0.6–0.7.
* Checkpoint selection used 30 validation episodes (seeds 10 000+): 716.8 k steps scored 0.70,
  1.33 M scored 0.67 and the final policy 0.57 (`models/ppo/checkpoint_selection.json`). The final
  policy overfits, so the 716.8 k checkpoint was the starting point for the retraining below.

**Evaluation** (`python -m app.rl.evaluate`). 40 identical seeded episodes per controller, in two
splits: test seeds 30 000+ (never used) and the **unseen** `standard_hospital` layout.

| split | controller | success | collisions | mean time (s) | path efficiency | guard override rate |
|---|---|---|---|---|---|---|
| test | **PPO** | 0.725 | 0.000 | 81.6 | 0.603 | 0.342 |
| test | Pure Pursuit | **0.775** | 0.000 | 76.2 | 0.607 | 0.278 |
| test | PID | 0.750 | 0.025 | 75.4 | 0.651 | 0.276 |
| test | DWA | 0.725 | 0.000 | 87.1 | 0.654 | **0.159** |
| test | ORCA | 0.750 | 0.000 | **73.3** | **0.709** | 0.173 |
| unseen | **PPO** | **1.000** | 0.000 | 38.6 | 0.718 | 0.253 |
| unseen | Pure Pursuit | 0.925 | 0.000 | **32.5** | **0.887** | 0.172 |
| unseen | PID | 0.925 | 0.000 | 33.0 | 0.824 | 0.172 |
| unseen | DWA | 0.900 | 0.000 | 49.6 | 0.748 | **0.118** |
| unseen | ORCA | 0.950 | 0.000 | 34.1 | 0.867 | 0.176 |

**Results.**
* **Deployed policy = retrained with the spawn fix** (see below): fine-tuned from the 716.8 k
  checkpoint to 1.25 M steps (35 min). On 30 validation episodes the 1.126 M checkpoint scored 0.80
  (the first-run policy scored 0.73 on the same episodes), so it is `ppo_policy.pt`.
* **Mixed result against the classical planners.** On the test seeds PPO ties DWA (0.725) and is
  5 points below Pure Pursuit. On the unseen building it reaches **every goal (1.00)**, the best of
  all controllers, but drives less direct paths and needs the SafetyGuard most often (25–34 % of
  steps).
* **The PPO policy had no collisions.** The guard and the physics model keep the learned policy
  collision-free. The single PID collision happened in the static-obstacle scenario.
* **Classical success rates are below 1.0 too** because these episodes are hard: up to 20 roaming
  people, tight time limits (60 s + 2.5 s per metre of route), doorway standoffs.
* **Bug found by this evaluation.** A first run showed exactly the same 12.5 % collision rate for
  every controller on the unseen layout. The cause was an environment bug: random starts were drawn
  from the pedestrian corridor pool, which only guarantees room for a 0.26 m person, so the 0.35 m
  robot sometimes started touching a wall (contact at t = 0.1 s). Starts now require robot clearance
  and no person within 1 m. The table above is the corrected run.

  The first training run had that bug; the deployed policy was retrained after the fix
  (`train_log_run1.csv` is the first run, `train_log.csv` the continuation).
* **Possible improvements:** longer training with entropy regularisation, reward shaping for path
  smoothness, curriculum on crowd density.

### 3.4 Navigation (scenario × local planner)

Fuzzy decision strategy, seed 7, 300 s limit.

| scenario | Pure Pursuit | PID | DWA | ORCA |
|---|---|---|---|---|
| A · dynamic pedestrians | ✓ 103.8 s | ✓ 72.1 s | ✓ 118.5 s | ✓ 64.9 s |
| B · static obstacles | ✓ 110.1 s | ✓ 111.4 s | ✓ 132.9 s | ✓ 110.0 s |
| C · complex | ✓ 206.4 s | ✓ 123.1 s | ✓ 271.5 s | ✓ 158.5 s |

All 12 runs reach the goal with zero collisions; `test_scenarios.py` asserts this.

A* vs Dijkstra produce paths of the same length; Dijkstra expands many more nodes. Run the benchmark
on the Algorithms page to see the table.

The decision layer (weighted vs fuzzy, TTC accuracy, risk classification) is evaluated in
[phase7-decision-engine.md](phase7-decision-engine.md) and `models/decision_evaluation.json`.

## 4. Rendering performance

**Measured.** About 92 FPS (10.9 ms per frame, 539 draw calls) at 1630×1011, pixel ratio 1, "High"
preset. This was in the Claude desktop browser pane on the laptop's **Intel UHD integrated GPU**,
with the camera detector off and 30 people.

**With the robot camera on** (extra off-screen render plus pixel readback at 4 Hz), complex scenario,
LSTM predictor: **45 FPS** (22 ms per frame, 1008 draw calls) at 1600×900 on the same Intel GPU.

**Not measured.**
* The RTX 4060: the embedded browser always uses the integrated GPU.
* GPU and CPU utilisation percentages (no profiler access from the embedded browser).

**Techniques.**
* Static scenery is merged per material and per 24 m chunk, so close-up cameras frustum-cull whole
  chunks.
* Materials and unit geometries are shared and disposed on unmount.
* Lidar rays and predicted paths are each one `LineSegments` whose buffers are rewritten in place.
* High-frequency state lives outside React.
* The renderer interpolates between snapshots.
* Graphics presets (Low / Medium / High / Ultra) control pixel ratio, shadows, shadow-map size and
  MSAA. "Auto" uses drei's `PerformanceMonitor` to adapt the pixel ratio (target 50–58 FPS).
* The FPS meter on the simulation view writes to the DOM directly.

**Not used.** No GLTF assets are used (all models are procedural), so GLTF and texture compression
do not apply. Web Workers were not needed: the expensive work runs on the backend.

## 5. Safety guarantees (how learning and urgency are contained)

1. Every planner, including the PPO policy, only *proposes* a velocity.
2. The decision layer can only scale that proposal down or request a replan. Delivery priority
   reorders actions the safety gate already allows; it never unlocks a blocked one.
3. The SafetyGuard validates the result last. It enforces human stop and slow zones, the crossing
   rule, and a forward simulation against walls (margin grows with speed), lidar points and
   predicted people.
4. The physics model still refuses any motion into walls or obstacles.

## 6. API additions (this stage)

| method | path | |
|---|---|---|
| POST | `/api/perception/detect` | one robot-camera frame (base64 JPEG + projected ground truth) → YOLO detections with track ids |
| GET / POST | `/api/perception/stats`, `/api/perception/stats/reset` | online precision, recall, IoU, latency |
| GET | `/api/analytics/summary` | all recorded metrics: runs, benchmark, decision, detection, LSTM, PPO |
| GET | `/api/analytics/report?fmt=md\|json\|csv` | exportable report |
| PUT | `/api/scenarios/params` | now also `local_planner: pid\|ppo` and `predictor: cv\|kalman\|lstm` |

The decision endpoints and the WebSocket are unchanged.

**Persistence** uses SQLite (`MEDNAV_DB_PATH`) for decisions and safety events, plus the model
artefacts and metrics files in `backend/models/`. Schema changes are versioned migrations
(`MIGRATIONS` in `decision/store.py`, tracked with `PRAGMA user_version`, applied on start).
Version 1 creates the tables; version 2 adds the history indexes.

## 7. Testing

* **Backend (pytest):**
  * environment, navigation, simulation, scenarios with 4 local planners × 3 scenarios, decision
    (10 required scenarios), API;
  * PID, tracker and precision/recall, analytics and report endpoints;
  * ML: Kalman, dataset windows, observation contract, a Gymnasium `check_env` with a safety-override
    check, LSTM and PPO shapes, and the trained-policy planner.
* **Frontend (vitest):** coordinates, interpolation, minimap, building geometry (chunking), stores,
  API client.

Commands: `cd backend && .venv\Scripts\python -m pytest` and `cd frontend && npm test && npm run typecheck`.

## 8. Running and reproducing

```bash
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Setup     # venv, npm install, both servers
backend\.venv\Scripts\python -m pip install -r backend\requirements-ml.txt   # optional ML stack
powershell -ExecutionPolicy Bypass -File scripts\train_all.ps1        # dataset, LSTM, PPO, evaluations
```

All configuration is in [.env.example](../.env.example).

## 9. Limitations

* Planning uses simulated ground-truth perception. YOLO runs on rendered low-poly figures with
  pretrained COCO weights; its accuracy is not representative of real camera footage.
* Detection recall is 0.40; the camera evaluation has to run in a foreground browser.
* There is no fine-tuning of the detector and no wheelchair or trolley class: no labelled
  hospital images exist. (The simulator could auto-label rendered frames for this; not built.)
* The LSTM is not robust to observation noise yet.
* The robot cannot reverse. A head-on encounter with a slow person in a doorway can stall it until
  the person reroutes.
* The FPS figure is from an integrated GPU in an embedded browser pane only.
